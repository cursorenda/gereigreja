from datetime import timedelta
from unittest import skipUnless

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


@skipUnless(settings.MIGRATION_MODULES == {}, 'Requires core.settings_test_migrations.')
class PessoaUsuarioVinculoMigrationTests(TransactionTestCase):
    before = ('secretaria', '10010_reconciliacao_pastoral')
    after = ('secretaria', '10011_pessoa_usuario_vinculo')

    def migrate_to(self, target):
        return MigrationExecutor(connection).migrate([target]).apps

    def test_constraints_no_backfill_and_reverse_preserve_domain(self):
        self.addCleanup(self.migrate_to, self.after)
        apps = self.migrate_to(self.before)
        user = apps.get_model('auth', 'User').objects.create(username='association-migration')
        ministry = apps.get_model('configuracao', 'Ministerio').objects.create(nome_fantasia='Association', administrador_principal_id=user.pk)
        church = apps.get_model('configuracao', 'Igreja').objects.create(nome_igreja='Association', ministerio_id=ministry.pk)
        tipo = apps.get_model('secretaria', 'TipoPessoa').objects.create(nome='Association')
        status = apps.get_model('secretaria', 'StatusPessoa').objects.create(nome='Association')
        person_model = apps.get_model('secretaria', 'Pessoa')
        common_person = dict(igreja_id=church.pk, tipo_pessoa_id=tipo.pk, status_pessoa_id=status.pk)
        person = person_model.objects.create(nome='Com login', usuario_id=user.pk, **common_person)
        other = person_model.objects.create(nome='Sem login', **common_person)
        responsibility = apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.create(pessoa_id=person.pk, igreja_id=church.pk, criado_por_id=user.pk)
        now = timezone.now()
        reconciliation = apps.get_model('secretaria', 'ReconciliacaoPastoralIdentidade').objects.create(
            pessoa_id=person.pk, ministerio_id=ministry.pk, usuario_confirmado_id=user.pk,
            estado='RECONCILED', revisao=1, revisado_por_id=user.pk, revisado_em=now, motivo='Preservar',
        )
        apps = self.migrate_to(self.after)
        link_model = apps.get_model('secretaria', 'PessoaUsuarioVinculo')
        self.assertFalse(link_model.objects.exists())
        common = dict(pessoa_id=person.pk, usuario_id=user.pk, revisao=1, inicio=now, criado_por_id=user.pk, motivo='Decisão', origem='ADMIN')
        current = link_model.objects.create(**common)
        # Model histórico não executa clean/save: são constraints reais do DB.
        for changes in (
            dict(revisao=2),  # Uma corrente por Pessoa.
            dict(pessoa_id=other.pk),  # Um User corrente por Pessoa.
            dict(fim=now, encerrado_por_id=user.pk),  # Revisão repetida, mesmo encerrada.
            dict(revisao=0, fim=now, encerrado_por_id=user.pk),
            dict(revisao=2, fim=now - timedelta(seconds=1), encerrado_por_id=user.pk),
            dict(revisao=2, fim=now),
            dict(pessoa_id=other.pk, usuario_id=None, origem='UNKNOWN'),
        ):
            with self.subTest(changes=changes), self.assertRaises(IntegrityError), transaction.atomic():
                link_model.objects.create(**(common | changes))
        link_model.objects.filter(pk=current.pk).update(fim=now, encerrado_por_id=user.pk)
        null_link = link_model.objects.create(**(common | dict(revisao=2, usuario_id=None)))
        other_null = link_model.objects.create(**(common | dict(pessoa_id=other.pk, usuario_id=None)))
        self.assertNotEqual(null_link.pk, other_null.pk)
        link_model.objects.filter(pk=null_link.pk).update(fim=now, encerrado_por_id=user.pk)
        third = link_model.objects.create(**(common | dict(revisao=3)))
        self.assertNotEqual(third.pk, current.pk)
        apps = self.migrate_to(self.before)
        self.assertNotIn(link_model._meta.db_table, connection.introspection.table_names())
        self.assertEqual(apps.get_model('secretaria', 'Pessoa').objects.get(pk=person.pk).usuario_id, user.pk)
        self.assertIsNone(apps.get_model('secretaria', 'Pessoa').objects.get(pk=other.pk).usuario_id)
        self.assertTrue(apps.get_model('secretaria', 'ResponsabilidadePastoral').objects.filter(pk=responsibility.pk).exists())
        self.assertEqual(apps.get_model('secretaria', 'ReconciliacaoPastoralIdentidade').objects.get(pk=reconciliation.pk).usuario_confirmado_id, user.pk)
        self.assertEqual(apps.get_model('configuracao', 'Igreja').objects.get(pk=church.pk).ministerio_id, ministry.pk)
        self.assertTrue(apps.get_model('auth', 'User').objects.filter(pk=user.pk).exists())
