from unittest import skipUnless

from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import PROTECT, SET_NULL
from django.test import TransactionTestCase


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class PessoaUsuarioProtectMigrationTests(TransactionTestCase):
    def test_forward_and_reverse_change_state_without_changing_projection(self):
        before = ('secretaria', '10012_pessoa_usuario_vinculo_baseline')
        after = ('secretaria', '10013_protect_pessoa_usuario')
        self.addCleanup(lambda: MigrationExecutor(connection).migrate([after]))
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        apps = executor.loader.project_state([before]).apps
        user = apps.get_model('auth', 'User').objects.create(username='protect-migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(nome_fantasia='Protect', administrador_principal_id=user.pk)
        church = apps.get_model('configuracao', 'Igreja').objects.create(nome_igreja='Protect', ministerio_id=ministry.pk)
        tipo = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Protect')
        status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Protect')
        person_model = apps.get_model('secretaria', 'Pessoa')
        person = person_model.objects.create(nome='Protect', usuario_id=user.pk, igreja_id=church.pk,
                                            tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk)
        snapshot = person_model.objects.values().get(pk=person.pk)
        self.assertIs(person_model._meta.get_field('usuario').remote_field.on_delete, SET_NULL)
        executor = MigrationExecutor(connection)
        executor.migrate([after])
        model = executor.loader.project_state([after]).apps.get_model('secretaria', 'Pessoa')
        self.assertIs(model._meta.get_field('usuario').remote_field.on_delete, PROTECT)
        self.assertEqual(model._meta.base_manager_name, 'objects')
        self.assertEqual(model.objects.values().get(pk=person.pk), snapshot)
        self.assertFalse(executor.loader.project_state([after]).apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.exists())
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        model = executor.loader.project_state([before]).apps.get_model('secretaria', 'Pessoa')
        self.assertIs(model._meta.get_field('usuario').remote_field.on_delete, SET_NULL)
        self.assertEqual(model.objects.values().get(pk=person.pk), snapshot)
