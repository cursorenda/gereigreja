from unittest import skipUnless

from django.conf import settings
from django.db import connection, IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import PROTECT, ProtectedError
from django.test import TransactionTestCase


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class ReconciliacaoIgrejaGeracaoMigrationTests(TransactionTestCase):
    before = ('secretaria', '10014_reconciliacao_identidade_geracao')
    after = ('secretaria', '10015_reconciliacao_igreja_geracao')

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def prepare_legacy(self):
        apps = self.migrate(self.before)
        user = apps.get_model('auth', 'User').objects.create(username='church-generation-migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(
            nome_fantasia='Church generation migration', administrador_principal_id=user.pk)
        church = apps.get_model('configuracao', 'Igreja').objects.create(
            nome_igreja='Church generation migration', ministerio_id=ministry.pk)
        return apps, dict(igreja_id=church.pk, ministerio_revisado_id=ministry.pk,
                          revisado_por_id=user.pk, motivo='Deliberate migration fixture', revisao=1)

    def test_empty_database_gets_only_schema_without_domain_rows(self):
        self.addCleanup(self.migrate, self.after)
        apps = self.migrate(self.before)
        names = ['PessoaUsuarioVinculo', 'ReconciliacaoPastoralIdentidade',
                 'ReconciliacaoPastoralIgreja', 'ResponsabilidadePastoral']
        for name in names:
            self.assertEqual(apps.get_model('secretaria', name).objects.count(), 0)
        apps = self.migrate(self.after)
        for name in names:
            self.assertEqual(apps.get_model('secretaria', name).objects.count(), 0)

    def test_empty_migration_schema_constraint_and_protect(self):
        self.addCleanup(self.migrate, self.after)
        apps, common = self.prepare_legacy()
        person_type = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Migration church type')
        person_status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Migration church status')
        person = apps.get_model('secretaria', 'Pessoa').objects.create(
            nome='Migration church person', igreja_id=common['igreja_id'],
            tipo_pessoa_id=person_type.pk, status_pessoa_id=person_status.pk)
        responsibility = apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.create(
            igreja_id=common['igreja_id'], pessoa_id=person.pk, criado_por_id=common['revisado_por_id'])
        snapshot = apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.values().get(pk=responsibility.pk)
        apps = self.migrate(self.after)
        church_model = apps.get_model('secretaria', 'ReconciliacaoPastoralIgreja')
        self.assertFalse(church_model.objects.exists())
        self.assertEqual(apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.values().get(pk=responsibility.pk), snapshot)
        field = church_model._meta.get_field('responsabilidade_pastoral_confirmada')
        self.assertIs(field.remote_field.on_delete, PROTECT)
        self.assertTrue(field.null)
        self.assertTrue(field.blank)
        with connection.cursor() as cursor:
            self.assertIn('rec_igreja_estado_confirmado', connection.introspection.get_constraints(cursor, church_model._meta.db_table))
        for state, generation, empty in [
            ('RECONCILED', None, False), ('RECONCILED', responsibility.pk, True),
            ('CONFLICT', responsibility.pk, False), ('SUSPENDED', None, True),
        ]:
            with self.subTest(state=state, generation=generation, empty=empty), self.assertRaises(IntegrityError), transaction.atomic():
                church_model.objects.create(**common, estado=state,
                                           responsabilidade_pastoral_confirmada_id=generation,
                                           sem_responsavel_confirmado=empty)
        record = church_model.objects.create(**common, estado='RECONCILED', responsabilidade_pastoral_confirmada_id=responsibility.pk)
        with self.assertRaises(ProtectedError):
            apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.get(pk=responsibility.pk).delete()
        self.assertTrue(church_model.objects.filter(pk=record.pk).exists())

    def test_incompatible_legacy_reconciled_rejected_and_schema_rolled_back(self):
        self.addCleanup(self.migrate, self.after)
        apps, common = self.prepare_legacy()
        model = apps.get_model('secretaria', 'ReconciliacaoPastoralIgreja')
        legacy = model.objects.create(**common, estado='RECONCILED')
        snapshot = model.objects.values().get(pk=legacy.pk)
        columns_before = [col.name for col in connection.introspection.get_table_description(connection.cursor(), model._meta.db_table)]
        with self.assertRaises(IntegrityError):
            self.migrate(self.after)
        self.assertEqual(model.objects.values().get(pk=legacy.pk), snapshot)
        columns_after = [col.name for col in connection.introspection.get_table_description(connection.cursor(), model._meta.db_table)]
        self.assertEqual(columns_before, columns_after)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM django_migrations WHERE app='secretaria' AND name=%s", [self.after[1]],
            )
            self.assertFalse(cursor.fetchall())
        # Only deliberate test cleanup: do not infer a generation for this row.
        model.objects.all().delete()

    def test_legacy_conflict_and_suspended_preserved_without_inference(self):
        self.addCleanup(self.migrate, self.after)
        apps, common = self.prepare_legacy()
        model = apps.get_model('secretaria', 'ReconciliacaoPastoralIgreja')
        from django.utils import timezone
        instante = timezone.now()
        first = model.objects.create(**common, estado='CONFLICT', revisado_em=instante, substituida_em=instante)
        second = model.objects.create(**(common | {'revisao': 2}), estado='SUSPENDED')
        apps = self.migrate(self.after)
        model = apps.get_model('secretaria', 'ReconciliacaoPastoralIgreja')
        for pk, state in [(first.pk, 'CONFLICT'), (second.pk, 'SUSPENDED')]:
            record = model.objects.get(pk=pk)
            self.assertEqual(record.estado, state)
            self.assertIsNone(record.responsabilidade_pastoral_confirmada_id)
            self.assertFalse(record.sem_responsavel_confirmado)
