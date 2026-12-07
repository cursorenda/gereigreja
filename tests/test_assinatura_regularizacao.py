"""P3.8: transições comerciais com Stripe simulado e banco temporário."""
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from configuracao.models import HistoricoAssinatura, Igreja, Plano
from configuracao.services_assinatura import assinatura_esta_regular
from tests import test_limites_comerciais as capacidade


class AssinaturaRegularizacaoTests(TestCase):
    def test_login_e_gestao_permanecem_apos_carencia_sem_fallback(self):
        from django.test import Client
        from configuracao.services_assinatura import usuario_pode_usar_modulo
        self.pioneiro(preco_mensal=0, preco_anual=0, limite_membros=100, limite_igrejas=1)
        self.assinatura.id_transacao_gateway = 'sub_pendente_c4'
        self.assinatura.status = 'pendente_pagamento'
        self.assinatura.data_fim_graca_inadimplencia = timezone.now() - timedelta(days=1)
        self.assinatura.save()
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'secretaria'))
        client = Client(enforce_csrf_checks=True)
        login = reverse('login')
        self.assertEqual(client.get(login).status_code, 200)
        response = client.post(login, {'username': self.user.username, 'password': 'Teste!973Forte',
            'csrfmiddlewaretoken': client.cookies['csrftoken'].value})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.session['_auth_user_id'], str(self.user.pk))
        response = client.get(self.billing)
        self.assertContains(response, 'acesso operacional pago suspenso')
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('pendente_pagamento', self.plano.pk))
        self.assertNotEqual(client.get(reverse('secretaria:dashboard')).status_code, 200)

    def test_vencida_com_recorrencia_aberta_nao_libera_modulos_por_elegibilidade_gratuita(self):
        from configuracao.services_assinatura import usuario_pode_usar_modulo
        self.pioneiro(preco_mensal=0, preco_anual=0, limite_membros=100, limite_igrejas=1)
        self.assinatura.id_transacao_gateway = 'sub_historica_c4'
        self.assinatura.status = 'vencida'
        self.assinatura.save()
        self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'secretaria'))
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'vencida')

    def test_trial_expirado_nao_concede_pioneiro_com_preco_anual(self):
        self.pioneiro(preco_anual=100)
        self.assinatura.trial_ativo = True
        self.assinatura.data_inicio_trial = timezone.now() - timedelta(days=20)
        self.assinatura.save()
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
        self.assertTrue(self.assinatura.trial_ativo)

    def test_cancelamento_nao_concede_pioneiro_com_preco_mensal(self):
        self.pioneiro(preco_mensal=10)
        self.assertEqual(self.evento('customer.subscription.deleted', {'customer': 'cus_p38_ficticio'}).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('cancelada', self.plano.pk))

    def test_carencia_expirada_nao_concede_pioneiro_com_preco_anual(self):
        self.pioneiro(preco_anual=100)
        self.assinatura.status = 'pendente_pagamento'
        self.assinatura.data_fim_graca_inadimplencia = timezone.now() - timedelta(days=1)
        self.assinatura.save()
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('pendente_pagamento', self.plano.pk))

    def setUp(self):
        from types import SimpleNamespace
        rede = self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('Rede proibida neste teste')))
        self.addCleanup(rede.assert_not_called)
        self.enterContext(patch('configuracao.views.stripe.Invoice.list', return_value=SimpleNamespace(data=[])))
        capacidade.LimitesComerciaisTests.setUp(self)
    pessoa = capacidade.LimitesComerciaisTests.pessoa

    def evento(self, tipo, objeto):
        from configuracao.models import AssinaturaMinisterio
        objeto = dict(objeto)
        sub_id = objeto.get('subscription') if isinstance(objeto.get('subscription'), str) else 'sub_p38'
        if tipo.startswith('customer.subscription.'):
            objeto.setdefault('id', sub_id)
        elif tipo.startswith('invoice.'):
            objeto.setdefault('id', f'in_{tipo}')
            objeto.setdefault('subscription', sub_id)
        atual = AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).first()
        if atual and not atual.id_transacao_gateway:
            atual.id_transacao_gateway = sub_id
            atual.save(update_fields=['id_transacao_gateway'])
        self.ministerio.stripe_customer_id = 'cus_p38_ficticio'
        self.ministerio.save(update_fields=['stripe_customer_id'])
        with patch('configuracao.views.stripe.Webhook.construct_event', return_value={
            'id': f'evt_p38_{tipo}', 'type': tipo, 'data': {'object': objeto},
        }):
            return self.client.post(reverse('configuracao:stripe_webhook'), '{}',
                content_type='application/json', HTTP_STRIPE_SIGNATURE='assinatura_ficticia')

    def pioneiro(self, **kwargs):
        return Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', **kwargs)

    def test_cancelamento_sem_pioneiro_confirma_sem_500_e_preserva_historico(self):
        historico = HistoricoAssinatura.objects.create(ministerio=self.ministerio, plano=self.plano,
            tipo='mensalidade', valor=90, status='paga', data_inicio=timezone.now())
        resposta = self.evento('customer.subscription.deleted', {'customer': 'cus_p38_ficticio'})
        self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'cancelada')
        self.assertTrue(HistoricoAssinatura.objects.filter(pk=historico.pk, status='paga').exists())
        self.assertEqual(self.client.get(self.billing).status_code, 200)

    def test_cancelamento_nao_concede_pioneiro_inativo(self):
        self.pioneiro(ativo=False)
        resposta = self.evento('customer.subscription.deleted', {'customer': 'cus_p38_ficticio'})
        self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('cancelada', self.plano.pk))

    def test_cancelamento_nao_faz_downgrade_sem_capacidade_de_igrejas(self):
        self.pioneiro(limite_igrejas=1, limite_membros=0)
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Segunda P38')
        resposta = self.evento('customer.subscription.deleted', {'customer': 'cus_p38_ficticio'})
        self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('cancelada', self.plano.pk))
        self.assertEqual(self.ministerio.igrejas.count(), 2)

    def test_trial_expirado_nao_concede_pioneiro_sem_capacidade(self):
        self.pioneiro(limite_membros=1, limite_igrejas=0)
        self.pessoa()
        self.pessoa()
        self.assinatura.trial_ativo = True
        self.assinatura.data_inicio_trial = timezone.now() - timedelta(days=20)
        self.assinatura.save(update_fields=['trial_ativo', 'data_inicio_trial'])
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
        self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assertEqual(self.igreja.membros.filter(status_pessoa=self.ativo).count(), 2)

    def test_expiracao_sem_pioneiro_orienta_regularizacao(self):
        self.assinatura.trial_ativo = True
        self.assinatura.data_inicio_trial = timezone.now() - timedelta(days=20)
        self.assinatura.save(update_fields=['trial_ativo', 'data_inicio_trial'])
        resposta = self.client.get(self.billing)
        self.assertContains(resposta, 'Pioneiro indisponível')
        self.assertFalse(Plano.objects.filter(codigo_plano='pioneiro').exists())

    def test_carencia_expirada_nao_reduz_plano_abaixo_de_igrejas(self):
        self.pioneiro(limite_igrejas=1, limite_membros=0)
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Segunda carência')
        self.assinatura.status = 'pendente_pagamento'
        self.assinatura.data_fim_graca_inadimplencia = timezone.now() - timedelta(days=1)
        self.assinatura.save(update_fields=['status', 'data_fim_graca_inadimplencia'])
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('pendente_pagamento', self.plano.pk))
        self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))

    def test_primeira_falha_de_pagamento_inicia_carencia_sem_500(self):
        from notificacoes.models import Notificacao
        resposta = self.evento('invoice.payment_failed', {'customer': 'cus_p38_ficticio'})
        self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.tentativas_falha_pagamento, 1)
        self.assertEqual(self.assinatura.status, 'pendente_pagamento')
        self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assertTrue(Notificacao.objects.filter(user=self.user, ministerio=self.ministerio).exists())

    @patch('configuracao.views.stripe.checkout.Session.retrieve')
    def test_retorno_de_checkout_nao_pago_nao_libera_plano_superior(self, retrieve):
        superior = Plano.objects.create(codigo_plano='superior-p38', nome='rede', preco_mensal=200)
        retrieve.return_value = {'id': 'cs_p38', 'mode': 'subscription', 'status': 'complete',
            'payment_status': 'unpaid', 'metadata': {'ministerio_id': self.ministerio.pk,
                'plano_id': superior.pk, 'ciclo_pagamento': 'mensal'},
            'subscription': {'id': 'sub_p38'}, 'customer': 'cus_p38_ficticio'}
        self.assertEqual(self.client.get(self.billing, {'status': 'success', 'session_id': 'cs_p38'}).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
        self.assertFalse(HistoricoAssinatura.objects.filter(plano=superior, status='paga').exists())

    def test_webhook_duplicado_nao_incrementa_falhas_novamente(self):
        self.assinatura.tentativas_falha_pagamento = 1
        self.assinatura.save(update_fields=['tentativas_falha_pagamento'])
        for _ in range(2):
            resposta = self.evento('invoice.payment_failed', {'customer': 'cus_p38_ficticio'})
            self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.tentativas_falha_pagamento, 2)

    def test_invoice_repetida_apos_cancelamento_nao_reativa_assinatura(self):
        self.assertEqual(self.evento('invoice.paid', {'customer': 'cus_p38_ficticio', 'id': 'in_p38'}).status_code, 200)
        self.assertEqual(self.evento('customer.subscription.deleted', {'customer': 'cus_p38_ficticio'}).status_code, 200)
        self.assertEqual(self.evento('invoice.paid', {'customer': 'cus_p38_ficticio', 'id': 'in_p38'}).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'cancelada')

    def test_falha_no_recibo_reverte_efeito_e_retry_processa_uma_vez(self):
        from configuracao.models import EventoStripeProcessado
        with patch.object(EventoStripeProcessado.objects, 'create', side_effect=RuntimeError('falha no recibo')):
            resposta = self.evento('invoice.payment_failed', {'customer': 'cus_p38_ficticio'})
        self.assertEqual(resposta.status_code, 500)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.tentativas_falha_pagamento, 0)
        self.assertFalse(EventoStripeProcessado.objects.exists())
        self.assertEqual(self.evento('invoice.payment_failed', {'customer': 'cus_p38_ficticio'}).status_code, 200)
        self.assertEqual(EventoStripeProcessado.objects.count(), 1)

    def test_checkout_repetido_nao_estende_periodo_nem_duplica_funil(self):
        from configuracao.models import EventoFunil
        objeto = {'id': 'cs_p38', 'mode': 'subscription', 'status': 'complete', 'payment_status': 'paid',
            'metadata': {'ministerio_id': self.ministerio.pk, 'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'},
            'customer': 'cus_p38_ficticio', 'subscription': 'sub_p38'}
        self.assertEqual(self.evento('checkout.session.completed', objeto).status_code, 200)
        self.assinatura.refresh_from_db()
        periodo = self.assinatura.data_inicio, self.assinatura.data_fim
        self.assertEqual(self.evento('checkout.session.completed', objeto).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.data_inicio, self.assinatura.data_fim), periodo)
        self.assertEqual(EventoFunil.objects.filter(tipo='checkout_completo').count(), 1)

    def test_trial_ativo_e_cortesia_preservam_prazos_e_regularizacao(self):
        self.assinatura.trial_ativo = True
        self.assinatura.data_inicio_trial = timezone.now()
        self.assinatura.save(update_fields=['trial_ativo', 'data_inicio_trial'])
        self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.trial_ativo = False
        self.assinatura.status = 'vencida'
        self.assinatura.periodo_cortesia_ativo = True
        self.assinatura.data_inicio_cortesia = timezone.now()
        self.assinatura.save(update_fields=['trial_ativo', 'status', 'periodo_cortesia_ativo', 'data_inicio_cortesia'])
        self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assinatura.data_inicio_cortesia -= timedelta(days=4)
        self.assinatura.save(update_fields=['data_inicio_cortesia'])
        self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assertEqual(self.client.get(self.billing).status_code, 200)

    def test_trial_expirado_converte_pioneiro_sem_data_de_expiracao(self):
        pioneiro = self.pioneiro(limite_membros=0, limite_igrejas=0)
        self.assinatura.trial_ativo = True
        self.assinatura.data_inicio_trial = timezone.now() - timedelta(days=20)
        self.assinatura.data_fim = timezone.now() - timedelta(days=2)
        self.assinatura.save(update_fields=['trial_ativo', 'data_inicio_trial', 'data_fim'])
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.plano_id, self.assinatura.status), (pioneiro.pk, 'gratuita'))
        self.assertIsNone(self.assinatura.data_fim)

    def test_botao_cancelar_encaminha_para_portal_sem_cancelar_localmente(self):
        resposta = self.client.post(self.billing, {'action': 'cancelar_assinatura'})
        self.assertRedirects(resposta, reverse('configuracao:billing_portal'), fetch_redirect_response=False)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'ativa')

    @patch('configuracao.views.stripe.checkout.Session.retrieve')
    def test_checkout_de_outro_ministerio_nao_altera_assinatura(self, retrieve):
        retrieve.return_value = {'mode': 'subscription', 'status': 'complete', 'payment_status': 'paid',
            'metadata': {'ministerio_id': self.ministerio.pk + 999, 'plano_id': self.plano.pk,
                'ciclo_pagamento': 'mensal'}, 'subscription': {'id': 'sub_outro', 'status': 'active'}}
        self.assertEqual(self.client.get(self.billing, {'status': 'success', 'session_id': 'cs_outro'}).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertIsNone(self.assinatura.id_transacao_gateway)

    @patch('configuracao.views.stripe.checkout.Session.retrieve')
    def test_checkout_antigo_cancelado_nao_reativa_por_url(self, retrieve):
        self.assinatura.status = 'cancelada'
        self.assinatura.save(update_fields=['status'])
        retrieve.return_value = {'id': 'cs_cancelado', 'mode': 'subscription', 'status': 'complete',
            'payment_status': 'paid', 'metadata': {'ministerio_id': self.ministerio.pk,
                'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'},
            'subscription': {'id': 'sub_cancelada', 'status': 'canceled'}}
        self.assertEqual(self.client.get(self.billing, {'status': 'success', 'session_id': 'cs_cancelado'}).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'cancelada')

    @patch('configuracao.views.stripe.checkout.Session.retrieve')
    def test_confirmacao_com_capacidade_alterada_aguarda_regra_de_recuperacao(self, retrieve):
        """Regressão P3.8: pagamento incompatível não substitui direitos vigentes."""
        destino = Plano.objects.create(codigo_plano='comprado-p38', nome='essencial', preco_mensal=20,
            limite_membros=1, limite_igrejas=1)
        self.pessoa()
        self.pessoa()
        retrieve.return_value = {'id': 'cs_pago_sem_capacidade', 'mode': 'subscription',
            'status': 'complete', 'payment_status': 'paid',
            'metadata': {'ministerio_id': self.ministerio.pk, 'plano_id': destino.pk, 'ciclo_pagamento': 'mensal'},
            'subscription': {'id': 'sub_comprada', 'status': 'active', 'latest_invoice': {'id': 'in_comprada'}},
            'customer': 'cus_p38_ficticio', 'amount_total': 2000}
        self.client.get(self.billing, {'status': 'success', 'session_id': 'cs_pago_sem_capacidade'})
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
        from configuracao.models import AlteracaoAssinaturaPaga
        alteracao = AlteracaoAssinaturaPaga.objects.get(stripe_checkout_id='cs_pago_sem_capacidade')
        self.assertEqual(alteracao.estado_pagamento, 'confirmado')
        self.assertTrue(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga', valor=20).exists())

    @patch('configuracao.views.stripe.checkout.Session.retrieve')
    def test_upgrade_confirmado_valido_preserva_pagamento_no_historico(self, retrieve):
        self.assinatura.id_transacao_gateway = 'sub_upgrade'
        self.assinatura.save(update_fields=['id_transacao_gateway'])
        superior = Plano.objects.create(codigo_plano='upgrade-p38', nome='rede', preco_mensal=200,
            limite_membros=10, limite_igrejas=10)
        retrieve.return_value = {'id': 'cs_upgrade', 'mode': 'subscription', 'status': 'complete',
            'payment_status': 'paid', 'metadata': {'ministerio_id': self.ministerio.pk,
                'plano_id': superior.pk, 'ciclo_pagamento': 'mensal'},
            'subscription': {'id': 'sub_upgrade', 'status': 'active', 'latest_invoice': {'id': 'in_upgrade'},
                'current_period_start': int((timezone.now() - timedelta(minutes=1)).timestamp()),
                'current_period_end': int((timezone.now() + timedelta(days=30)).timestamp())},
            'customer': 'cus_p38_ficticio', 'amount_total': 20000}
        self.assertEqual(self.client.get(self.billing, {'status': 'success', 'session_id': 'cs_upgrade'}).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, superior.pk)
        self.assertTrue(HistoricoAssinatura.objects.filter(ministerio=self.ministerio, plano=superior, status='paga', valor=200).exists())

    def test_recibo_de_evento_nao_pode_ser_reutilizado_por_outro_tenant(self):
        from django.contrib.auth.models import User
        from configuracao.models import AssinaturaMinisterio, EventoStripeProcessado, Ministerio
        self.assertEqual(self.evento('invoice.paid', {'id': 'in_original', 'customer': 'cus_p38_ficticio'}).status_code, 200)
        outro = Ministerio.objects.create(nome_fantasia='Outro P38', ativo=True,
            administrador_principal=User.objects.create_user(username='outro-p38'), stripe_customer_id='cus_outro_p38')
        resposta = self.evento('invoice.paid', {'id': 'in_alterada', 'customer': 'cus_outro_p38'})
        self.assertEqual(resposta.status_code, 400)
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=outro).exists())
        self.assertEqual(EventoStripeProcessado.objects.get().ministerio_id, self.ministerio.pk)
