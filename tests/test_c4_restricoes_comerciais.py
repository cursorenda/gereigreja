"""C4: somente SQLite em memoria e Stripe mockado; nenhum recurso externo."""
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse

from configuracao.models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura
from configuracao.services_contratacao_stripe import iniciar_contratacao_paga, ContratacaoBloqueada
from tests import test_contratacao_stripe as contratos
from tests import test_assinatura_apresentacao as apresentacao
from tests import test_alteracoes_pagas as pagamentos


class CicloC4Tests(TestCase):
    setUp = contratos.ContratacaoStripeTests.setUp
    pessoa = contratos.ContratacaoStripeTests.pessoa
    contratar = contratos.ContratacaoStripeTests.contratar

    def sem_stripe(self):
        for mock in (self.customer, self.customer_get, self.subs, self.sub_get,
                     self.sessoes, self.faturas, self.create, self.retrieve, self.modify, self.nova_sub):
            mock.assert_not_called()
        self.assertFalse(AlteracaoAssinaturaPaga.objects.exists())

    def test_servico_recusa_anual_antes_de_intencao_e_http(self):
        self.plano.preco_anual = 100
        self.plano.stripe_price_id_anual = 'price_anual_ficticio'
        self.plano.save()
        with self.assertRaises(ContratacaoBloqueada):
            iniciar_contratacao_paga(ministerio_id=self.ministerio.pk, plano_id=self.plano.pk,
                ciclo='anual', success_url='http://testserver/ok', cancel_url='http://testserver/cancel')
        self.sem_stripe()

    def test_post_anual_recusado(self):
        self.plano.preco_anual = 100
        self.plano.stripe_price_id_anual = 'price_anual_ficticio'
        self.plano.save()
        self.assertEqual(self.contratar(ciclo_pagamento='anual').status_code, 302)
        self.sem_stripe()
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())

    def test_post_gratuito_anual_nao_persiste_ciclo(self):
        self.plano.preco_mensal = self.plano.preco_anual = 0
        self.plano.save()
        self.assertEqual(self.contratar(ciclo_pagamento='anual').status_code, 302)
        self.sem_stripe()
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())

    def test_mensal_continua_disponivel(self):
        response = self.contratar()
        self.assertEqual(response.status_code, 302)
        self.create.assert_called_once()
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().ciclo_pagamento, 'mensal')

    def test_interface_nao_oferece_nova_contratacao_anual(self):
        self.plano.preco_anual = 100
        self.plano.stripe_price_id_anual = 'price_anual_ficticio'
        self.plano.save()
        response = self.client.get(self.billing)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'value="anual"')
        self.assertContains(response, 'value="mensal"')


class PortalC4Tests(TestCase):
    pessoa = apresentacao.AssinaturaApresentacaoTests.pessoa

    def setUp(self):
        apresentacao.AssinaturaApresentacaoTests.setUp(self)
        self.ministerio.stripe_customer_id = 'cus_c4_sintetico'
        self.ministerio.save(update_fields=['stripe_customer_id'])

    def portal(self, **query):
        return self.client.get(reverse('configuracao:billing_portal'), query)

    def test_ausente_ou_invalido_recusa_sem_fallback(self):
        with patch('stripe.billing_portal.Session.create') as create:
            for value in ('', None, 'padrao', 'bpc_', 'bpc_ficticio\n'):
                with self.subTest(tipo=repr(value)), override_settings(STRIPE_BILLING_PORTAL_CONFIGURATION_ID=value):
                    self.assertEqual(self.portal().status_code, 302)
            create.assert_not_called()

    @override_settings(STRIPE_BILLING_PORTAL_CONFIGURATION_ID='bpc_sinteticoC4')
    def test_configuracao_explicita_e_customer_do_tenant(self):
        with patch('stripe.billing_portal.Session.create') as create:
            create.return_value.url = 'https://billing.stripe.com/p/session/ficticia'
            self.portal(customer='cus_outro', ministerio_id=999)
        self.assertEqual(create.call_args.kwargs, {
            'customer': self.ministerio.stripe_customer_id,
            'configuration': 'bpc_sinteticoC4',
            'return_url': 'http://testserver' + self.billing})

    @override_settings(STRIPE_BILLING_PORTAL_CONFIGURATION_ID='bpc_sinteticoC4')
    def test_nao_admin_nao_cria_portal(self):
        from django.contrib.auth.models import User
        from configuracao.models import PerfilUsuario
        usuario = User.objects.create_user(username='sem_admin_c4', password='Descartavel!83')
        PerfilUsuario.objects.create(user=usuario, ministerio=self.ministerio)
        self.client.force_login(usuario)
        with patch('stripe.billing_portal.Session.create') as create:
            self.assertIn(self.portal().status_code, (302, 403))
        create.assert_not_called()

    @override_settings(STRIPE_BILLING_PORTAL_CONFIGURATION_ID='bpc_sinteticoC4')
    def test_nao_autenticado_nao_cria_portal(self):
        from django.test import Client
        with patch('stripe.billing_portal.Session.create') as create:
            response = Client().get(reverse('configuracao:billing_portal'))
        self.assertEqual(response.status_code, 302)
        create.assert_not_called()

    @override_settings(STRIPE_BILLING_PORTAL_CONFIGURATION_ID='bpc_sinteticoC4')
    def test_configuracao_recusada_pelo_provedor_nao_usa_padrao(self):
        import stripe
        with patch('stripe.billing_portal.Session.create',
                side_effect=stripe.error.InvalidRequestError('Configuracao ficticia invalida', 'configuration')) as create:
            self.assertEqual(self.portal().status_code, 302)
        create.assert_called_once()
        self.assertEqual(create.call_args.kwargs['configuration'], 'bpc_sinteticoC4')

    @override_settings(STRIPE_BILLING_PORTAL_CONFIGURATION_ID='')
    def test_gestao_interna_independe_do_portal(self):
        with patch('stripe.billing_portal.Session.create') as create:
            response = self.client.get(self.billing)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Crescimento')
        create.assert_not_called()

    def test_apresentacao_anual_historica_preservada(self):
        self.assinatura.ciclo_pagamento = 'anual'
        self.assinatura.save(update_fields=['ciclo_pagamento'])
        response = self.client.get(self.billing)
        self.assertContains(response, '/ano')
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.ciclo_pagamento, 'anual')


class PagamentoAnualHistoricoC4Tests(TestCase):
    setUp = pagamentos.AlteracoesPagasTests.setUp
    pessoa = pagamentos.AlteracoesPagasTests.pessoa
    confirmar = pagamentos.AlteracoesPagasTests.confirmar

    def test_pagamento_historico_anual_nao_e_descartado(self):
        result = self.confirmar(ciclo='anual')
        self.assertEqual(result.estado_pagamento, 'confirmado')
        self.assertEqual(result.estado_ativacao, 'ativada')
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.ciclo_pagamento, 'anual')
        before = list(HistoricoAssinatura.objects.values())
        self.confirmar(ciclo='anual')
        self.assertEqual(before, list(HistoricoAssinatura.objects.values()))


class DiagnosticoInadimplenciaC4Tests(TestCase):
    setUp = PortalC4Tests.setUp
    pessoa = PortalC4Tests.pessoa

    def test_terceira_falha_e_recuperacao_sem_cancelamento_remoto(self):
        from django.utils import timezone
        from configuracao.services_assinatura import assinatura_esta_regular
        now = int(timezone.now().timestamp())
        invoice = {'id': 'in_recuperacao_c4', 'customer': self.ministerio.stripe_customer_id,
            'subscription': self.assinatura.id_transacao_gateway}
        webhook = reverse('configuracao:stripe_webhook')
        with patch('stripe.Subscription.delete') as delete, patch('stripe.Subscription.modify') as modify:
            for number in range(1, 4):
                event = {'id': f'evt_falha_c4_{number}', 'type': 'invoice.payment_failed',
                    'created': now + number, 'data': {'object': invoice}}
                with patch('stripe.Webhook.construct_event', return_value=event):
                    self.assertEqual(self.client.post(webhook, '{}', content_type='application/json',
                        HTTP_STRIPE_SIGNATURE='assinatura_ficticia').status_code, 200)
            self.assinatura.refresh_from_db()
            self.assertEqual(self.assinatura.status, 'pendente_pagamento')
            self.assertEqual(self.assinatura.tentativas_falha_pagamento, 3)
            self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
            invoice.update(amount_paid=1000, currency='brl', lines={'data': [{
                'price': {'id': self.plano.stripe_price_id_mensal, 'recurring': {'interval': 'month'}},
                'period': {'start': int(self.assinatura.data_inicio.timestamp()),
                           'end': int(self.assinatura.data_fim.timestamp())}}]})
            event = {'id': 'evt_pago_c4', 'type': 'invoice.paid',
                'created': now + 4, 'data': {'object': invoice}}
            with patch('stripe.Webhook.construct_event', return_value=event):
                self.assertEqual(self.client.post(webhook, '{}', content_type='application/json',
                    HTTP_STRIPE_SIGNATURE='assinatura_ficticia').status_code, 200)
            self.assinatura.refresh_from_db()
            self.assertEqual(self.assinatura.status, 'ativa')
            self.assertEqual(self.assinatura.tentativas_falha_pagamento, 0)
            self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id=invoice['id'], status='paga').count(), 1)
        delete.assert_not_called()
        modify.assert_not_called()

    def evento(self, tipo, objeto, event_id):
        event = {'id': event_id, 'type': tipo, 'data': {'object': objeto}}
        with patch('stripe.Webhook.construct_event', return_value=event):
            response = self.client.post(reverse('configuracao:stripe_webhook'), '{}',
                content_type='application/json', HTTP_STRIPE_SIGNATURE='ficticia')
        self.assertEqual(response.status_code, 200)
        self.assinatura.refresh_from_db()

    def falha(self, number):
        self.evento('invoice.payment_failed', {'id': 'in_pendente_c4',
            'customer': self.ministerio.stripe_customer_id,
            'subscription': self.assinatura.id_transacao_gateway}, f'evt_pendente_c4_{number}')

    def test_quatro_falhas_e_duplicacao_preservam_prazo(self):
        self.falha(1)
        deadline = self.assinatura.data_fim_graca_inadimplencia
        for number in (2, 3, 4, 4):
            self.falha(number)
            self.assertEqual(self.assinatura.data_fim_graca_inadimplencia, deadline)
            self.assertEqual(self.assinatura.status, 'pendente_pagamento')
        self.assertEqual(self.assinatura.tentativas_falha_pagamento, 4)

    def test_carencia_expirada_bloqueia_antes_do_get_e_nao_converte_pioneiro(self):
        from datetime import timedelta
        from django.utils import timezone
        from configuracao.models import Plano
        from configuracao.services_assinatura import assinatura_esta_regular, usuario_pode_usar_modulo
        self.falha(1)
        self.assinatura.data_fim_graca_inadimplencia = timezone.now() - timedelta(seconds=1)
        self.assinatura.save(update_fields=['data_fim_graca_inadimplencia'])
        Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro', preco_mensal=0,
            preco_anual=0, limite_membros=100, limite_igrejas=1)
        before = list(HistoricoAssinatura.objects.values())
        self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'secretaria'))
        self.assertEqual(self.client.get(self.billing).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'pendente_pagamento')
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)
        self.assertEqual(before, list(HistoricoAssinatura.objects.values()))

    def test_reducao_autorizada_continua_disponivel_com_operacao_suspensa(self):
        from datetime import timedelta
        from django.utils import timezone
        self.falha(1)
        self.assinatura.data_fim_graca_inadimplencia = timezone.now() - timedelta(days=1)
        self.assinatura.save(update_fields=['data_fim_graca_inadimplencia'])
        pessoas = [self.pessoa() for _ in range(self.plano.limite_membros + 1)]
        self.assertContains(self.client.get(self.billing), 'Regularizar pessoas ativas')
        response = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': pessoas[0].pk})
        self.assertEqual(response.status_code, 302)
        pessoas[0].refresh_from_db()
        self.assertEqual(pessoas[0].status_pessoa.nome, 'Inativo')

    def test_subscription_updated_nao_reabre_carencia_nem_concede_gratuidade(self):
        from datetime import timedelta
        from django.utils import timezone
        self.falha(1)
        deadline = timezone.now() - timedelta(days=1)
        self.assinatura.data_fim_graca_inadimplencia = deadline
        self.assinatura.save(update_fields=['data_fim_graca_inadimplencia'])
        for status in ('past_due', 'unpaid', 'active'):
            self.evento('customer.subscription.updated', {
                'id': self.assinatura.id_transacao_gateway, 'customer': self.ministerio.stripe_customer_id,
                'status': status}, 'evt_status_c4_' + status)
            self.assertEqual(self.assinatura.status, 'pendente_pagamento')
            self.assertEqual(self.assinatura.data_fim_graca_inadimplencia, deadline)

    def test_cancelamento_agendado_preserva_direitos_e_efetivo_bloqueia(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        sub = {'id': self.assinatura.id_transacao_gateway,
               'customer': self.ministerio.stripe_customer_id, 'status': 'active',
               'cancel_at_period_end': True}
        self.evento('customer.subscription.updated', sub, 'evt_agendado_c4')
        self.assertEqual(self.assinatura.status, 'ativa')
        self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.evento('customer.subscription.deleted', dict(sub, status='canceled'), 'evt_encerrado_c4')
        self.assertEqual(self.assinatura.status, 'cancelada')
        self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        self.evento('customer.subscription.updated', sub, 'evt_antigo_ativo_c4')
        self.assertEqual(self.assinatura.status, 'cancelada')

    def test_erro_de_outro_customer_nao_altera_assinatura(self):
        before = list(AssinaturaMinisterio.objects.values())
        event = {'id': 'evt_outro_c4', 'type': 'invoice.payment_failed',
                 'data': {'object': {'id': 'in_outro', 'customer': 'cus_outro', 'subscription': 'sub_outro'}}}
        with patch('stripe.Webhook.construct_event', return_value=event):
            response = self.client.post(reverse('configuracao:stripe_webhook'), '{}',
                content_type='application/json', HTTP_STRIPE_SIGNATURE='ficticia')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(before, list(AssinaturaMinisterio.objects.values()))

    def test_updated_cancelado_e_pagamento_tardio_preservado_sem_reativacao(self):
        self.evento('customer.subscription.updated', {
            'id': self.assinatura.id_transacao_gateway, 'customer': self.ministerio.stripe_customer_id,
            'status': 'canceled'}, 'evt_canceled_updated_c4')
        self.assertEqual(self.assinatura.status, 'cancelada')
        invoice = {'id': 'in_tardia_c4', 'customer': self.ministerio.stripe_customer_id,
            'subscription': self.assinatura.id_transacao_gateway, 'currency': 'brl', 'amount_paid': 1000,
            'lines': {'data': [{'price': {'id': self.plano.stripe_price_id_mensal},
                'period': {'start': int(self.assinatura.data_inicio.timestamp()),
                           'end': int(self.assinatura.data_fim.timestamp())}}]}}
        self.evento('invoice.paid', invoice, 'evt_tardio_c4')
        self.assertEqual(self.assinatura.status, 'cancelada')
        result = AlteracaoAssinaturaPaga.objects.get(stripe_invoice_id=invoice['id'])
        self.assertEqual(result.estado_pagamento, 'confirmado')
        self.assertNotEqual(result.estado_ativacao, 'ativada')
        self.assertEqual(result.estado_sincronizacao, 'excecao')
        self.evento('customer.subscription.updated', {
            'id': self.assinatura.id_transacao_gateway, 'customer': self.ministerio.stripe_customer_id,
            'status': 'past_due'}, 'evt_past_due_antigo_c4')
        self.assertEqual(self.assinatura.status, 'cancelada')
