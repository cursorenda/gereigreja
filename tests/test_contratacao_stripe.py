"""P3.8D: somente SQLite em memória e API Stripe simulada."""
from datetime import timedelta
from unittest.mock import patch

import stripe
from django.test import TestCase, TransactionTestCase, SimpleTestCase
from django.utils import timezone

from configuracao.models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura
from tests import test_limites_comerciais as capacidade


class ContratacaoStripeTests(TestCase):
    pessoa = capacidade.LimitesComerciaisTests.pessoa
    def setUp(self):
        rede = self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP real proibido')))
        self.addCleanup(rede.assert_not_called)
        capacidade.LimitesComerciaisTests.setUp(self)
        self.assinatura.delete()
        self.ministerio.stripe_customer_id = 'cus_primeira'
        self.ministerio.save(update_fields=['stripe_customer_id'])
        self.plano.stripe_price_id_mensal = 'price_primeira'
        self.plano.save(update_fields=['stripe_price_id_mensal'])
        self.subs = self.enterContext(patch('stripe.Subscription.list', return_value={'data': [], 'has_more': False}))
        self.sub_get = self.enterContext(patch('stripe.Subscription.retrieve', return_value={'id': 'sub_antiga', 'status': 'canceled', 'customer': 'cus_primeira'}))
        self.sessoes = self.enterContext(patch('stripe.checkout.Session.list', return_value={'data': [], 'has_more': False}))
        self.faturas = self.enterContext(patch('stripe.Invoice.list', return_value={'data': [], 'has_more': False}))
        self.customer = self.enterContext(patch('stripe.Customer.create', return_value={'id': 'cus_primeira'}))
        self.customer_get = self.enterContext(patch('stripe.Customer.retrieve', return_value={'id': 'cus_primeira', 'metadata': {}}))
        self.sessao = dict(id='cs_primeira', customer='cus_primeira', mode='subscription', status='open', url='https://checkout.stripe.com/c/pay/ficticio')
        self.create = self.enterContext(patch('stripe.checkout.Session.create', return_value=self.sessao))
        self.retrieve = self.enterContext(patch('stripe.checkout.Session.retrieve', return_value=self.sessao))
        self.modify = self.enterContext(patch('stripe.Subscription.modify', side_effect=AssertionError('Sem política de proration')))
        self.nova_sub = self.enterContext(patch('stripe.Subscription.create', side_effect=AssertionError('Somente Checkout autorizado')))

    def contratar(self, **dados):
        return self.client.post(self.billing, {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'} | dados)

    def test_primeira_assinatura_checkout_sem_ativacao_antecipada(self):
        resposta = self.contratar()
        self.assertRedirects(resposta, self.sessao['url'], fetch_redirect_response=False)
        intent = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((intent.estado_pagamento, intent.stripe_checkout_id), ('aguardando', 'cs_primeira'))
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())
        self.assertFalse(HistoricoAssinatura.objects.exists())
        self.assertEqual(self.create.call_args.kwargs['customer'], 'cus_primeira')
        self.assertEqual(self.create.call_args.kwargs['line_items'], [{'price': 'price_primeira', 'quantity': 1}])
        self.modify.assert_not_called()
        self.nova_sub.assert_not_called()

    def test_repeticao_reutiliza_checkout(self):
        self.contratar()
        self.contratar()
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)

    def test_timeout_reutiliza_parametros_e_chave(self):
        self.create.side_effect = [stripe.error.APIConnectionError('timeout fictício'), self.sessao]
        self.assertEqual(self.contratar().status_code, 302)
        intent = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual(intent.estado_sincronizacao, 'pendente')
        self.contratar()
        self.assertEqual(self.create.call_args_list[0], self.create.call_args_list[1])
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)

    def test_customer_primeiro_cadastro_tambem_tem_idempotencia(self):
        self.ministerio.stripe_customer_id = None
        self.ministerio.save(update_fields=['stripe_customer_id'])
        self.customer.side_effect = [stripe.error.APIConnectionError('timeout fictício'), {'id': 'cus_primeira'}]
        self.contratar()
        self.contratar()
        self.assertEqual(self.customer.call_args_list[0], self.customer.call_args_list[1])
        self.assertEqual(self.create.call_count, 1)

    def test_erro_definitivo_nao_faz_retry_automatico(self):
        self.create.side_effect = stripe.error.InvalidRequestError('price inexistente', 'line_items')
        self.contratar()
        self.contratar()
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_sincronizacao, 'excecao')

    def test_resultado_incerto_antigo_exige_conciliacao(self):
        self.create.side_effect = stripe.error.APIConnectionError('timeout fictício')
        self.contratar()
        AlteracaoAssinaturaPaga.objects.update(checkout_tentado_em=timezone.now() - timedelta(hours=25))
        self.contratar()
        self.assertEqual(self.create.call_count, 1)

    def test_recorrencias_nao_terminais_impedem_novo_checkout(self):
        for status in ('active', 'trialing', 'past_due', 'unpaid', 'paused', 'incomplete', 'desconhecido'):
            with self.subTest(status=status):
                self.subs.return_value = {'data': [{'id': 'sub_existente', 'status': status}], 'has_more': False}
                self.assertEqual(self.contratar().status_code, 302)
        self.create.assert_not_called()
        self.modify.assert_not_called()

    def test_upgrade_e_downgrade_vigentes_aguardam_politica_comercial(self):
        from configuracao.models import Plano
        atual = AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano, status='ativa',
            data_inicio=timezone.now(), data_fim=timezone.now() + timedelta(days=20), id_transacao_gateway='sub_antiga')
        fim = atual.data_fim
        for nome, preco in (('downgrade', 20), ('upgrade', 120)):
            with self.subTest(operacao=nome):
                destino = Plano.objects.create(codigo_plano=f'{nome}-p38d', nome='essencial' if nome == 'downgrade' else 'rede', preco_mensal=preco,
                    stripe_price_id_mensal=f'price_{nome}', contratacao_publica_liberada=True, liberado_publicamente=True)
                self.contratar(plano_id=destino.pk)
                self.create.assert_not_called()
                self.modify.assert_not_called()
                atual.refresh_from_db()
                self.assertEqual((atual.id_transacao_gateway, atual.plano_id, atual.data_fim), ('sub_antiga', self.plano.pk, fim))

    def test_cancelada_sem_direitos_restantes_pode_contratar_novamente(self):
        AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano, status='cancelada',
            data_inicio=timezone.now() - timedelta(days=40), data_fim=timezone.now() - timedelta(days=10), id_transacao_gateway='sub_antiga')
        self.subs.return_value = {'data': [{'id': 'sub_antiga', 'status': 'canceled'}], 'has_more': False}
        self.assertRedirects(self.contratar(), self.sessao['url'], fetch_redirect_response=False)
        self.sub_get.assert_called()

    def test_fatura_pendente_bloqueia_nova_cobranca(self):
        self.faturas.return_value = {'data': [{'id': 'in_pendente', 'status': 'open'}], 'has_more': False}
        self.contratar()
        self.create.assert_not_called()

    def test_checkout_aberto_desconhecido_bloqueia_duplicidade(self):
        self.sessoes.return_value = {'data': [{'id': 'cs_outro', 'mode': 'subscription'}], 'has_more': False}
        self.contratar()
        self.create.assert_not_called()

    def test_pagamento_pendente_regularizacao_nao_abre_checkout(self):
        AlteracaoAssinaturaPaga.objects.create(ministerio=self.ministerio, plano_solicitado=self.plano,
            estado_pagamento='confirmado', estado_ativacao='pendente', stripe_invoice_id='in_pendente')
        self.contratar()
        self.create.assert_not_called()

    def test_sem_permissao_nao_chama_stripe(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_user(username='sem-comercial'))
        self.contratar()
        self.create.assert_not_called()
        self.subs.assert_not_called()

    def test_dois_planos_nao_abrem_dois_checkouts(self):
        self.contratar()
        from configuracao.models import Plano
        outro = Plano.objects.create(codigo_plano='outro-p38d', nome='rede', preco_mensal=120,
            stripe_price_id_mensal='price_outro', contratacao_publica_liberada=True, liberado_publicamente=True)
        self.contratar(plano_id=outro.pk)
        self.assertEqual(self.create.call_count, 1)

    def test_rede_falha_na_inspecao_nao_cria_checkout(self):
        self.subs.side_effect = stripe.error.APIConnectionError('timeout fictício')
        self.contratar()
        self.create.assert_not_called()

    def test_sessao_expirada_nao_gera_outra_na_mesma_operacao(self):
        self.contratar()
        self.retrieve.return_value = self.sessao | {'status': 'expired', 'url': None}
        self.contratar()
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_pagamento, 'falhou')

    def test_falha_persistencia_apos_stripe_preserva_tentativa_para_retry(self):
        from django.db import OperationalError
        with patch('configuracao.services_contratacao_stripe._salvar_sessao', side_effect=OperationalError('falha local simulada')):
            self.contratar()
        intent = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual(intent.estado_sincronizacao, 'pendente')
        self.contratar()
        self.assertEqual(self.create.call_args_list[0], self.create.call_args_list[1])
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)

    def test_customer_compartilhado_entre_ministerios_e_bloqueado(self):
        from django.contrib.auth.models import User
        from configuracao.models import Ministerio
        Ministerio.objects.create(nome_fantasia='Outro fictício', ativo=True, stripe_customer_id='cus_primeira',
            administrador_principal=User.objects.create_user(username='outro-customer'))
        self.contratar()
        self.create.assert_not_called()

    def test_timeout_recupera_checkout_proprio_sem_nova_criacao(self):
        self.create.side_effect = stripe.error.APIConnectionError('timeout fictício')
        self.contratar()
        intent = AlteracaoAssinaturaPaga.objects.get()
        self.sessoes.return_value = {'data': [self.sessao | {'metadata': {'alteracao_paga_id': str(intent.pk)}}], 'has_more': False}
        self.assertRedirects(self.contratar(), self.sessao['url'], fetch_redirect_response=False)
        self.assertEqual(self.create.call_count, 1)

    def confirmar_pagamento(self):
        from django.urls import reverse
        agora = timezone.now()
        metadata = self.create.call_args.kwargs['metadata']
        sessao = self.sessao | dict(status='complete', payment_status='paid', amount_total=9000, currency='brl',
            invoice='in_primeira', metadata=metadata, subscription=dict(id='sub_nova', status='active', items={'data': [{
                'current_period_start': int(agora.timestamp()), 'current_period_end': int((agora + timedelta(days=30)).timestamp())}]}))
        with patch('stripe.Webhook.construct_event', return_value=dict(id='evt_primeira', type='checkout.session.completed',
                created=int(agora.timestamp()), data={'object': sessao})):
            resposta = self.client.post(reverse('configuracao:stripe_webhook'), '{}', content_type='application/json', HTTP_STRIPE_SIGNATURE='ficticia')
        self.assertEqual(resposta.status_code, 200)
        return AlteracaoAssinaturaPaga.objects.get()

    def test_capacidade_alterada_checkout_pagamento_e_revalidacao_sem_cobrar(self):
        self.contratar()
        self.pessoa()
        self.pessoa()
        excedente = self.pessoa()
        intent = self.confirmar_pagamento()
        self.assertEqual((intent.estado_pagamento, intent.estado_ativacao), ('confirmado', 'pendente'))
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=intent, status='paga').count(), 1)
        from configuracao.services_assinatura import salvar_pessoa_com_capacidade
        excedente.status_pessoa = self.inativo
        salvar_pessoa_com_capacidade(excedente, update_fields=['status_pessoa'])
        self.assertEqual(self.client.post(self.billing, {'revalidar_alteracao': intent.pk}).status_code, 302)
        intent.refresh_from_db()
        self.assertEqual(intent.estado_ativacao, 'ativada')
        self.assertEqual(self.create.call_count, 1)

    def test_nova_contratacao_cancelada_ativa_apenas_novo_periodo_pago(self):
        fim_anterior = timezone.now() - timedelta(days=10)
        anterior = AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano, status='cancelada',
            data_inicio=fim_anterior - timedelta(days=30), data_fim=fim_anterior, id_transacao_gateway='sub_antiga')
        self.contratar()
        intent = self.confirmar_pagamento()
        anterior.refresh_from_db()
        self.assertEqual(intent.fim_anterior, fim_anterior)
        self.assertEqual((intent.estado_ativacao, anterior.id_transacao_gateway), ('ativada', 'sub_nova'))
        self.assertEqual(anterior.data_fim, intent.periodo_fim)

    def test_customer_com_credito_ou_saldo_exige_decisao_comercial(self):
        self.customer_get.return_value = {'id': 'cus_primeira', 'balance': -2000}
        self.contratar()
        self.create.assert_not_called()

    def test_downgrade_gratuito_nao_oculta_recorrencia_conhecida(self):
        from configuracao.models import Plano
        atual = AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=self.plano, status='ativa',
            data_inicio=timezone.now(), data_fim=timezone.now() + timedelta(days=20), id_transacao_gateway='sub_antiga')
        fim = atual.data_fim
        pioneiro = Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', preco_mensal=0,
            contratacao_publica_liberada=True, liberado_publicamente=True)
        self.contratar(plano_id=pioneiro.pk)
        atual.refresh_from_db()
        self.assertEqual((atual.plano_id, atual.status, atual.data_fim), (self.plano.pk, 'ativa', fim))
        self.modify.assert_not_called()


class IntencaoDuravelStripeTests(TransactionTestCase):
    setUp = ContratacaoStripeTests.setUp
    contratar = ContratacaoStripeTests.contratar

    def test_intencao_commitada_e_visivel_antes_de_criar_customer(self):
        from django.db import connection
        self.ministerio.stripe_customer_id = None
        self.ministerio.save(update_fields=['stripe_customer_id'])

        def customer_externo(**kwargs):
            self.assertEqual(connection.vendor, 'sqlite')
            alvo = str(connection.settings_dict['NAME'])
            self.assertTrue(alvo == ':memory:' or 'mode=memory' in alvo)
            independente = connection.copy(alias='prova_commit_p38d')
            try:
                with independente.cursor() as cursor:
                    cursor.execute('SELECT COUNT(*) FROM configuracao_alteracaoassinaturapaga')
                    self.assertEqual(cursor.fetchone()[0], 1)
            finally:
                independente.close()
            raise stripe.error.APIConnectionError('resposta perdida depois do commit')

        self.customer.side_effect = customer_externo
        self.contratar()
        intent = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((intent.estado_pagamento, intent.estado_sincronizacao), ('aguardando', 'pendente'))
        self.create.assert_not_called()


class ContratoMigrationCheckoutTests(SimpleTestCase):
    def test_0046_declara_exatamente_os_campos_novos_sem_executar_migration(self):
        from importlib import import_module
        migration = import_module('configuracao.migrations.0046_alteracao_checkout_duravel').Migration
        self.assertEqual(migration.dependencies, [('configuracao', '0045_alteracaoassinaturapaga')])
        self.assertEqual({op.name for op in migration.operations}, {'requisicao_checkout', 'checkout_tentado_em'})
        for op in migration.operations:
            self.assertEqual(op.field.deconstruct()[1:], AlteracaoAssinaturaPaga._meta.get_field(op.name).deconstruct()[1:])
