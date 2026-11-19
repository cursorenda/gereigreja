from unittest import skipUnless

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class BaselinePessoaUsuarioMigrationTests(TransactionTestCase):
    before = ('secretaria', '10011_pessoa_usuario_vinculo')
    after = ('secretaria', '10012_pessoa_usuario_vinculo_baseline')

    def migrate_to(self, target):
        return MigrationExecutor(connection).migrate([target]).apps

    def test_origin_constraint_expands_without_changing_existing_association(self):
        self.addCleanup(self.migrate_to, self.after)
        apps = self.migrate_to(self.before)
        user = apps.get_model('auth', 'User').objects.create(username='baseline-migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(nome_fantasia='Baseline', administrador_principal_id=user.pk)
        church = apps.get_model('configuracao', 'Igreja').objects.create(nome_igreja='Baseline', ministerio_id=ministry.pk)
        tipo = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Baseline')
        status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Baseline')
        person_model = apps.get_model('secretaria', 'Pessoa')
        person = person_model.objects.create(nome='Observação', usuario_id=user.pk, igreja_id=church.pk, tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk)
        link_model = apps.get_model('secretaria', 'PessoaUsuarioVinculo')
        values = dict(pessoa_id=person.pk, usuario_id=user.pk, revisao=1, criado_por_id=user.pk, motivo='Normal', origem='ADMIN')
        link = link_model.objects.create(**values)
        before = link_model.objects.values().get(pk=link.pk)
        apps = self.migrate_to(self.after)
        link_model = apps.get_model('secretaria', 'PessoaUsuarioVinculo')
        self.assertEqual(link_model.objects.values().get(pk=link.pk), before)
        self.assertEqual(link_model.objects.count(), 1)
        # Reverse é seguro enquanto não há valores BASELINE: sem conversão de dados.
        apps = self.migrate_to(self.before)
        self.assertEqual(apps.get_model('secretaria', 'PessoaUsuarioVinculo').objects.values().get(pk=link.pk), before)
        apps = self.migrate_to(self.after)
        other = apps.get_model('secretaria', 'Pessoa').objects.create(nome='Sem login', igreja_id=church.pk, tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk)
        link_model = apps.get_model('secretaria', 'PessoaUsuarioVinculo')
        other_values = values | dict(pessoa_id=other.pk, usuario_id=None, origem='UNKNOWN')
        with self.assertRaises(IntegrityError), transaction.atomic():
            link_model.objects.create(**other_values)
        baseline = link_model.objects.create(**(other_values | dict(origem='BASELINE')))
        self.assertEqual(baseline.origem, 'BASELINE')
        self.assertEqual(apps.get_model('secretaria', 'Pessoa').objects.get(pk=person.pk).usuario_id, user.pk)
