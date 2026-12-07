"""Ensaio futuro progressivo 0043–0046: somente banco administrativo P3.13 vazio.

unittest.TestCase intencional: não criar previamente o schema latest pelo runner.
Sem reversão de migrations, limpeza de tabelas ou remoção automática de banco.
"""
from datetime import timedelta
from unittest import TestCase, skipUnless
from unittest.mock import patch

from django.conf import settings
from django.db import connection, IntegrityError, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone


@skipUnless(connection.vendor == 'postgresql' and getattr(settings, 'P313_HOMOLOGACAO', False),
            'Requer cluster P3.13 autorizado e banco administrativo novo/vazio.')
class CadeiaComercialPostgreSQLTests(TestCase):
    def setUp(self):
        rede = self.enterContext(patch('requests.sessions.Session.request',
            side_effect=AssertionError('HTTP externo proibido no ensaio histórico')))
        self.addCleanup(rede.assert_not_called)

    def test_0043_0046_preservam_registros_sinteticos(self):
        self.assertEqual(connection.settings_dict['NAME'], settings.P313_ALVO['admin'])
        self.assertEqual(connection.introspection.table_names(), [], 'Não migrar banco existente: autorize alvo novo.')
        executor = MigrationExecutor(connection)
        alvo43 = [('configuracao', '0043_ministerio_is_demo')]
        executor.migrate(alvo43)
        estado = executor.loader.project_state(alvo43)
        modelos = {nome: estado.apps.get_model('configuracao', nome) for nome in
                   ('Ministerio', 'Igreja', 'Plano', 'AssinaturaMinisterio', 'HistoricoAssinatura')}
        usuario = estado.apps.get_model('auth', 'User').objects.create(username='p313_historico_sintetico')
        usuario_antes = estado.apps.get_model('auth', 'User').objects.values().get(pk=usuario.pk)
        ministerio = modelos['Ministerio'].objects.create(nome_fantasia='P313 histórico',
            administrador_principal_id=usuario.pk, ativo=False)
        igreja = modelos['Igreja'].objects.create(ministerio_id=ministerio.pk,
            nome_igreja='Comunidade sintética distinta', tipo_igreja='independente')
        plano = modelos['Plano'].objects.create(codigo_plano='p313_historico', nome='crescimento', preco_mensal=90)
        agora = timezone.now()
        assinatura = modelos['AssinaturaMinisterio'].objects.create(ministerio_id=ministerio.pk, plano_id=plano.pk,
            status='ativa', data_inicio=agora, data_fim=agora + timedelta(days=30))
        historico = modelos['HistoricoAssinatura'].objects.create(ministerio_id=ministerio.pk, plano_id=plano.pk,
            tipo='mensalidade', status='paga', valor=90, data_inicio=agora,
            observacao='Pagamento sintético legado. invoice_id=in_p313_legada; subscription_id=sub_p313_historica')
        registros = {'Ministerio': ministerio, 'Igreja': igreja, 'Plano': plano,
                     'AssinaturaMinisterio': assinatura, 'HistoricoAssinatura': historico}
        antes = {nome: modelos[nome].objects.values().get(pk=obj.pk) for nome, obj in registros.items()}
        for migration in ('0044_eventostripeprocessado', '0045_alteracaoassinaturapaga', '0046_alteracao_checkout_duravel'):
            with self.subTest(migration=migration):
                executor = MigrationExecutor(connection)
                destino = [('configuracao', migration)]
                executor.migrate(destino)
                estado = executor.loader.project_state(destino)
                self.assertEqual(estado.apps.get_model('auth', 'User').objects.values().get(pk=usuario.pk), usuario_antes)
                for nome, original in antes.items():
                    atual = estado.apps.get_model('configuracao', nome).objects.values().get(pk=original['id'])
                    self.assertEqual({campo: atual[campo] for campo in original}, original)
        Historico = estado.apps.get_model('configuracao', 'HistoricoAssinatura')
        legado = Historico.objects.get(pk=historico.pk)
        self.assertIsNone(legado.stripe_invoice_id)
        self.assertIsNone(legado.alteracao_paga_id)
        Alteracao = estado.apps.get_model('configuracao', 'AlteracaoAssinaturaPaga')
        for invoice in ('in_p313_periodo1', 'in_p313_periodo2'):
            Alteracao.objects.create(ministerio_id=ministerio.pk, stripe_subscription_id='sub_p313_historica',
                                     stripe_invoice_id=invoice)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Alteracao.objects.create(ministerio_id=ministerio.pk, stripe_invoice_id='in_p313_periodo1')
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, Alteracao._meta.db_table)
        for coluna in ('stripe_invoice_id', 'stripe_checkout_id'):
            self.assertTrue(any(c['unique'] and c['columns'] == [coluna] for c in constraints.values()), coluna)
        self.assertTrue(any(c['index'] and c['columns'] == ['stripe_subscription_id']
                            for c in constraints.values()), 'Índice de subscription ausente')
        self.assertTrue(any(c['foreign_key'] == ('configuracao_ministerio', 'id')
                            and c['columns'] == ['ministerio_id'] for c in constraints.values()))
        with connection.cursor() as cursor:
            historico_constraints = connection.introspection.get_constraints(cursor, Historico._meta.db_table)
        self.assertTrue(any(c['foreign_key'] == (Alteracao._meta.db_table, 'id')
                            and c['columns'] == ['alteracao_paga_id'] for c in historico_constraints.values()))
        self.assertTrue(any(c['unique'] and c['columns'] == ['stripe_invoice_id']
                            for c in historico_constraints.values()))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Alteracao.objects.create(ministerio_id=-1, stripe_invoice_id='in_p313_sem_ministerio')
        Evento = estado.apps.get_model('configuracao', 'EventoStripeProcessado')
        Evento.objects.create(ministerio_id=ministerio.pk, evento_id='evt_p313_unico', tipo='invoice.paid')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Evento.objects.create(ministerio_id=ministerio.pk, evento_id='evt_p313_unico', tipo='invoice.paid')
        self.assertEqual(Alteracao.objects.count(), 2)
        self.assertEqual(Evento.objects.count(), 1)
        self.assertEqual(Historico.objects.count(), 1)
        from configuracao.services_pioneiro import inicializar_pioneiro
        pioneiro, criado = inicializar_pioneiro()
        repetido, recriado = inicializar_pioneiro()
        self.assertTrue(criado)
        self.assertFalse(recriado)
        self.assertEqual(pioneiro.pk, repetido.pk)
        self.assertEqual((pioneiro.preco_mensal, pioneiro.preco_anual), (0, 0))
        Assinatura = estado.apps.get_model('configuracao', 'AssinaturaMinisterio')
        with self.assertRaisesRegex(RuntimeError, '^rollback sintético P313$'):
            with transaction.atomic():
                Assinatura.objects.filter(pk=assinatura.pk).update(status='cancelada')
                Historico.objects.create(ministerio_id=ministerio.pk, tipo='mensalidade',
                    status='paga', valor=180, data_inicio=agora)
                raise RuntimeError('rollback sintético P313')
        self.assertEqual(Assinatura.objects.get(pk=assinatura.pk).status, antes['AssinaturaMinisterio']['status'])
        self.assertEqual(Historico.objects.count(), 1)
        self.assertEqual(Historico.objects.get(pk=historico.pk).valor, antes['HistoricoAssinatura']['valor'])
