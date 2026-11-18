from datetime import date
from unittest import skipUnless

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class ResponsabilidadePastoralMigrationTests(TransactionTestCase):
    before = ('secretaria', '10008_pessoa_naturalidade_cidade')
    after = ('secretaria', '10009_responsabilidade_pastoral')

    def _migrate(self, target):
        return MigrationExecutor(connection).migrate([target]).apps

    def test_structure_without_backfill_and_database_invariants(self):
        self.addCleanup(self._migrate, self.after)
        apps = self._migrate(self.before)
        user = apps.get_model('auth', 'User').objects.create(username='pastoral_migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(
            nome_fantasia='Pastoral', administrador_principal_id=user.pk,
        )
        church = apps.get_model('configuracao', 'Igreja').objects.create(
            nome_igreja='Pastoral', ministerio_id=ministry.pk, pastor_local='Nome legado',
        )
        tipo = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Pastoral')
        status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Ativo')
        person = apps.get_model('secretaria', 'Pessoa').objects.create(
            nome='Pessoa sem login', igreja_id=church.pk,
            tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk,
        )
        apps = self._migrate(self.after)
        model = apps.get_model('secretaria', 'ResponsabilidadePastoral')
        self.assertFalse(model.objects.exists())
        self.assertEqual(apps.get_model('configuracao', 'Igreja').objects.get(pk=church.pk).pastor_local, 'Nome legado')
        values = dict(pessoa_id=person.pk, igreja_id=church.pk, criado_por_id=user.pk, data_inicio=date(2026, 1, 1))
        first = model.objects.create(**values)
        # Historical models bypass save/full_clean: rejection comes from the DB.
        with self.assertRaises(IntegrityError), transaction.atomic():
            model.objects.create(**values)
        for changes in (
            dict(data_fim=date(2025, 12, 31), encerrado_por_id=user.pk),
            dict(data_fim=date(2026, 2, 1)),
        ):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                model.objects.filter(pk=first.pk).update(**changes)
        model.objects.filter(pk=first.pk).update(data_fim=date(2026, 2, 1), encerrado_por_id=user.pk)
        second = model.objects.create(**values)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(model.objects.count(), 2)
        self.assertEqual(model.objects.filter(data_fim__isnull=True).count(), 1)
