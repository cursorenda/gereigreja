from datetime import timedelta
from unittest import skipUnless

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class ReconciliacaoPastoralMigrationTests(TransactionTestCase):
    before = ('secretaria', '10009_responsabilidade_pastoral')
    after = ('secretaria', '10010_reconciliacao_pastoral')

    def migrate_to(self, target):
        return MigrationExecutor(connection).migrate([target]).apps

    def test_structure_database_constraints_and_reverse_preserve_original_domain(self):
        self.addCleanup(self.migrate_to, self.after)
        apps = self.migrate_to(self.before)
        user = apps.get_model('auth', 'User').objects.create(username='reconciliation_migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(nome_fantasia='Reconciliation', administrador_principal_id=user.pk)
        church = apps.get_model('configuracao', 'Igreja').objects.create(nome_igreja='Reconciliation', ministerio_id=ministry.pk)
        tipo = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Reconciliation')
        status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Reconciliation')
        person = apps.get_model('secretaria', 'Pessoa').objects.create(
            nome='Sem login', igreja_id=church.pk, tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk,
        )
        responsibility = apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.create(
            pessoa_id=person.pk, igreja_id=church.pk, criado_por_id=user.pk,
        )
        apps = self.migrate_to(self.after)
        identity = apps.get_model('secretaria', 'ReconciliacaoPastoralIdentidade')
        church_model = apps.get_model('secretaria', 'ReconciliacaoPastoralIgreja')
        self.assertFalse(identity.objects.exists())
        self.assertFalse(church_model.objects.exists())
        now = timezone.now()
        common = dict(estado='RECONCILED', revisao=1, revisado_por_id=user.pk, revisado_em=now, motivo='Revisão estrutural')
        for model, anchor in (
            (identity, dict(pessoa_id=person.pk, ministerio_id=ministry.pk)),
            (church_model, dict(igreja_id=church.pk, ministerio_revisado_id=ministry.pk)),
        ):
            with self.subTest(model=model.__name__):
                current = model.objects.create(**anchor, **common)
                # Model histórico não executa clean/save: defesa efetiva do DB.
                for changes in (
                    dict(revisao=2),  # Segunda atual, mesmo com outra revisão.
                    dict(substituida_em=now),  # Mesmo número da revisão 1.
                    dict(revisao=0, substituida_em=now),
                    dict(revisao=3, estado='PENDING', substituida_em=now),
                    dict(revisao=3, substituida_em=now - timedelta(seconds=1)),
                ):
                    with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                        model.objects.create(**anchor, **(common | changes))
                model.objects.filter(pk=current.pk).update(substituida_em=now)
                new = model.objects.create(**anchor, **(common | dict(revisao=2, estado='SUSPENDED')))
                self.assertNotEqual(current.pk, new.pk)
                self.assertEqual(model.objects.count(), 2)
                self.assertEqual(model.objects.filter(substituida_em__isnull=True).count(), 1)
        # Reverse elimina apenas as duas estruturas novas e seus próprios dados.
        apps = self.migrate_to(self.before)
        tables = connection.introspection.table_names()
        self.assertNotIn(identity._meta.db_table, tables)
        self.assertNotIn(church_model._meta.db_table, tables)
        self.assertTrue(apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.filter(pk=responsibility.pk).exists())
        self.assertIsNone(apps.get_model('secretaria', 'Pessoa').objects.get(pk=person.pk).usuario_id)
        self.assertEqual(apps.get_model('configuracao', 'Igreja').objects.get(pk=church.pk).ministerio_id, ministry.pk)
