from tests.support.pessoa_usuario import (
    forcar_divergencia_pessoa_usuario_para_teste,
)
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.color import no_style
from django.db import IntegrityError, connections
from django.test import TestCase

from configuracao.models import Igreja, Ministerio
from secretaria.models import Pessoa, PessoaUsuarioVinculo, StatusPessoa, TipoPessoa
from secretaria.services_pessoa_usuario import (
    ConflitoAssociacaoUsuario, associar_usuario_a_pessoa,
    desvincular_usuario_da_pessoa,
)


HAS_SECONDARY = 'secondary' in settings.DATABASES


@skipUnless(HAS_SECONDARY, 'Use core.settings_test_multidb.')
class PessoaUsuarioMultiDBTests(TestCase):
    databases = {'default', 'secondary'} if HAS_SECONDARY else {'default'}

    def setUp(self):
        self.records = {}
        for alias in sorted(self.databases):
            users = get_user_model().objects.db_manager(alias)
            owner = users.create_user(pk=8101, username='g0-owner')
            target = users.create_user(pk=8102, username='g0-target')
            other = users.create_user(pk=8103, username='g0-other')
            ministry, = Ministerio.objects.using(alias).bulk_create([Ministerio(
                pk=8101, nome_fantasia='G0 fixture', administrador_principal=owner,
            )])
            church, = Igreja.objects.using(alias).bulk_create([Igreja(
                pk=8101, ministerio=ministry, nome_igreja='G0 fixture',
            )])
            kind = TipoPessoa.objects.using(alias).create(nome='G0 tipo')
            status = StatusPessoa.objects.using(alias).create(nome='G0 status')
            person = Pessoa.objects.using(alias).create(
                pk=8101, igreja=church, nome='G0 fixture',
                tipo_pessoa=kind, status_pessoa=status,
            )
            self.records[alias] = (person, target, owner, other)
        self.person, self.target, self.owner, self.other = self.records['secondary']

    def associate(self, **overrides):
        args = dict(pessoa=self.person, usuario=self.target,
                    operador=self.owner, motivo='G0 teste multi-db')
        args.update(overrides)
        return associar_usuario_a_pessoa(**args)

    def snapshot(self):
        return {
            alias: (
                list(Pessoa.objects.using(alias).order_by('pk').values()),
                list(PessoaUsuarioVinculo.objects.using(alias).order_by('pk').values()),
            ) for alias in sorted(self.databases)
        }

    def test_secondary_complete_lifecycle_and_aba(self):
        with self.assertNumQueries(0, using='default'):
            first = self.associate()
            same = self.associate()
            self.assertEqual(first.pk, same.pk)
            second = self.associate(usuario=self.other, vinculo_esperado=first)
            third = self.associate(vinculo_esperado=second)
            unlinked = desvincular_usuario_da_pessoa(
                self.person, self.owner, 'G0 desassociacao', third,
            )
            self.person.refresh_from_db()
            self.assertIsNone(self.person.usuario_id)
            self.assertEqual([first.revisao, second.revisao, third.revisao, unlinked.revisao], [1, 2, 3, 4])
            self.assertEqual(first._state.db, 'secondary')
            self.assertEqual(first.pessoa._state.db, 'secondary')
            self.assertEqual(unlinked._state.db, 'secondary')
        self.assertFalse(PessoaUsuarioVinculo.objects.using('default').exists())
        self.records['default'][0].refresh_from_db()
        self.assertIsNone(self.records['default'][0].usuario_id)

    def test_cross_db_target_with_same_pk_rejected_without_queries(self):
        before = self.snapshot()
        with self.assertNumQueries(0, using='default'), self.assertNumQueries(0, using='secondary'):
            with self.assertRaises(ValidationError):
                self.associate(usuario=self.records['default'][1])
        self.assertEqual(before, self.snapshot())

    def test_cross_db_operator_with_same_pk_rejected(self):
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.associate(operador=self.records['default'][2])
        self.assertEqual(before, self.snapshot())

    def test_person_from_other_alias_rejected_with_secondary_users(self):
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.associate(pessoa=self.records['default'][0])
        self.assertEqual(before, self.snapshot())

    def test_cross_db_expected_link_with_same_pk_rejected(self):
        # PostgreSQL sequences are not rolled back between TestCase methods.
        # Deliberately align this empty-table fixture on both aliases; coincident
        # PKs are essential to prove that alias identity, not PK, rejects it.
        for alias in sorted(self.databases):
            self.assertFalse(PessoaUsuarioVinculo.objects.using(alias).exists())
            with connections[alias].cursor() as cursor:
                for sql in connections[alias].ops.sequence_reset_sql(no_style(), [PessoaUsuarioVinculo]):
                    cursor.execute(sql)
        foreign = associar_usuario_a_pessoa(
            *self.records['default'][:3], 'G0 default fixture',
        )
        current = self.associate()
        self.assertEqual(foreign.pk, current.pk)
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.associate(usuario=self.other, vinculo_esperado=foreign)
        self.assertEqual(before, self.snapshot())

    def test_unsaved_person_with_coincident_pk_rejected(self):
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.associate(pessoa=Pessoa(pk=self.person.pk))
        self.assertEqual(before, self.snapshot())

    def test_unsaved_user_with_coincident_pk_rejected(self):
        before = self.snapshot()
        with self.assertRaises(ValidationError):
            self.associate(usuario=get_user_model()(pk=self.target.pk))
        self.assertEqual(before, self.snapshot())

    def test_secondary_rollback_restores_projection_and_closed_generation(self):
        from secretaria.services_pessoa_usuario import _atualizar_projecao
        first = self.associate()
        before = self.snapshot()

        def write_then_fail(*args):
            _atualizar_projecao(*args)
            raise IntegrityError('G0 forced rollback')

        with self.assertNumQueries(0, using='default'):
            with patch('secretaria.services_pessoa_usuario._atualizar_projecao', side_effect=write_then_fail):
                with self.assertRaises(ConflitoAssociacaoUsuario):
                    self.associate(usuario=self.other, vinculo_esperado=first)
        self.assertEqual(before, self.snapshot())

    def test_secondary_stale_expected_link_rejected_after_aba(self):
        first = self.associate()
        second = self.associate(usuario=self.other, vinculo_esperado=first)
        self.associate(vinculo_esperado=second)
        before = self.snapshot()
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate(usuario=self.other, vinculo_esperado=first)
        self.assertEqual(before, self.snapshot())

    def test_secondary_divergent_projection_fails_closed(self):
        self.associate()
        forcar_divergencia_pessoa_usuario_para_teste(Pessoa.objects.using('secondary').get(pk=self.person.pk), usuario=self.other)
        before = self.snapshot()
        with self.assertRaises(ConflitoAssociacaoUsuario):
            self.associate()
        self.assertEqual(before, self.snapshot())

    def test_integer_person_uses_router_and_rejects_foreign_objects(self):
        with patch('secretaria.services_pessoa_usuario.router.db_for_write', return_value='secondary'):
            with self.assertNumQueries(0, using='default'):
                link = self.associate(pessoa=self.person.pk)
                self.assertEqual(link._state.db, 'secondary')
            before = self.snapshot()
            with self.assertRaises(ValidationError):
                self.associate(pessoa=self.person.pk, usuario=self.records['default'][1])
            self.assertEqual(before, self.snapshot())
