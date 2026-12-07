"""Aplica 0044–0046 em SQLite :memory: sobre o estado histórico 0043."""
from unittest import TestCase, skipUnless

from django.conf import settings
from django.db import connections, IntegrityError, transaction
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import ModelState


@skipUnless(settings.MIGRATION_MODULES == {}, 'Use core.settings_test_migrations.')
class AlteracoesPagasMigrationTests(TestCase):
    def test_migrations_preservam_historico_e_unicidade_por_fatura(self):
        alias = 'p38c_migration_memoria'
        config = connections.databases['default'].copy()
        self.assertEqual(config['ENGINE'], 'django.db.backends.sqlite3')
        # O runner transforma :memory: em URI compartilhada quando a mesma
        # execução inclui TestCase. Ambas as formas devem continuar em memória.
        self.assertTrue(connections['default'].creation.is_in_memory_db(config['NAME']))
        config['NAME'] = ':memory:'
        self.assertEqual(config['NAME'], ':memory:')
        connections.databases[alias] = config
        connection = connections[alias]
        def encerrar():
            connection.close()
            del connections[alias]
            del connections.databases[alias]
        self.addCleanup(encerrar)
        loader = MigrationLoader(None)
        state = loader.project_state([('configuracao', '0043_ministerio_is_demo')])
        modelos = {}
        def incluir(model):
            if model._meta.label_lower in modelos:
                return
            modelos[model._meta.label_lower] = model
            for field in model._meta.local_fields + model._meta.local_many_to_many:
                if field.is_relation and field.remote_field.model:
                    incluir(field.remote_field.model)
        for name in ('Ministerio', 'Plano', 'AssinaturaMinisterio', 'HistoricoAssinatura'):
            incluir(state.apps.get_model('configuracao', name))
        with connection.schema_editor() as editor:
            for model in modelos.values():
                editor.create_model(model)
        User = state.apps.get_model('auth', 'User')
        Ministerio = state.apps.get_model('configuracao', 'Ministerio')
        Historico = state.apps.get_model('configuracao', 'HistoricoAssinatura')
        user = User.objects.using(alias).create(username='migration-ficticio')
        ministerio = Ministerio.objects.using(alias).create(nome_fantasia='Fictício', administrador_principal_id=user.pk)
        from django.utils import timezone
        antigo = Historico.objects.using(alias).create(ministerio_id=ministerio.pk, tipo='mensalidade', status='paga', valor=20, data_inicio=timezone.now())
        antes = Historico.objects.using(alias).values().get(pk=antigo.pk)
        for name in ('0044_eventostripeprocessado', '0045_alteracaoassinaturapaga', '0046_alteracao_checkout_duravel'):
            with connection.schema_editor() as editor:
                state = loader.get_migration('configuracao', name).apply(state, editor)
        Historico = state.apps.get_model('configuracao', 'HistoricoAssinatura')
        depois = Historico.objects.using(alias).values().get(pk=antigo.pk)
        self.assertEqual({key: depois[key] for key in antes}, antes)
        self.assertIsNone(depois['alteracao_paga_id'])
        self.assertIsNone(depois['stripe_invoice_id'])
        Alteracao = state.apps.get_model('configuracao', 'AlteracaoAssinaturaPaga')
        for invoice in ('in_periodo_1', 'in_periodo_2'):
            Alteracao.objects.using(alias).create(ministerio_id=ministerio.pk, stripe_subscription_id='sub_unica', stripe_invoice_id=invoice)
        with self.assertRaises(IntegrityError), transaction.atomic(using=alias):
            Alteracao.objects.using(alias).create(ministerio_id=ministerio.pk, stripe_invoice_id='in_periodo_1')
        from configuracao.models import AlteracaoAssinaturaPaga
        def campos(fields):
            return {name: field.deconstruct()[1:] for name, field in fields.items()}
        self.assertEqual(campos(ModelState.from_model(AlteracaoAssinaturaPaga).fields), campos(state.models['configuracao', 'alteracaoassinaturapaga'].fields))
