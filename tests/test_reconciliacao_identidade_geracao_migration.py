from unittest import skipUnless

from django.conf import settings
from django.db import connection, IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import PROTECT, ProtectedError
from django.test import TransactionTestCase


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class ReconciliacaoIdentidadeGeracaoMigrationTests(TransactionTestCase):
    before = ('secretaria', '10013_protect_pessoa_usuario')
    after = ('secretaria', '10014_reconciliacao_identidade_geracao')

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def test_schema_only_constraints_protect_and_no_automatic_reconciliation(self):
        self.addCleanup(self.migrate, self.after)
        apps = self.migrate(self.before)
        user = apps.get_model('auth', 'User').objects.create(username='generation-migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(nome_fantasia='Generation', administrador_principal_id=user.pk)
        church = apps.get_model('configuracao', 'Igreja').objects.create(nome_igreja='Generation', ministerio_id=ministry.pk)
        tipo = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Generation')
        status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Generation')
        person = apps.get_model('secretaria', 'Pessoa').objects.create(nome='Generation', usuario_id=user.pk, igreja_id=church.pk,
                                                                      tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk)
        link = apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.create(
            pessoa_id=person.pk, usuario_id=user.pk, criado_por_id=user.pk,
            revisao=1, motivo='Observed', origem='BASELINE')
        before = apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.values().get(pk=link.pk)
        apps = self.migrate(self.after)
        identity = apps.get_model('secretaria', 'ReconciliacaoPastoralIdentidade')
        self.assertFalse(identity.objects.exists())
        field = identity._meta.get_field('vinculo_usuario_confirmado')
        self.assertTrue(field.null)
        self.assertTrue(field.blank)
        self.assertIs(field.remote_field.on_delete, PROTECT)
        self.assertEqual(apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.values().get(pk=link.pk), before)
        with connection.cursor() as cursor:
            self.assertIn('rec_ident_vinculo_estado', connection.introspection.get_constraints(cursor, identity._meta.db_table))
        common = dict(pessoa_id=person.pk, ministerio_id=ministry.pk, revisado_por_id=user.pk, motivo='Explicit review', revisao=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            identity.objects.create(**common, estado='RECONCILED')
        for state in ('CONFLICT', 'SUSPENDED'):
            with self.assertRaises(IntegrityError), transaction.atomic():
                identity.objects.create(**common, estado=state, vinculo_usuario_confirmado_id=link.pk)
        identity.objects.create(**common, estado='RECONCILED', vinculo_usuario_confirmado_id=link.pk, usuario_confirmado_id=user.pk)
        with self.assertRaises(ProtectedError):
            apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.get(pk=link.pk).delete()
        # Reverse removes only FK/constraint, keeping the decision and baselines.
        apps = self.migrate(self.before)
        self.assertEqual(apps.get_model('secretaria', 'ReconciliacaoPastoralIdentidade').objects.count(), 1)
        self.assertEqual(apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.values().get(pk=link.pk), before)
        # The structural migration intentionally cannot infer a confirmed link for
        # old RECONCILED rows. Restore a compatible state for test cleanup only.
        apps.get_model('secretaria', 'ReconciliacaoPastoralIdentidade').objects.all().delete()
