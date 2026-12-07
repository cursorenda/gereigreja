"""P3.15D.8C: apresentação e barreiras HTTP, somente SQLite em memória e mocks."""
from datetime import timedelta
from decimal import Decimal
import html
import re
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.utils import timezone

from configuracao.models import (
    AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura,
    Ministerio, PerfilUsuario, Plano,
)
from tests import test_limites_comerciais as capacidade


class AssinaturaApresentacaoTests(TestCase):
    pessoa = capacidade.LimitesComerciaisTests.pessoa

    def setUp(self):
        network = self.enterContext(patch('requests.sessions.Session.request',
            side_effect=AssertionError('HTTP externo proibido')))
        self.addCleanup(network.assert_not_called)
        self.customer = self.enterContext(patch('stripe.Customer.create'))
        self.checkout = self.enterContext(patch('stripe.checkout.Session.create'))
        self.modify = self.enterContext(patch('stripe.Subscription.modify'))
        self.enterContext(patch('configuracao.views.consultar_dados_stripe_assinatura',
            return_value={'customer_id': None, 'invoices': [], 'checkout': None}))
        capacidade.LimitesComerciaisTests.setUp(self)
        self.plano.descricao = None
        self.plano.stripe_price_id_mensal = 'price_sintetico'
        self.plano.stripe_price_id_anual = 'price_sintetico_anual'
        self.plano.preco_anual = 900
        self.plano.save()
        self.assinatura.data_fim = timezone.now() + timedelta(days=20)
        self.assinatura.id_transacao_gateway = 'sub_sintetica'
        self.assinatura.save()

    def get(self):
        response = self.client.get(self.billing)
        self.assertEqual(response.status_code, 200)
        return response

    def pendente(self, **kwargs):
        return AlteracaoAssinaturaPaga.objects.create(ministerio=self.ministerio,
            plano_solicitado=self.plano, estado_pagamento='confirmado',
            periodo_inicio=timezone.now() - timedelta(days=1),
            periodo_fim=timezone.now() + timedelta(days=20), **kwargs)

    def test_descricao_nula_nao_exibe_none(self):
        self.assertNotRegex(self.get().content.decode(), r'>\s*None\s*<')

    def preco_atual(self, response):
        match = re.search(r'<p[^>]*id="preco-plano-atual"[^>]*>(.*?)</p>',
                          response.content.decode(), re.S)
        self.assertIsNotNone(match, 'Preço do plano atual ausente, independentemente da compra.')
        return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', match[1])).split())

    def test_mensalidade_atual_visivel_sem_recompra_e_sem_constante(self):
        self.assinatura.ciclo_pagamento = 'mensal'
        self.assinatura.save()
        for price, text in ((Decimal('10.00'), '10,00'), (Decimal('37.50'), '37,50')):
            with self.subTest(preco=price):
                self.plano.preco_mensal = price
                self.plano.save()
                response = self.get()
                value = self.preco_atual(response)
                self.assertIn('R$ ' + text, value)
                self.assertIn('/mês', value)
                self.assertNotContains(response, 'name="plano_id"')

    def test_preco_anual_nao_presume_mensalidade(self):
        self.plano.preco_mensal = 10
        self.plano.preco_anual = 100
        self.plano.save()
        self.assinatura.ciclo_pagamento = 'anual'
        self.assinatura.save()
        response = self.get()
        value = self.preco_atual(response)
        self.assertIn('R$ 100,00', value)
        self.assertIn('/ano', value)
        self.assertNotIn('/mês', value)
        self.assertNotContains(response, 'name="plano_id"')

    def test_plano_gratuito_nao_presume_ciclo_mensal(self):
        self.plano.codigo_plano = self.plano.nome = 'pioneiro'
        self.plano.preco_mensal = self.plano.preco_anual = 0
        self.plano.save()
        self.assinatura.status = 'gratuita'
        self.assinatura.ciclo_pagamento = None
        self.assinatura.id_transacao_gateway = ''
        self.assinatura.save()
        value = self.preco_atual(self.get())
        self.assertIn('Gratuito', value)
        self.assertNotIn('/mês', value)
        self.assertNotIn('/ano', value)

    def test_ciclo_desconhecido_nao_inventa_valor(self):
        self.assinatura.ciclo_pagamento = None
        self.assinatura.save()
        value = self.preco_atual(self.get())
        self.assertIn('Preço não informado', value)
        self.assertNotIn('R$', value)
        self.assertNotIn('None', value)

    def test_capacidade_regular_nao_oferece_inativacao(self):
        self.pessoa()
        self.assertNotContains(self.get(), 'Regularizar pessoas ativas')

    def test_alteracao_ativada_nao_recomenda_reducao(self):
        self.pessoa()
        self.pendente(estado_ativacao='ativada')
        self.assertNotContains(self.get(), 'Regularizar pessoas ativas')

    def test_pagamento_pendente_compativel_nao_recomenda_reducao(self):
        self.pessoa()
        self.pendente()
        response = self.get()
        self.assertNotContains(response, 'Regularizar pessoas ativas')
        self.assertNotContains(response, 'Regularize o consumo nos cadastros')

    def test_excesso_real_preserva_reducao_autorizada(self):
        for _ in range(3):
            self.pessoa()
        self.assertContains(self.get(), 'Regularizar pessoas ativas')

    def test_pagamento_pendente_com_teto_menor_oferece_reducao(self):
        self.pessoa()
        self.pessoa()
        target = Plano.objects.create(codigo_plano='menor', nome='pioneiro', limite_membros=1)
        pending = self.pendente()
        pending.plano_solicitado = target
        pending.save()
        self.assertContains(self.get(), 'Regularizar pessoas ativas')

    def test_plano_pago_atual_nao_oferece_recompra_ciclo_ou_cupom(self):
        response = self.get()
        self.assertContains(response, 'Plano atual')
        self.assertNotContains(response, 'name="plano_id"')
        self.assertNotContains(response, 'name="stripe_coupon"')
        self.assertContains(response, 'Faturas')
        self.assertContains(response, 'Histórico')

    def test_sem_assinatura_primeira_contratacao_configurada_visivel(self):
        self.assinatura.delete()
        response = self.get()
        self.assertContains(response, 'name="plano_id"')
        self.assertContains(response, 'Mensal — R$')
        self.assertNotContains(response, 'name="stripe_coupon"')
        self.assertEqual(response.context['planos_com_tipo'][0]['tipo'], 'disponivel')

    def test_pagamento_a_regularizar_nao_oferece_nova_compra(self):
        self.assinatura.delete()
        self.pendente()
        self.assertNotContains(self.get(), 'name="plano_id"')

    def test_assinatura_irregular_preserva_gestao_sem_recompra(self):
        self.assinatura.status = 'pendente_pagamento'
        self.assinatura.save()
        self.assertNotContains(self.get(), 'name="plano_id"')

    def test_pioneiro_regular_identificado_sem_recontratacao(self):
        self.plano.codigo_plano = 'pioneiro'
        self.plano.nome = 'pioneiro'
        self.plano.preco_mensal = self.plano.preco_anual = 0
        self.plano.save()
        self.assinatura.status = 'gratuita'
        self.assinatura.id_transacao_gateway = ''
        self.assinatura.data_fim = None
        self.assinatura.save()
        response = self.get()
        self.assertContains(response, 'Pioneiro')
        self.assertNotContains(response, 'name="plano_id"')

    def test_pioneiro_elegivel_sem_assinatura_oferece_ativacao_permitida(self):
        self.assinatura.delete()
        self.plano.codigo_plano = self.plano.nome = 'pioneiro'
        self.plano.preco_mensal = self.plano.preco_anual = 0
        self.plano.save()
        response = self.get()
        self.assertEqual(self.client.post(self.billing,
            {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'}).status_code, 302)
        self.assertTrue(AssinaturaMinisterio.objects.filter(
            ministerio=self.ministerio, plano=self.plano, status='gratuita').exists())
        self.checkout.assert_not_called()
        self.assertTrue('Assinar Gratuito' in response.content.decode(),
                        'O backend permite ativação gratuita, mas a interface não a oferece.')
        self.assertEqual(response.context['planos_com_tipo'][0]['tipo'], 'disponivel')

    def test_pioneiro_invalido_nao_oferece_anual_rejeitado_pela_view(self):
        self.assinatura.delete()
        self.plano.codigo_plano = self.plano.nome = 'pioneiro'
        self.plano.preco_mensal = 0
        self.plano.preco_anual = 100
        self.plano.save()
        response = self.get()
        self.assertEqual(self.client.post(self.billing,
            {'plano_id': self.plano.pk, 'ciclo_pagamento': 'anual'}).status_code, 302)
        self.assertFalse(AssinaturaMinisterio.objects.filter(ministerio=self.ministerio).exists())
        self.assertFalse(AlteracaoAssinaturaPaga.objects.exists())
        self.checkout.assert_not_called()
        self.assertFalse('name="plano_id"' in response.content.decode(),
                         'A interface oferece contratação que a view rejeita.')

    def test_regularizacao_gratuita_irregular_preserva_fallback_existente(self):
        self.plano.codigo_plano = self.plano.nome = 'pioneiro'
        self.plano.preco_mensal = self.plano.preco_anual = 0
        self.plano.liberado_publicamente = False
        self.plano.contratacao_publica_liberada = False
        self.plano.save()
        self.assinatura.status = 'vencida'
        self.assinatura.id_transacao_gateway = ''
        self.assinatura.save()
        response = self.get()
        self.assertEqual(self.client.post(self.billing,
            {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'}).status_code, 302)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'gratuita')
        self.checkout.assert_not_called()
        self.assertTrue('Assinar Gratuito' in response.content.decode(),
                        'A apresentação deve preservar o fallback de regularização já permitido no POST.')

    def test_post_forjado_nao_cria_segundo_checkout_ou_alteracao(self):
        for cycle in ('mensal', 'anual'):
            with self.subTest(ciclo=cycle):
                response = self.client.post(self.billing,
                    {'plano_id': self.plano.pk, 'ciclo_pagamento': cycle})
                self.assertEqual(response.status_code, 302)
        self.customer.assert_not_called()
        self.checkout.assert_not_called()
        self.modify.assert_not_called()
        self.assertEqual(AssinaturaMinisterio.objects.count(), 1)
        self.assertFalse(AlteracaoAssinaturaPaga.objects.exists())
        self.assertFalse(HistoricoAssinatura.objects.exists())

    def test_post_upgrade_downgrade_e_cupom_bloqueados(self):
        for order in (0, 5):
            target = Plano.objects.create(codigo_plano=f'outro-{order}', nome=f'outro-{order}',
                preco_mensal=100, ordem_liberacao=order, liberado_publicamente=True,
                contratacao_publica_liberada=True, stripe_price_id_mensal='price_outro')
            self.assertEqual(self.client.post(self.billing,
                {'plano_id': target.pk, 'ciclo_pagamento': 'mensal'}).status_code, 302)
        self.assertEqual(self.client.post(self.billing, {'plano_id': self.plano.pk,
            'ciclo_pagamento': 'mensal', 'stripe_coupon': 'FICTICIO'}).status_code, 302)
        self.checkout.assert_not_called()
        self.modify.assert_not_called()
        self.assertFalse(AlteracaoAssinaturaPaga.objects.exists())

    def test_usuario_sem_papel_administrativo_recusado(self):
        user = User.objects.create_user(username='sem-papel')
        from contas.constants import MEMBRO_COMUM
        user.groups.add(Group.objects.get_or_create(name=MEMBRO_COMUM)[0])
        PerfilUsuario.objects.create(user=user, ministerio=self.ministerio)
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.billing).status_code, 403)
        self.assertEqual(self.client.post(self.billing, {'plano_id': self.plano.pk}).status_code, 403)
        self.checkout.assert_not_called()

    def test_outro_ministerio_nao_recebe_historico_ou_pagamento_alheio(self):
        pending = self.pendente(stripe_invoice_id='in_exclusiva_sintetica')
        user = User.objects.create_user(username='outro-admin')
        user.groups.add(Group.objects.get(name='Admin Ministerio'))
        other = Ministerio.objects.create(nome_fantasia='Outro tenant', ativo=True, administrador_principal=user)
        PerfilUsuario.objects.create(user=user, ministerio=other)
        self.client.force_login(user)
        response = self.get()
        self.assertEqual(response.context['ministerio'].pk, other.pk)
        self.assertNotIn(pending, response.context['alteracoes_pagas'])
        self.assertEqual(self.client.post(self.billing, {'revalidar_alteracao': pending.pk}).status_code, 404)

    def test_admin_sem_assinatura_consulta_sem_ganhar_contexto(self):
        from contas.contexto_atuacao import resolver_contextos_atuacao
        from configuracao.services_assinatura import usuario_pode_usar_modulo
        self.assinatura.delete()
        self.get()
        self.assertEqual(resolver_contextos_atuacao(self.user), ())
        self.assertFalse(usuario_pode_usar_modulo(self.user, 'secretaria'))

    def test_fatura_basil_paga_e_campos_nulos_apresentados_sem_valores_crus(self):
        self.ministerio.stripe_customer_id = 'cus_sintetico'
        self.ministerio.save()
        with patch('configuracao.views.consultar_dados_stripe_assinatura', return_value={
            'customer_id': 'cus_sintetico', 'checkout': None, 'invoices': [
                {'id': 'in_sintetica', 'status': 'paid', 'amount_paid': 1000},
                {'id': 'in_sem_status', 'status': None, 'amount_paid': 0},
            ],
        }):
            response = self.get()
        self.assertContains(response, 'Paga')
        self.assertNotRegex(response.content.decode(), r'>\s*(None|paid)\s*<')

    def test_contratacao_com_capacidade_excedida_nao_exibida_nem_criada(self):
        self.assinatura.delete()
        for _ in range(3):
            self.pessoa()
        self.assertNotContains(self.get(), 'name="plano_id"')
        self.client.post(self.billing, {'plano_id': self.plano.pk, 'ciclo_pagamento': 'mensal'})
        self.checkout.assert_not_called()
        self.assertFalse(AlteracaoAssinaturaPaga.objects.exists())

    def test_price_nao_configurado_nao_oferece_compra(self):
        self.assinatura.delete()
        self.plano.stripe_price_id_mensal = self.plano.stripe_price_id_anual = ''
        self.plano.save()
        self.assertNotContains(self.get(), 'name="plano_id"')

    def test_portal_somente_com_customer_historico_preservado(self):
        self.assertNotContains(self.get(), 'Portal de Cobrança')
        self.ministerio.stripe_customer_id = 'cus_sintetico'
        self.ministerio.save()
        history = HistoricoAssinatura.objects.create(ministerio=self.ministerio, plano=self.plano,
            tipo='mensalidade', valor=90, status='paga', data_inicio=timezone.now())
        self.assertContains(self.get(), 'Portal de Cobrança')
        self.assertEqual(HistoricoAssinatura.objects.get(pk=history.pk).valor, 90)

    def test_excesso_apenas_de_igrejas_nao_recomenda_inativar_pessoas(self):
        from configuracao.models import Igreja
        self.pessoa()
        Igreja.objects.create(ministerio=self.ministerio, nome_igreja='Outra', tipo_igreja='sede')
        self.plano.limite_igrejas = 1
        self.plano.save()
        self.assertEqual(self.ministerio.igrejas.count(), 2)
        self.assertNotContains(self.get(), 'Regularizar pessoas ativas')

    def test_limite_zero_nao_recomenda_reducao(self):
        self.plano.limite_membros = 0
        self.plano.save()
        for _ in range(3):
            self.pessoa()
        self.assertNotContains(self.get(), 'Regularizar pessoas ativas')

    def test_nao_autenticado_encaminhado_ao_login_sem_informacao_comercial(self):
        self.client.logout()
        response = self.client.get(self.billing)
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)
        self.checkout.assert_not_called()
