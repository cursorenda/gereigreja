"""Real PostgreSQL transactions; SQLite is deliberately not locking evidence.

Run only against a newly created disposable database with migrations enabled.
Separate connections, explicit events and observed server waits force the races.
"""
from threading import Event, Thread
from io import StringIO
from time import monotonic, sleep
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from configuracao.models import Igreja, Ministerio
from contas.services_contextos import preparar_vinculos_contextos
from secretaria.models import (
    Pessoa, PessoaUsuarioVinculo, ResponsabilidadePastoral, StatusPessoa, TipoPessoa,
)
from secretaria.services_pessoa_usuario import associar_usuario_a_pessoa
from secretaria.services_reconciliacao_pastoral import (
    registrar_reconciliacao_identidade, registrar_reconciliacao_igreja,
    reconciliacao_identidade_atualmente_valida, reconciliacao_igreja_atualmente_valida,
)
from secretaria.services_responsabilidade_pastoral import (
    designar_responsavel_pastoral, encerrar_responsabilidade_pastoral,
)


@skipUnless(connection.vendor == 'postgresql', 'Requires disposable PostgreSQL; SQLite cannot prove locks.')
class PostgreSQLPastoralLockingTests(TransactionTestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_user(username='pg-lock-owner')
        self.u1 = get_user_model().objects.create_user(username='pg-lock-one')
        self.u2 = get_user_model().objects.create_user(username='pg-lock-two')
        self.ministry = Ministerio.objects.create(nome_fantasia='PG synthetic', administrador_principal=self.owner, ativo=True)
        self.church = Igreja.objects.get(ministerio=self.ministry)
        self.kind = TipoPessoa.objects.create(nome='PG synthetic')
        self.status = StatusPessoa.objects.create(nome='PG synthetic')
        self.person = self.new_person()

    def new_person(self):
        return Pessoa.objects.create(nome='PG synthetic', igreja=self.church,
                                    tipo_pessoa=self.kind, status_pessoa=self.status)

    def associate(self, user=None, expected=None, person=None):
        return associar_usuario_a_pessoa(person or self.person, user or self.u1,
                                        self.owner, 'PG concurrency', expected)

    def identity(self, link):
        return registrar_reconciliacao_identidade(pessoa=self.person, estado='RECONCILED',
            revisado_por=self.owner, motivo='PG review', vinculo_usuario_confirmado=link)

    def designate(self, person=None):
        return designar_responsavel_pastoral(pessoa=person or self.person, igreja=self.church,
                                           usuario=self.owner, motivo='PG concurrency')

    def church_review(self, responsibility):
        return registrar_reconciliacao_igreja(igreja=self.church, estado='RECONCILED',
            revisado_por=self.owner, motivo='PG review', responsabilidade_pastoral_confirmada=responsibility)

    def projection_is(self, link):
        self.person.refresh_from_db()
        self.assertEqual(self.person.usuario_id, link.usuario_id)
        self.assertEqual(PessoaUsuarioVinculo.objects.get(pessoa=self.person, fim__isnull=True).pk, link.pk)

    def actors(self, first, second, first_trace=None, second_trace=None, ready=None):
        """Always join/close actors, propagate deadlock/timeout instead of swallowing it."""
        result, pids = {}, {}

        def run(name, operation, trace):
            conn = connections['default']
            try:
                with conn.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
                    cursor.execute("SET statement_timeout = '8s'")
                    cursor.execute('SELECT pg_backend_pid()')
                    pids[name] = cursor.fetchone()[0]
                with conn.execute_wrapper(trace or (lambda execute, sql, params, many, context:
                                                      execute(sql, params, many, context))):
                    result[name] = operation()
            except Exception as exc:
                result[name] = exc
            finally:
                conn.close()

        threads = [Thread(target=run, args=('first', first, first_trace), daemon=True),
                   Thread(target=run, args=('second', second, second_trace), daemon=True)]
        try:
            threads[0].start()
            if ready is not None:
                self.assertTrue(ready.wait(4), 'First actor did not reach its lock')
            threads[1].start()
        finally:
            for thread in threads:
                if thread.ident is not None:
                    thread.join(12)
            self.assertFalse(any(t.is_alive() for t in threads), 'Unbounded transaction')
        self.assertEqual(len(set(pids.values())), 2, 'Actors must use different backends')
        return result

    def assert_success(self, result):
        errors = {name: f'{value!r}; SQLSTATE={getattr(value.__cause__, "pgcode", None)}'
                  for name, value in result.items() if isinstance(value, Exception)}
        self.assertFalse(errors, errors)

    def serialized(self, first, second, table):
        """Hold first transaction until the server confirms that second is blocked."""
        held, attempted, release = Event(), Event(), Event()

        def trace_second(execute, sql, params, many, context):
            if f'"{table}"' in sql and ('FOR UPDATE' in sql or 'FOR NO KEY UPDATE' in sql):
                attempted.set()
            return execute(sql, params, many, context)

        def first_transaction():
            with transaction.atomic():
                value = first()
                pid = connections['default'].connection.get_backend_pid()
                held.set()
                self.assertTrue(attempted.wait(4))
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    with connections['default'].cursor() as cursor:
                        cursor.execute('SELECT EXISTS(SELECT 1 FROM pg_stat_activity '
                                       'WHERE %s = ANY(pg_blocking_pids(pid)))', [pid])
                        if cursor.fetchone()[0]:
                            release.set()
                            break
                    sleep(.01)
                self.assertTrue(release.is_set(), 'No real server lock wait observed')
                return value

        return self.actors(first_transaction, second, second_trace=trace_second, ready=held)

    def cycle(self, builder=False):
        link = self.associate()
        held, users, attempted = Event(), Event(), Event()
        table = 'configuracao_igreja' if builder else 'secretaria_pessoa'

        def first_trace(execute, sql, params, many, context):
            value = execute(sql, params, many, context)
            if f'FROM "{table}"' in sql and 'FOR UPDATE' in sql and not held.is_set():
                held.set()
                self.assertTrue(users.wait(4))
                self.assertTrue(attempted.wait(4))
            return value

        def second_trace(execute, sql, params, many, context):
            if f'FROM "{table}"' in sql and 'FOR UPDATE' in sql:
                attempted.set()
            value = execute(sql, params, many, context)
            if 'FROM "auth_user"' in sql and 'FOR NO KEY UPDATE' in sql:
                users.set()
            return value

        first = (lambda: self.designate()) if builder else (lambda: self.identity(link))
        second = (lambda: preparar_vinculos_contextos(usuario=self.u1, igreja=self.church,
                  tipos={'membro'}, operador=self.owner)) if builder else (lambda: self.associate(self.u2, link))
        result = self.actors(first, second, first_trace, second_trace, held)
        self.assertTrue(users.is_set(), 'Expected PostgreSQL User NO KEY UPDATE')
        self.assert_success(result)
        if not builder:
            self.projection_is(result['second'])
            self.assertFalse(reconciliacao_identidade_atualmente_valida(result['first']))

    def test_identity_fk_does_not_deadlock_association(self):
        self.cycle()

    def test_pastoral_fk_does_not_deadlock_builder(self):
        self.cycle(builder=True)

    def test_department_join_does_not_deadlock_member_builder(self):
        from django.contrib.auth.models import Group
        from configuracao.models import Departamento, DepartamentoVinculo, PerfilUsuario
        from configuracao.services_departamentos import DepartamentoVinculoService
        from contas.constants import SECRETARIO_LOCAL

        self.associate()
        department = Departamento.objects.get(igreja=self.church, codigo_interno='MISSOES')
        self.u2.groups.add(Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0])
        profile = PerfilUsuario.objects.create(user=self.u2, ministerio=self.ministry)
        profile.igrejas_permitidas.add(self.church)
        held, users, attempted = Event(), Event(), Event()

        def department_trace(execute, sql, params, many, context):
            value = execute(sql, params, many, context)
            if 'FROM "configuracao_departamento"' in sql and 'FOR UPDATE' in sql:
                held.set()
                self.assertTrue(users.wait(4))
                self.assertTrue(attempted.wait(4))
            return value

        def builder_trace(execute, sql, params, many, context):
            if 'FROM "configuracao_igreja"' in sql and 'FOR UPDATE' in sql:
                attempted.set()
            value = execute(sql, params, many, context)
            if 'FROM "auth_user"' in sql and 'FOR NO KEY UPDATE' in sql:
                users.set()
            return value

        result = self.actors(
            lambda: DepartamentoVinculoService.adicionar(departamento=department, membro=self.person, usuario=self.u2),
            lambda: preparar_vinculos_contextos(usuario=self.u1, igreja=self.church, tipos={'membro'}, operador=self.u2),
            department_trace, builder_trace, held)
        self.assert_success(result)
        self.assertEqual(DepartamentoVinculo.objects.filter(departamento=department, membro=self.person,
                                                           data_fim__isnull=True).count(), 1)

    def test_department_builder_against_closure_join(self):
        from django.contrib.auth.models import Group
        from configuracao.models import Departamento, PerfilUsuario
        from configuracao.services_departamentos import DepartamentoVinculoService
        from contas.constants import MEMBRO_COMUM, SECRETARIO_LOCAL

        self.associate()
        self.u1.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        department = Departamento.objects.get(igreja=self.church, codigo_interno='MISSOES')
        self.u2.groups.add(Group.objects.get_or_create(name=SECRETARIO_LOCAL)[0])
        profile = PerfilUsuario.objects.create(user=self.u2, ministerio=self.ministry)
        profile.igrejas_permitidas.add(self.church)
        existing = DepartamentoVinculoService.adicionar(departamento=department, membro=self.new_person(), usuario=self.u2)
        church_locked, closure_attempted = Event(), Event()

        def builder_trace(execute, sql, params, many, context):
            value = execute(sql, params, many, context)
            if 'FROM "configuracao_igreja"' in sql and 'FOR UPDATE' in sql and not church_locked.is_set():
                pid = connections['default'].connection.get_backend_pid()
                church_locked.set()
                self.assertTrue(closure_attempted.wait(4))
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    with connections['default'].cursor() as cursor:
                        cursor.execute('SELECT EXISTS(SELECT 1 FROM pg_stat_activity '
                                       'WHERE %s = ANY(pg_blocking_pids(pid)))', [pid])
                        if cursor.fetchone()[0]:
                            break
                    sleep(.01)
                else:
                    self.fail('Department closure never waited on builder Church')
            return value

        def closure_trace(execute, sql, params, many, context):
            if ('FROM "configuracao_departamentovinculo"' in sql or 'FROM "configuracao_igreja"' in sql) and 'FOR UPDATE' in sql:
                closure_attempted.set()
            return execute(sql, params, many, context)

        result = self.actors(
            lambda: preparar_vinculos_contextos(usuario=self.u1, igreja=self.church, tipos={'departamento'},
                departamento=department, operador_equipes=self.u2, operador=self.owner),
            lambda: DepartamentoVinculoService.encerrar(vinculo=existing, usuario=self.u2),
            first_trace=builder_trace, second_trace=closure_trace, ready=church_locked)
        self.assert_success(result)
        existing.refresh_from_db()
        self.assertIsNotNone(existing.data_fim)

    def test_same_person_expected_generation_is_serialized(self):
        old = self.associate()
        result = self.serialized(lambda: self.associate(self.u2, old),
                                 lambda: self.associate(self.u1, old), 'auth_user')
        self.assertNotIsInstance(result['first'], Exception)
        self.assertIsInstance(result['second'], ValidationError)
        self.projection_is(result['first'])
        self.assertEqual(PessoaUsuarioVinculo.objects.filter(pessoa=self.person).count(), 2)

    def test_same_user_two_people_is_serialized(self):
        other = self.new_person()
        result = self.serialized(lambda: self.associate(), lambda: self.associate(person=other), 'auth_user')
        self.assertNotIsInstance(result['first'], Exception)
        self.assertIsInstance(result['second'], ValidationError)
        other.refresh_from_db()
        self.assertIsNone(other.usuario_id)
        self.assertFalse(PessoaUsuarioVinculo.objects.filter(pessoa=other).exists())
        self.projection_is(result['first'])

    def test_concurrent_identity_aba_keeps_review_stale(self):
        old = self.associate()
        review = self.identity(old)

        def aba():
            changed = self.associate(self.u2, old)
            return self.associate(self.u1, changed)

        result = self.serialized(aba, lambda: self.identity(old), 'secretaria_pessoa')
        self.assertNotIsInstance(result['first'], Exception)
        self.assertIsInstance(result['second'], ValidationError)
        self.assertEqual(result['first'].revisao, 3)
        self.assertFalse(reconciliacao_identidade_atualmente_valida(review))
        self.projection_is(result['first'])

    def test_two_pastoral_designations_serialize(self):
        other = self.new_person()
        result = self.serialized(lambda: self.designate(), lambda: self.designate(other), 'configuracao_igreja')
        self.assertNotIsInstance(result['first'], Exception)
        self.assertIsInstance(result['second'], ValidationError)
        self.assertEqual(ResponsabilidadePastoral.objects.filter(igreja=self.church, data_fim__isnull=True).count(), 1)

    def test_close_then_designate_serializes(self):
        old = self.designate()
        other = self.new_person()
        result = self.serialized(lambda: encerrar_responsabilidade_pastoral(responsabilidade=old, usuario=self.owner),
                                 lambda: self.designate(other), 'configuracao_igreja')
        self.assert_success(result)
        old.refresh_from_db()
        self.assertIsNotNone(old.data_fim)
        self.assertEqual(ResponsabilidadePastoral.objects.get(igreja=self.church, data_fim__isnull=True).pk,
                         result['second'].pk)

    def test_concurrent_pastoral_aba_keeps_review_stale(self):
        old = self.designate()
        review = self.church_review(old)
        other = self.new_person()

        def aba():
            encerrar_responsabilidade_pastoral(responsabilidade=old, usuario=self.owner)
            middle = self.designate(other)
            encerrar_responsabilidade_pastoral(responsabilidade=middle, usuario=self.owner)
            return self.designate()

        result = self.serialized(aba, lambda: self.church_review(old), 'configuracao_igreja')
        self.assertNotIsInstance(result['first'], Exception)
        self.assertIsInstance(result['second'], ValidationError)
        self.assertNotEqual(result['first'].pk, old.pk)
        self.assertFalse(reconciliacao_igreja_atualmente_valida(review))

    def test_user_nonkey_update_waits_for_association(self):
        self.user_write_waits(delete=False)

    def test_user_sql_delete_waits_and_fk_rejects_after_association(self):
        self.user_write_waits(delete=True)

    def user_write_waits(self, delete):
        # Observe UPDATE's wait separately: no FOR UPDATE in this statement.
        held, attempt = Event(), Event()

        def update_trace(execute, sql, params, many, context):
            if sql.startswith(('UPDATE "auth_user"', 'DELETE FROM "auth_user"')):
                attempt.set()
            return execute(sql, params, many, context)

        def first():
            with transaction.atomic():
                link = self.associate()
                pid = connections['default'].connection.get_backend_pid()
                held.set()
                self.assertTrue(attempt.wait(4))
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    with connections['default'].cursor() as cursor:
                        cursor.execute('SELECT EXISTS(SELECT 1 FROM pg_stat_activity '
                                       'WHERE %s = ANY(pg_blocking_pids(pid)))', [pid])
                        if cursor.fetchone()[0]:
                            return link
                    sleep(.01)
                self.fail('User write was not blocked by association')

        def write():
            if not delete:
                return get_user_model().objects.filter(pk=self.u1.pk).update(is_active=False)
            # SQL deletion, not an earlier ORM Collector rejection; deferred FK
            # is checked at transaction commit after the User lock is released.
            with transaction.atomic(), connections['default'].cursor() as cursor:
                cursor.execute('DELETE FROM "auth_user" WHERE id = %s', [self.u1.pk])

        result = self.actors(first, write, second_trace=update_trace, ready=held)
        self.assertNotIsInstance(result['first'], Exception)
        if delete:
            self.assertIsInstance(result['second'], IntegrityError)
            self.assertEqual(result['second'].__cause__.pgcode, '23503')
        else:
            self.assert_success(result)
        self.u1.refresh_from_db()
        self.assertEqual(self.u1.is_active, delete)
        self.projection_is(result['first'])

    def rejected_clone(self, instance, changes, constraint):
        """INSERT SELECT bypasses model validation; assert actual PG constraint."""
        fields = [field for field in instance._meta.local_fields if not field.primary_key]
        quote = connection.ops.quote_name
        columns = ', '.join(quote(f.column) for f in fields)
        values = ', '.join('%s' if f.attname in changes else quote(f.column) for f in fields)
        params = [changes[f.attname] for f in fields if f.attname in changes] + [instance.pk]
        with self.assertRaises(IntegrityError) as error, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f'INSERT INTO {quote(instance._meta.db_table)} ({columns}) '
                           f'SELECT {values} FROM {quote(instance._meta.db_table)} WHERE id = %s', params)
        self.assertEqual(error.exception.__cause__.diag.constraint_name, constraint)

    def test_person_user_constraints_are_database_constraints(self):
        from datetime import timedelta
        from django.utils import timezone
        link = self.associate()
        other = self.new_person()
        cases = [
            ({'usuario_id': None, 'revisao': 2}, 'uniq_puv_pessoa_corrente'),
            ({'pessoa_id': other.pk}, 'uniq_puv_usuario_corrente'),
            ({'fim': timezone.now(), 'encerrado_por_id': self.owner.pk}, 'uniq_puv_pessoa_revisao'),
            ({'pessoa_id': other.pk, 'usuario_id': None, 'revisao': 0}, 'puv_revisao_positiva'),
            ({'pessoa_id': other.pk, 'usuario_id': None, 'encerrado_por_id': self.owner.pk}, 'puv_encerramento_com_autoria'),
            ({'pessoa_id': other.pk, 'usuario_id': None, 'fim': timezone.now()}, 'puv_encerramento_com_autoria'),
            ({'pessoa_id': other.pk, 'usuario_id': None, 'fim': link.inicio - timedelta(seconds=1),
              'encerrado_por_id': self.owner.pk}, 'puv_datas_validas'),
            ({'pessoa_id': other.pk, 'usuario_id': None, 'origem': 'INVALID'}, 'puv_origem_valida'),
        ]
        for changes, constraint in cases:
            with self.subTest(constraint=constraint):
                self.rejected_clone(link, changes, constraint)

    def test_pastoral_unique_partial_constraint_and_history(self):
        old = self.designate()
        self.rejected_clone(old, {}, 'uniq_pastoral_vigente_igreja')
        encerrar_responsabilidade_pastoral(responsabilidade=old, usuario=self.owner)
        self.designate()
        self.assertEqual(ResponsabilidadePastoral.objects.filter(igreja=self.church).count(), 2)
        other_owner = get_user_model().objects.create_user(username='pg-other-owner')
        ministry = Ministerio.objects.create(nome_fantasia='Other PG synthetic', administrador_principal=other_owner)
        church = Igreja.objects.get(ministerio=ministry)
        with self.assertRaises(ValidationError):
            designar_responsavel_pastoral(pessoa=self.person, igreja=church, usuario=other_owner)

    def test_identity_constraint_and_orm_protect_versus_sql_fk(self):
        link = self.associate()
        review = self.identity(link)
        for state, generation in [('RECONCILED', None), ('CONFLICT', link.pk), ('SUSPENDED', link.pk)]:
            with self.subTest(state=state):
                self.rejected_clone(review, {'estado': state, 'vinculo_usuario_confirmado_id': generation,
                    'revisao': 2, 'substituida_em': review.revisado_em}, 'rec_ident_vinculo_estado')
        self.protect_and_fk(link)

    def test_church_constraint_and_orm_protect_versus_sql_fk(self):
        responsibility = self.designate()
        review = self.church_review(responsibility)
        for confirmed, empty in [(None, False), (responsibility.pk, True)]:
            self.rejected_clone(review, {'responsabilidade_pastoral_confirmada_id': confirmed,
                'sem_responsavel_confirmado': empty, 'revisao': 2,
                'substituida_em': review.revisado_em}, 'rec_igreja_estado_confirmado')
        self.protect_and_fk(responsibility)

    def protect_and_fk(self, instance):
        # Historical state uses Django's standard delete/Collector, avoiding the
        # separate, stricter business rule that forbids deleting history at all.
        executor = MigrationExecutor(connection)
        model = executor.loader.project_state().apps.get_model(instance._meta.app_label, instance._meta.model_name)
        with self.assertRaises(ProtectedError):
            model.objects.get(pk=instance.pk).delete()
        with self.assertRaises(IntegrityError) as error, transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f'DELETE FROM {connection.ops.quote_name(instance._meta.db_table)} WHERE id = %s',
                           [instance.pk])
        self.assertEqual(error.exception.__cause__.pgcode, '23503')
        self.assertTrue(type(instance).objects.filter(pk=instance.pk).exists())


class DisposableSeedGuardTests(SimpleTestCase):
    def validate(self):
        from secretaria.management.commands.popular_ambiente_local import validar_ambiente_local
        validar_ambiente_local(permitir_settings_test=True)

    def test_postgres_seed_requires_explicit_allowlist_loopback_and_test_settings(self):
        database = {'ENGINE': 'django.db.backends.postgresql', 'HOST': '127.0.0.1', 'NAME': 'test_pg_synthetic'}
        with override_settings(SETTINGS_MODULE='core.settings_test_pg1', DATABASES={'default': database},
                               DISPOSABLE_POSTGRES_TEST_DATABASES=('test_pg_synthetic',)):
            self.validate()
            with override_settings(DISPOSABLE_POSTGRES_TEST_DATABASES=()):
                with self.assertRaises(CommandError):
                    self.validate()
            with override_settings(SETTINGS_MODULE='core.settings_local'):
                with self.assertRaises(CommandError):
                    self.validate()
            with override_settings(DATABASES={'default': dict(database, HOST='example.invalid')}):
                with self.assertRaises(CommandError):
                    self.validate()
            from secretaria.management.commands.popular_ambiente_local import validar_ambiente_local
            with self.assertRaises(CommandError):
                validar_ambiente_local()  # Public management command never enables the opt-in.


@skipUnless(connection.vendor == 'postgresql', 'Requires disposable PostgreSQL.')
class PostgreSQLSyntheticBuilderTests(TestCase):
    def build(self):
        from secretaria.management.commands.popular_ambiente_local import preparar_ambiente_local
        from secretaria.management.commands.popular_contextos_qa_local import preparar_qa_local
        with override_settings(SETTINGS_MODULE=settings.SETTINGS_MODULE,
                               DISPOSABLE_POSTGRES_TEST_DATABASES=(str(connection.settings_dict['NAME']),)):
            call_command('popular_demo', stdout=StringIO())
            preparar_ambiente_local(password='synthetic-test-only', permitir_settings_test=True)
            preparar_qa_local(password='synthetic-test-only', permitir_settings_test=True)

    def snapshot(self):
        from secretaria.models import ReconciliacaoPastoralIdentidade, ReconciliacaoPastoralIgreja
        from configuracao.models import DepartamentoVinculo, PerfilUsuario
        return [list(model.objects.order_by('pk').values()) for model in (
            get_user_model(), Ministerio, Igreja, Pessoa, PessoaUsuarioVinculo,
            ResponsabilidadePastoral, ReconciliacaoPastoralIdentidade,
            ReconciliacaoPastoralIgreja, DepartamentoVinculo, PerfilUsuario)]

    def test_fresh_demo_local_and_qa_then_idempotent_rerun(self):
        from contas.contexto_atuacao import resolver_contextos_atuacao
        from contas.services_pastoral_authority import decidir_autoridade_pastoral
        with patch('contas.contexto_atuacao.resolver_contextos_pastorais_legados', side_effect=AssertionError('No fallback')):
            self.build()
            for username, count, pastoral in [('acesso_demonstracao', 8, True),
                                              ('pastor_local_teste', 1, True), ('qa_contextos_local', 11, False)]:
                user = get_user_model().objects.get(username=username)
                contexts = resolver_contextos_atuacao(user)
                self.assertEqual(len(contexts), count)
                self.assertEqual(any(c.tipo == 'pastor-local' for c in contexts), pastoral)
                if pastoral:
                    church = Pessoa.objects.get(usuario=user).igreja
                    self.assertEqual(decidir_autoridade_pastoral(user, [church])[church.pk].source, 'EXPLICIT_RECONCILED')
            # Provisioning updates descriptive timestamps; generation history
            # must remain exactly unchanged on a rerun.
            before = self.snapshot()[4:8]
            self.build()
            self.assertEqual(before, self.snapshot()[4:8])

    def test_demo_high_church_ids_do_not_overflow_optional_cpf(self):
        from contas.contexto_atuacao import resolver_contextos_atuacao
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(pg_get_serial_sequence('configuracao_igreja', 'id'), 10000, false)")
        self.build()
        user = get_user_model().objects.get(username='acesso_demonstracao')
        churches = Igreja.objects.filter(ministerio=user.perfil.ministerio)
        self.assertTrue(all(pk >= 10000 for pk in churches.values_list('pk', flat=True)))
        members = Pessoa.objects.filter(igreja__in=churches, email__endswith='@demo.com')
        self.assertEqual(members.count(), 130)
        self.assertFalse(members.exclude(cpf__isnull=True).exists())
        ids = set(members.values_list('pk', flat=True))
        self.build()
        self.assertEqual(ids, set(members.values_list('pk', flat=True)))
        self.assertEqual(len(resolver_contextos_atuacao(user)), 8)

    def test_composed_build_failure_rolls_back_every_row(self):
        before = self.snapshot()
        with patch('contas.services_contextos.registrar_reconciliacao_igreja', side_effect=RuntimeError('Injected PG failure')):
            with self.assertRaises(RuntimeError):
                self.build()
        self.assertEqual(before, self.snapshot())
