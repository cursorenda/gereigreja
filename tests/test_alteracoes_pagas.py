"""Contratações pagas locais: nenhuma API Stripe ou banco persistente é usado."""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.core.exceptions import PermissionDenied
from django.test import TestCase, RequestFactory
from django.urls import reverse
from django.utils import timezone

from configuracao.models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, EventoStripeProcessado, HistoricoAssinatura, Ministerio, Plano
from configuracao.services_alteracoes_pagas import registrar_confirmacao_paga, registrar_falha_sincronizacao, revalidar_alteracao_paga
from configuracao.services_assinatura import salvar_pessoa_com_capacidade
from tests import test_limites_comerciais as capacidade


class AlteracoesPagasTests(TestCase):
    pessoa = capacidade.LimitesComerciaisTests.pessoa

    def setUp(self):
        rede = self.enterContext(patch('requests.sessions.Session.request', side_effect=AssertionError('HTTP proibido')))
        self.addCleanup(rede.assert_not_called)
        capacidade.LimitesComerciaisTests.setUp(self)
        self.agora = timezone.now()
        self.assinatura.id_transacao_gateway = 'sub_atual'
        self.assinatura.data_inicio = self.agora - timedelta(days=10)
        self.assinatura.data_fim = self.agora + timedelta(days=20)
        self.assinatura.save()
        self.ministerio.stripe_customer_id = 'cus_paga'
        self.ministerio.save(update_fields=['stripe_customer_id'])
        self.destino = Plano.objects.create(codigo_plano='comprado', nome='essencial', preco_mensal=20,
            limite_membros=1, limite_igrejas=1)

    def confirmar(self, **kwargs):
        dados = dict(ministerio_id=self.ministerio.pk, plano_id=self.destino.pk,
            checkout_id='cs_paga', invoice_id='in_paga', subscription_id='sub_atual', customer_id='cus_paga',
            valor_minor=2000, moeda='brl', ciclo='mensal', periodo_inicio=self.agora - timedelta(days=1),
            periodo_fim=self.agora + timedelta(days=20), stripe_criado_em=int(self.agora.timestamp()))
        return registrar_confirmacao_paga(**(dados | kwargs))

    def test_compativel_ativa_periodo_comprovado(self):
        alteracao = self.confirmar()
        self.assinatura.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(self.assinatura.plano_id, self.destino.pk)
        self.assertEqual(self.assinatura.data_fim, alteracao.periodo_fim)
        self.assertEqual(HistoricoAssinatura.objects.get(alteracao_paga=alteracao).valor, 20)

    def test_renovacao_nao_completa_checkout_de_outro_periodo(self):
        inicial = self.confirmar(invoice_id=None)
        renovacao = self.confirmar(checkout_id=None, invoice_id='in_renovacao',
            alteracao_id=inicial.pk, periodo_inicio=self.agora + timedelta(days=20),
            periodo_fim=self.agora + timedelta(days=50))
        inicial.refresh_from_db()
        self.assertNotEqual(inicial.pk, renovacao.pk)
        self.assertIsNone(inicial.stripe_invoice_id)
        self.assertEqual(HistoricoAssinatura.objects.filter(tipo='mensalidade').count(), 2)

    def test_invoice_legada_nao_duplica_nem_reescreve_historico(self):
        legado = HistoricoAssinatura.objects.create(ministerio=self.ministerio,
            plano=self.destino, tipo='mensalidade', status='paga', valor=20,
            data_inicio=self.agora - timedelta(days=1),
            observacao='Pagamento Stripe confirmado. invoice_id=in_paga; subscription_id=sub_atual')
        antes = HistoricoAssinatura.objects.filter(pk=legado.pk).values().get()
        self.confirmar()
        self.confirmar()
        self.assertEqual(HistoricoAssinatura.objects.filter(tipo='mensalidade').count(), 1)
        self.assertEqual(HistoricoAssinatura.objects.filter(pk=legado.pk).values().get(), antes)

    def test_regularizacao_reduz_consumo_por_http_sem_cobranca(self):
        self.pessoa()
        excedente = self.pessoa()
        self.assinatura.data_fim = self.agora - timedelta(days=1)
        self.assinatura.save(update_fields=['data_fim'])
        alteracao = self.confirmar()
        with patch('configuracao.views.stripe.Invoice.list', return_value=type('Invoices', (), {'data': []})()), \
                patch('configuracao.views.stripe.checkout.Session.create') as checkout:
            pagina = self.client.get(self.billing)
            self.assertEqual(pagina.status_code, 200)
            self.assertContains(pagina, 'reduzir_consumo_pessoa')
            resposta = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': excedente.pk})
            self.assertEqual(resposta.status_code, 302)
            excedente.refresh_from_db()
            self.assertEqual(excedente.status_pessoa_id, self.inativo.pk)
            self.client.post(self.billing, {'revalidar_alteracao': alteracao.pk})
            checkout.assert_not_called()
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')

    def test_fallback_pioneiro_exige_ambos_precos_zerados(self):
        from configuracao.services_assinatura import obter_pioneiro_compativel
        for mensal, anual in ((10, 0), (0, 100)):
            with self.subTest(mensal=mensal, anual=anual):
                pioneiro, _ = Plano.objects.update_or_create(codigo_plano='pioneiro',
                    defaults={'nome': 'pioneiro', 'ativo': True, 'preco_mensal': mensal, 'preco_anual': anual})
                plano, erros = obter_pioneiro_compativel(self.ministerio)
                self.assertIsNone(plano)
                self.assertTrue(erros)

    def test_invoice_legada_distinta_nao_e_deduplicada_por_prefixo(self):
        HistoricoAssinatura.objects.create(ministerio=self.ministerio, plano=self.destino,
            tipo='mensalidade', status='paga', valor=20, data_inicio=self.agora,
            observacao='Pagamento Stripe confirmado. invoice_id=in_paga_extra; subscription_id=sub_atual')
        self.confirmar()
        self.assertEqual(HistoricoAssinatura.objects.filter(tipo='mensalidade').count(), 2)

    def test_invoice_legada_divergente_preserva_pagamento_sem_ativacao(self):
        HistoricoAssinatura.objects.create(ministerio=self.ministerio, plano=self.destino,
            tipo='mensalidade', status='paga', valor=10, data_inicio=self.agora,
            observacao='Pagamento Stripe confirmado. invoice_id=in_paga; subscription_id=sub_atual')
        alteracao = self.confirmar()
        self.assertEqual(alteracao.estado_pagamento, 'confirmado')
        self.assertEqual(alteracao.estado_sincronizacao, 'excecao')
        self.assertNotEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(HistoricoAssinatura.objects.filter(tipo='mensalidade').count(), 1)

    def test_fatura_inicial_chega_apos_renovacao_sem_mudar_periodos(self):
        inicial = self.confirmar(invoice_id=None)
        renovacao = self.confirmar(checkout_id=None, invoice_id='in_renovacao',
            periodo_inicio=self.agora + timedelta(days=20), periodo_fim=self.agora + timedelta(days=50))
        repetida = self.confirmar(checkout_id=None, alteracao_id=inicial.pk)
        self.assertEqual(repetida.pk, inicial.pk)
        renovacao.refresh_from_db()
        self.assertEqual(renovacao.periodo_inicio, self.agora + timedelta(days=20))
        self.assertEqual(HistoricoAssinatura.objects.filter(tipo='mensalidade').count(), 2)

    def test_evento_divergente_nao_sobrescreve_moeda_e_ciclo_confirmados(self):
        inicial = self.confirmar()
        self.confirmar(moeda='usd', ciclo='anual', valor_minor=3000)
        inicial.refresh_from_db()
        self.assertEqual((inicial.moeda, inicial.ciclo_pagamento, inicial.valor_minor), ('brl', 'mensal', 2000))
        self.assertEqual(inicial.estado_sincronizacao, 'excecao')
        self.assertEqual(HistoricoAssinatura.objects.get(alteracao_paga=inicial).valor, 20)

    def test_regularizacao_nao_aceita_pessoa_de_outro_ministerio(self):
        from django.contrib.auth import get_user_model
        administrador = get_user_model().objects.create_user(username='outro_admin')
        outro = Ministerio.objects.create(nome_fantasia='Outro', ativo=True, administrador_principal=administrador)
        pessoa = self.pessoa(igreja=outro.igrejas.get())
        resposta = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': pessoa.pk})
        self.assertEqual(resposta.status_code, 404)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)

    def test_regularizacao_nao_concede_acesso_sem_permissao(self):
        from django.contrib.auth import get_user_model
        pessoa = self.pessoa()
        usuario = get_user_model().objects.create_user(username='sem_regularizacao', password='Teste!973Forte')
        self.client.force_login(usuario)
        resposta = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': pessoa.pk})
        self.assertRedirects(resposta, reverse('contas:aguardando_acesso'), fetch_redirect_response=False)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)

    def test_regularizacao_ignora_tentativa_de_reativar(self):
        pessoa = self.pessoa(status=self.inativo)
        self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa',
            'pessoa_id': pessoa.pk, 'status_pessoa': self.ativo.pk})
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.inativo.pk)

    def test_regularizacao_preserva_permissao_de_modulo(self):
        pessoa = self.pessoa()
        self.plano.permite_modulo_secretaria = False
        self.plano.save(update_fields=['permite_modulo_secretaria'])
        resposta = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': pessoa.pk})
        self.assertEqual(resposta.status_code, 403)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)

    def test_regularizacao_sem_status_nao_cria_configuracao(self):
        pessoa = self.pessoa()
        self.inativo.delete()
        resposta = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': pessoa.pk})
        self.assertEqual(resposta.status_code, 302)
        pessoa.refresh_from_db()
        self.assertEqual(pessoa.status_pessoa_id, self.ativo.pk)

    def test_incompativel_preserva_pagamento_e_assinatura_anterior(self):
        self.pessoa()
        self.pessoa()
        fim = self.assinatura.data_fim
        alteracao = self.confirmar()
        self.assinatura.refresh_from_db()
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_regularizacao, alteracao.estado_ativacao), ('confirmado', 'pendente', 'pendente'))
        self.assertEqual((self.assinatura.plano_id, self.assinatura.data_fim), (self.plano.pk, fim))
        self.assertTrue(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga', valor=20).exists())

    def test_revalidacao_sem_nova_cobranca_e_idempotente(self):
        self.pessoa()
        pessoa = self.pessoa()
        alteracao = self.confirmar()
        pessoa.status_pessoa = self.inativo
        salvar_pessoa_com_capacidade(pessoa, update_fields=['status_pessoa'])
        with patch('configuracao.views.stripe.checkout.Session.create') as checkout:
            for _ in range(2):
                resposta = self.client.post(self.billing, {'revalidar_alteracao': alteracao.pk})
                self.assertEqual(resposta.status_code, 302)
            checkout.assert_not_called()
        self.assinatura.refresh_from_db()
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(self.assinatura.data_fim, alteracao.periodo_fim)
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao).count(), 1)

    def test_fatura_repetida_e_renovacao_legitima(self):
        self.confirmar()
        self.confirmar()
        self.confirmar(checkout_id=None, invoice_id='in_proximo_periodo',
            periodo_inicio=self.agora + timedelta(days=20), periodo_fim=self.agora + timedelta(days=50),
            stripe_criado_em=int(self.agora.timestamp()) + 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 2)
        self.assertEqual(HistoricoAssinatura.objects.filter(status='paga').count(), 2)

    def test_periodo_vencido_vai_para_resolucao_comercial(self):
        alteracao = self.confirmar(periodo_inicio=self.agora - timedelta(days=40), periodo_fim=self.agora - timedelta(days=10))
        self.assertEqual((alteracao.estado_regularizacao, alteracao.estado_ativacao), ('vencida', 'excecao'))
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_primeira_contratacao_sem_pioneiro(self):
        self.assinatura.delete()
        alteracao = self.confirmar()
        assinatura = AssinaturaMinisterio.objects.get(ministerio=self.ministerio)
        self.assertEqual((alteracao.estado_ativacao, assinatura.plano_id), ('ativada', self.destino.pk))
        self.assertFalse(Plano.objects.filter(codigo_plano='pioneiro').exists())

    def test_anterior_vencida_nao_recebe_prazo_extra_ao_ficar_pendente(self):
        self.assinatura.status = 'vencida'
        self.assinatura.data_fim = self.agora - timedelta(days=5)
        self.assinatura.save()
        self.pessoa()
        self.pessoa()
        self.confirmar()
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'vencida')
        self.assertEqual(self.assinatura.data_fim, self.agora - timedelta(days=5))

    def test_duas_recorrencias_exigem_conciliacao_sem_suspensao_ficticia(self):
        alteracao = self.confirmar(subscription_id='sub_nova')
        self.assertEqual(alteracao.estado_sincronizacao, 'excecao')
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.id_transacao_gateway, 'sub_atual')
        self.assertIn('nenhuma suspensão', alteracao.detalhe.lower())

    def test_recorrencia_divergente_e_identificada_mesmo_sem_capacidade(self):
        self.pessoa()
        self.pessoa()
        alteracao = self.confirmar(subscription_id='sub_conflitante')
        self.assertEqual(alteracao.estado_sincronizacao, 'excecao')
        self.assertEqual(alteracao.estado_ativacao, 'pendente')

    def test_periodo_futuro_pode_ser_revalidado_quando_iniciar(self):
        inicio = self.agora + timedelta(days=2)
        alteracao = self.confirmar(periodo_inicio=inicio)
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio + timedelta(seconds=1)):
            alteracao = revalidar_alteracao_paga(ministerio_id=self.ministerio.pk, alteracao_id=alteracao.pk)
        self.assertEqual(alteracao.estado_ativacao, 'ativada')

    def invoice_renovacao_temporal(self, identificador, inicio, fim):
        self.destino.stripe_price_id_mensal = 'price_temporal'
        self.destino.save(update_fields=['stripe_price_id_mensal'])
        return dict(id=identificador, customer='cus_paga', status='paid',
            amount_paid=2000, currency='brl',
            parent={'subscription_details': {'subscription': 'sub_atual'}},
            lines={'data': [{'pricing': {'price_details': {'price': 'price_temporal'}},
                'period': {'start': int(inicio.timestamp()), 'end': int(fim.timestamp())}}]})

    def preparar_renovacao_automatica(self):
        inicio = datetime(2026, 12, 1, tzinfo=dt_timezone.utc)
        self.assinatura.plano = self.destino
        self.assinatura.ciclo_pagamento = 'mensal'
        self.assinatura.data_inicio = datetime(2026, 11, 1, tzinfo=dt_timezone.utc)
        self.assinatura.data_fim = inicio
        self.assinatura.save()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio - timedelta(days=1)):
            alteracao = self.confirmar(checkout_id=None, invoice_id='in_automatica',
                periodo_inicio=inicio, periodo_fim=datetime(2027, 1, 1, tzinfo=dt_timezone.utc))
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        return alteracao, inicio

    def test_direitos_reconciliam_renovacao_no_primeiro_acesso_e_apos_dias(self):
        from configuracao.services_assinatura import assinatura_esta_regular, obter_assinatura_ministerio
        alteracao, inicio = self.preparar_renovacao_automatica()
        historico = list(HistoricoAssinatura.objects.values())
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio + timedelta(days=3)):
            self.assertTrue(assinatura_esta_regular(obter_assinatura_ministerio(self.ministerio), self.ministerio))
        alteracao.refresh_from_db()
        self.assinatura.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(self.assinatura.data_fim, alteracao.periodo_fim)
        self.assertEqual(list(HistoricoAssinatura.objects.values()), historico)

    def test_consulta_generica_nao_reconcilia_e_acessos_posteriores_nao_escrevem(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from configuracao.services_assinatura import assinatura_esta_regular, obter_assinatura_ministerio
        alteracao, inicio = self.preparar_renovacao_automatica()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio):
            obter_assinatura_ministerio(self.ministerio)
            alteracao.refresh_from_db()
            self.assertEqual(alteracao.estado_ativacao, 'pendente')
            self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
            self.assinatura.refresh_from_db()
            with CaptureQueriesContext(connection) as consultas:
                for _ in range(2):
                    self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
            self.assertFalse(any(q['sql'].lstrip().upper().startswith(('UPDATE', 'INSERT', 'DELETE')) for q in consultas))

    def test_reconciliacao_automatica_nao_antecipa_nem_ativa_incompativel(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        alteracao, inicio = self.preparar_renovacao_automatica()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio - timedelta(seconds=1)):
            self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        self.pessoa()
        self.pessoa()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio):
            self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')

    def test_reconciliacao_automatica_preserva_cancelamento_e_outro_ministerio(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        from django.contrib.auth.models import User
        alteracao, inicio = self.preparar_renovacao_automatica()
        outro = Ministerio.objects.create(nome_fantasia='Outro automatico', ativo=True,
            administrador_principal=User.objects.create_user(username='outro-automatico'))
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio):
            assinatura_esta_regular(None, outro)
            self.assinatura.status = 'cancelada'
            self.assinatura.save(update_fields=['status'])
            self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        self.assertFalse(outro.alteracoes_pagas.exists())

    def test_reconciliacao_automatica_falha_transitoria_nao_concede_direitos(self):
        from django.db import OperationalError
        from configuracao.services_assinatura import assinatura_esta_regular, ministerio_pode_usar_modulo
        alteracao, inicio = self.preparar_renovacao_automatica()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio), patch(
                'configuracao.services_alteracoes_pagas.revalidar_alteracao_paga', side_effect=OperationalError('falha simulada')) as revalidar:
            self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
            revalidar.assert_called_once()
            self.assertFalse(ministerio_pode_usar_modulo(self.ministerio, 'secretaria'))
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')

    def test_reconciliacao_automatica_nao_esconde_erro_financeiro(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        _, inicio = self.preparar_renovacao_automatica()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio), patch(
                'configuracao.services_alteracoes_pagas.revalidar_alteracao_paga', side_effect=ValueError('defeito simulado')):
            with self.assertRaises(ValueError):
                assinatura_esta_regular(self.assinatura, self.ministerio)

    def test_reconciliacao_automatica_rele_assinatura_sob_lock_e_rollback(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        from django.db import transaction
        alteracao, inicio = self.preparar_renovacao_automatica()
        historico = list(HistoricoAssinatura.objects.values())
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio):
            with transaction.atomic():
                self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
                transaction.set_rollback(True)
        alteracao.refresh_from_db()
        self.assinatura.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        self.assertEqual(self.assinatura.data_fim, inicio)
        self.assertEqual(list(HistoricoAssinatura.objects.values()), historico)

    def test_reconciliacao_automatica_nao_regride_periodo_mais_recente(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        alteracao, inicio = self.preparar_renovacao_automatica()
        self.assinatura.data_inicio = inicio + timedelta(days=1)
        self.assinatura.data_fim = inicio + timedelta(days=30)
        self.assinatura.save(update_fields=['data_inicio', 'data_fim'])
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio + timedelta(days=2)), patch(
                'configuracao.services_alteracoes_pagas.revalidar_alteracao_paga') as revalidar:
            self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
            revalidar.assert_not_called()
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')

    def test_reconciliacao_automatica_recusa_vinculos_incompletos_ou_divergentes(self):
        from configuracao.services_assinatura import assinatura_esta_regular
        alteracao, inicio = self.preparar_renovacao_automatica()
        for campo, invalido in (
                ('stripe_customer_id', 'cus_outro'), ('stripe_subscription_id', 'sub_outra'),
                ('stripe_invoice_id', None), ('estado_sincronizacao', 'excecao'),
                ('ciclo_pagamento', 'anual'), ('valor_minor', 0)):
            with self.subTest(campo=campo):
                original = getattr(alteracao, campo)
                AlteracaoAssinaturaPaga.objects.filter(pk=alteracao.pk).update(**{campo: invalido})
                with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio), patch(
                        'configuracao.services_alteracoes_pagas.revalidar_alteracao_paga') as revalidar:
                    self.assertFalse(assinatura_esta_regular(self.assinatura, self.ministerio))
                    revalidar.assert_not_called()
                AlteracaoAssinaturaPaga.objects.filter(pk=alteracao.pk).update(**{campo: original})

    def test_reconciliacao_automatica_reconfere_candidato_depois_do_lock(self):
        from configuracao.services_assinatura import assinatura_esta_regular, bloquear_ministerio_capacidade
        alteracao, inicio = self.preparar_renovacao_automatica()

        def lock_apos_outro_acesso(**lookup):
            # Interleaving simulado: outro acesso terminou antes de obtermos o
            # lock. Não comprova simultaneidade nem locks reais no PostgreSQL.
            revalidar_alteracao_paga(ministerio_id=self.ministerio.pk, alteracao_id=alteracao.pk)
            return bloquear_ministerio_capacidade(**lookup)

        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio), patch(
                'configuracao.services_assinatura.bloquear_ministerio_capacidade', side_effect=lock_apos_outro_acesso), patch(
                'configuracao.services_alteracoes_pagas.revalidar_alteracao_paga', wraps=revalidar_alteracao_paga) as revalidar:
            self.assertTrue(assinatura_esta_regular(self.assinatura, self.ministerio))
            revalidar.assert_not_called()
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id='in_automatica').count(), 1)

    def test_renovacao_historica_completa_sem_ativacao_retroativa(self):
        outubro = datetime(2026, 10, 1, tzinfo=dt_timezone.utc)
        novembro = datetime(2026, 11, 1, tzinfo=dt_timezone.utc)
        dezembro = datetime(2026, 12, 1, tzinfo=dt_timezone.utc)
        agora = novembro + timedelta(days=2)
        antes = AssinaturaMinisterio.objects.filter(pk=self.assinatura.pk).values().get()
        inicial = self.invoice_renovacao_temporal('in_inicial_historica', outubro, novembro)
        renovacao = self.invoice_renovacao_temporal('in_renovacao_atual', novembro, dezembro)
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=agora):
            self.assertEqual(self.webhook('invoice.paid', inicial, 'evt_historico',
                criado=int(outubro.timestamp())).status_code, 200)
            historica = AlteracaoAssinaturaPaga.objects.get(stripe_invoice_id=inicial['id'])
            self.assertEqual((historica.estado_pagamento, historica.estado_regularizacao,
                historica.estado_ativacao), ('confirmado', 'vencida', 'excecao'))
            self.assertEqual(AssinaturaMinisterio.objects.filter(pk=self.assinatura.pk).values().get(), antes)
            self.assertEqual(self.webhook('invoice.paid', renovacao, 'evt_renovacao_atual',
                criado=int(novembro.timestamp())).status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id,
            self.assinatura.id_transacao_gateway, self.assinatura.data_inicio, self.assinatura.data_fim),
            ('ativa', self.destino.pk, 'sub_atual', novembro, dezembro))
        self.assertEqual(self.ministerio.stripe_customer_id, 'cus_paga')
        for invoice in (inicial, renovacao):
            self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id=invoice['id'],
                status='paga', ministerio=self.ministerio, valor=20).count(), 1)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 2)
        self.assertEqual(self.assinatura.plano.limite_membros, 1)
        historica.refresh_from_db()
        self.assertEqual(historica.estado_ativacao, 'excecao')

    def test_renovacao_futura_preserva_direitos_e_revalida_sem_duplicar(self):
        inicio = datetime(2026, 12, 1, tzinfo=dt_timezone.utc)
        fim = datetime(2027, 1, 1, tzinfo=dt_timezone.utc)
        agora = inicio - timedelta(days=1)
        self.assinatura.data_inicio = datetime(2026, 11, 1, tzinfo=dt_timezone.utc)
        self.assinatura.data_fim = inicio
        self.assinatura.save(update_fields=['data_inicio', 'data_fim'])
        antes = AssinaturaMinisterio.objects.filter(pk=self.assinatura.pk).values().get()
        invoice = self.invoice_renovacao_temporal('in_renovacao_futura', inicio, fim)
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=agora):
            self.assertEqual(self.webhook('invoice.paid', invoice, 'evt_futura',
                criado=int(agora.timestamp())).status_code, 200)
        alteracao = AlteracaoAssinaturaPaga.objects.get(stripe_invoice_id=invoice['id'])
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_ativacao), ('confirmado', 'pendente'))
        self.assertEqual(AssinaturaMinisterio.objects.filter(pk=self.assinatura.pk).values().get(), antes)
        historico = list(HistoricoAssinatura.objects.values())
        self.assertEqual(len(historico), 1)
        self.assertEqual(historico[0]['status'], 'paga')
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio):
            for _ in range(2):
                alteracao = revalidar_alteracao_paga(ministerio_id=self.ministerio.pk, alteracao_id=alteracao.pk)
        self.assinatura.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual((self.assinatura.plano_id, self.assinatura.data_inicio,
            self.assinatura.data_fim), (self.destino.pk, inicio, fim))
        self.assertEqual(list(HistoricoAssinatura.objects.values()), historico)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)

    def test_renovacao_reentregue_atrasada_cancelada_e_isolada(self):
        from django.contrib.auth.models import User
        outro = Ministerio.objects.create(nome_fantasia='Outro temporal', ativo=True,
            administrador_principal=User.objects.create_user(username='outro-temporal'))
        outro_antes = Ministerio.objects.filter(pk=outro.pk).values().get()
        grupos = list(self.user.groups.order_by('pk').values_list('pk', flat=True))
        permissoes = list(self.user.user_permissions.order_by('pk').values_list('pk', flat=True))
        inicio = datetime(2026, 12, 1, tzinfo=dt_timezone.utc)
        fim = datetime(2027, 1, 1, tzinfo=dt_timezone.utc)
        atual = self.invoice_renovacao_temporal('in_atual_temporal', inicio, fim)
        antigo = self.invoice_renovacao_temporal('in_antiga_temporal',
            datetime(2026, 11, 1, tzinfo=dt_timezone.utc), inicio)
        plano_antes = Plano.objects.filter(pk=self.destino.pk).values().get()
        with patch('configuracao.services_alteracoes_pagas.timezone.now', return_value=inicio + timedelta(days=1)):
            for evento in ('evt_atual_temporal', 'evt_atual_temporal', 'evt_reentrega_temporal'):
                self.assertEqual(self.webhook('invoice.paid', atual, evento,
                    criado=int(inicio.timestamp())).status_code, 200)
            assinatura_antes = AssinaturaMinisterio.objects.filter(pk=self.assinatura.pk).values().get()
            self.assertEqual(self.webhook('invoice.paid', antigo, 'evt_antiga_temporal',
                criado=int((inicio - timedelta(days=30)).timestamp())).status_code, 200)
            self.assertEqual(AssinaturaMinisterio.objects.filter(pk=self.assinatura.pk).values().get(), assinatura_antes)
            self.assertEqual(self.webhook('customer.subscription.deleted',
                dict(id='sub_atual', customer='cus_paga'), 'evt_cancelamento_temporal',
                criado=int((inicio + timedelta(hours=1)).timestamp())).status_code, 200)
            self.assertEqual(self.webhook('invoice.paid', antigo, 'evt_antiga_apos_cancelamento',
                criado=int((inicio - timedelta(days=30)).timestamp())).status_code, 200)
            alteracao = AlteracaoAssinaturaPaga.objects.get(stripe_invoice_id=antigo['id'])
            with self.assertRaises(AlteracaoAssinaturaPaga.DoesNotExist):
                revalidar_alteracao_paga(ministerio_id=outro.pk, alteracao_id=alteracao.pk)
            revalidar_alteracao_paga(ministerio_id=self.ministerio.pk, alteracao_id=alteracao.pk)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'cancelada')
        for invoice in (atual, antigo):
            self.assertEqual(HistoricoAssinatura.objects.filter(stripe_invoice_id=invoice['id'], status='paga').count(), 1)
        self.assertEqual(Ministerio.objects.filter(pk=outro.pk).values().get(), outro_antes)
        self.assertFalse(outro.alteracoes_pagas.exists())
        self.assertEqual(Plano.objects.filter(pk=self.destino.pk).values().get(), plano_antes)
        self.assertEqual(list(self.user.groups.order_by('pk').values_list('pk', flat=True)), grupos)
        self.assertEqual(list(self.user.user_permissions.order_by('pk').values_list('pk', flat=True)), permissoes)

    def test_falha_sincronizacao_nao_e_limpa_pela_revalidacao(self):
        self.pessoa()
        self.pessoa()
        alteracao = self.confirmar()
        registrar_falha_sincronizacao(ministerio_id=self.ministerio.pk, alteracao_id=alteracao.pk, motivo='timeout simulado')
        alteracao = revalidar_alteracao_paga(ministerio_id=self.ministerio.pk, alteracao_id=alteracao.pk)
        self.assertEqual(alteracao.estado_sincronizacao, 'excecao')
        self.assertIn('Nenhuma suspensão', alteracao.detalhe)

    def test_falha_historico_reverte_toda_confirmacao(self):
        with patch.object(HistoricoAssinatura.objects, 'get_or_create', side_effect=RuntimeError('falha intermediária')):
            with self.assertRaises(RuntimeError):
                self.confirmar()
        self.assertFalse(AlteracaoAssinaturaPaga.objects.exists())
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_identificador_nao_pode_mudar_de_tenant(self):
        from django.contrib.auth.models import User
        alteracao = self.confirmar()
        outro = Ministerio.objects.create(nome_fantasia='Outro', ativo=True, administrador_principal=User.objects.create_user(username='outro-pago'))
        with self.assertRaises(PermissionDenied):
            self.confirmar(ministerio_id=outro.pk)
        with self.assertRaises(AlteracaoAssinaturaPaga.DoesNotExist):
            revalidar_alteracao_paga(ministerio_id=outro.pk, alteracao_id=alteracao.pk)

    def test_pagamento_antigo_nao_substitui_ativacao_mais_nova(self):
        self.confirmar()
        antigo = self.confirmar(checkout_id='cs_antigo', invoice_id='in_antigo',
            periodo_inicio=self.agora - timedelta(days=2), stripe_criado_em=int(self.agora.timestamp()) - 50)
        self.assertEqual(antigo.estado_sincronizacao, 'excecao')
        self.assertEqual(HistoricoAssinatura.objects.count(), 2)

    def webhook(self, tipo, objeto, evento='evt_p38c', criado=None):
        with patch('configuracao.views.stripe.Webhook.construct_event', return_value={
                'id': evento, 'type': tipo, 'created': criado or int(self.agora.timestamp()), 'data': {'object': objeto}}):
            return self.client.post(reverse('configuracao:stripe_webhook'), '{}',
                content_type='application/json', HTTP_STRIPE_SIGNATURE='ficticia')

    def checkout(self):
        return dict(id='cs_paga', mode='subscription', status='complete', payment_status='paid',
            customer='cus_paga', amount_total=2000, currency='brl', invoice='in_paga',
            subscription=dict(id='sub_atual', status='active', current_period_start=int((self.agora - timedelta(days=1)).timestamp()),
                current_period_end=int((self.agora + timedelta(days=20)).timestamp())),
            metadata=dict(ministerio_id=str(self.ministerio.pk), plano_id=str(self.destino.pk), ciclo_pagamento='mensal'))

    def test_webhook_pago_duplicado_preserva_um_pagamento(self):
        self.pessoa()
        self.pessoa()
        for _ in range(2):
            self.assertEqual(self.webhook('checkout.session.completed', self.checkout()).status_code, 200)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)
        self.assertEqual(HistoricoAssinatura.objects.count(), 1)
        self.assertEqual(EventoStripeProcessado.objects.count(), 1)
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.plano_id, self.plano.pk)

    def test_plano_desativado_apos_checkout_nao_perde_pagamento(self):
        self.destino.ativo = False
        self.destino.save(update_fields=['ativo'])
        self.assertEqual(self.webhook('checkout.session.completed', self.checkout()).status_code, 200)
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_ativacao), ('confirmado', 'pendente'))
        self.assertTrue(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga').exists())

    def test_evento_antigo_de_cancelamento_nao_remove_ativacao_paga(self):
        self.confirmar()
        resposta = self.webhook('customer.subscription.deleted', dict(id='sub_atual', customer='cus_paga'),
            criado=int(self.agora.timestamp()) - 60)
        self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.status, self.assinatura.plano_id), ('ativa', self.destino.pk))

    def test_subscription_updated_sem_fatura_nao_concede_outro_plano(self):
        self.destino.stripe_price_id_mensal = 'price_destino'
        self.destino.save(update_fields=['stripe_price_id_mensal'])
        fim = self.assinatura.data_fim
        resposta = self.webhook('customer.subscription.updated', dict(id='sub_atual', customer='cus_paga', status='active',
            items={'data': [{'price': {'id': 'price_destino'}}]}, current_period_end=int((fim + timedelta(days=30)).timestamp())))
        self.assertEqual(resposta.status_code, 200)
        self.assinatura.refresh_from_db()
        self.assertEqual((self.assinatura.plano_id, self.assinatura.data_fim), (self.plano.pk, fim))

    def test_pagamento_atrasado_apos_cancelamento_nao_reativa_recorrencia(self):
        resposta = self.webhook('customer.subscription.deleted', dict(id='sub_atual', customer='cus_paga'))
        self.assertEqual(resposta.status_code, 200)
        alteracao = self.confirmar()
        self.assinatura.refresh_from_db()
        self.assertEqual(self.assinatura.status, 'cancelada')
        self.assertEqual(alteracao.estado_sincronizacao, 'excecao')
        self.assertEqual(alteracao.estado_pagamento, 'confirmado')
        self.assertTrue(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga').exists())

    def test_revalidacao_http_rejeita_alteracao_de_outro_ministerio(self):
        from django.contrib.auth.models import User
        outro = Ministerio.objects.create(nome_fantasia='Outro', ativo=True, administrador_principal=User.objects.create_user(username='outro-http'))
        alteracao = AlteracaoAssinaturaPaga.objects.create(ministerio=outro, estado_pagamento='confirmado')
        self.assertEqual(self.client.post(self.billing, {'revalidar_alteracao': alteracao.pk}).status_code, 404)
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'pendente')

    def test_revalidacao_exige_permissao_administrativa(self):
        from configuracao.views import gerenciar_assinatura
        alteracao = self.confirmar()
        request = RequestFactory().post(self.billing, {'revalidar_alteracao': alteracao.pk})
        request.user = type(self.user).objects.create_user(username='sem-permissao-comercial')
        with self.assertRaises(PermissionDenied):
            gerenciar_assinatura(request)

    def test_customer_divergente_nao_ativa_mesmo_ministerio(self):
        alteracao = self.confirmar(customer_id='cus_divergente')
        self.assertEqual(alteracao.estado_sincronizacao, 'excecao')
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        self.assertEqual(alteracao.estado_pagamento, 'confirmado')

    def test_preco_desconhecido_na_fatura_nao_reutiliza_plano_anterior(self):
        resposta = self.webhook('invoice.paid', dict(id='in_desconhecida', subscription='sub_atual', customer='cus_paga',
            amount_paid=2000, currency='brl', lines={'data': [{'price': {'id': 'price_nao_mapeado'},
                'period': {'start': int((self.agora - timedelta(days=1)).timestamp()), 'end': int((self.agora + timedelta(days=20)).timestamp())}}]}))
        self.assertEqual(resposta.status_code, 200)
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertIsNone(alteracao.plano_solicitado_id)
        self.assertEqual(alteracao.estado_ativacao, 'pendente')
        self.assertTrue(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga').exists())

    def test_checkout_basil_obtem_periodo_do_item(self):
        sessao = self.checkout()
        sub = sessao['subscription']
        sub['items'] = {'data': [{'current_period_start': sub.pop('current_period_start'), 'current_period_end': sub.pop('current_period_end')}]}
        self.assertEqual(self.webhook('checkout.session.completed', sessao).status_code, 200)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_ativacao, 'ativada')

    def test_invoice_basil_preserva_vinculo_plano_e_periodo(self):
        self.destino.stripe_price_id_mensal = 'price_basil'
        self.destino.save(update_fields=['stripe_price_id_mensal'])
        invoice = dict(id='in_basil', customer='cus_paga', amount_paid=2000, currency='brl',
            parent={'subscription_details': {'subscription': 'sub_atual'}},
            lines={'data': [{'pricing': {'price_details': {'price': 'price_basil'}},
                'period': {'start': int((self.agora - timedelta(days=1)).timestamp()), 'end': int((self.agora + timedelta(days=20)).timestamp())}}]})
        self.assertEqual(self.webhook('invoice.paid', invoice).status_code, 200)
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((alteracao.stripe_subscription_id, alteracao.plano_solicitado_id, alteracao.estado_ativacao), ('sub_atual', self.destino.pk, 'ativada'))

    def test_webhook_antes_de_gravar_checkout_reutiliza_intencao(self):
        intent = AlteracaoAssinaturaPaga.objects.create(ministerio=self.ministerio, plano_solicitado=self.destino,
            requisicao_checkout={'session_params': {'mode': 'subscription'}})
        sessao = self.checkout()
        sessao['metadata']['alteracao_paga_id'] = str(intent.pk)
        self.assertEqual(self.webhook('checkout.session.completed', sessao).status_code, 200)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)
        intent.refresh_from_db()
        self.assertEqual(intent.stripe_checkout_id, sessao['id'])

    def test_invoice_com_proration_nao_concede_plano_automaticamente(self):
        self.destino.stripe_price_id_mensal = 'price_proration'
        self.destino.save(update_fields=['stripe_price_id_mensal'])
        self.assertEqual(self.webhook('invoice.paid', dict(id='in_proration', subscription='sub_atual',
            customer='cus_paga', amount_paid=2000, currency='brl', lines={'data': [dict(
                price={'id': 'price_proration'}, proration=True,
                period={'start': int((self.agora - timedelta(days=1)).timestamp()), 'end': int((self.agora + timedelta(days=20)).timestamp())})]})).status_code, 200)
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual(alteracao.estado_pagamento, 'confirmado')
        self.assertEqual(alteracao.estado_ativacao, 'pendente')

    def test_invoice_price_desconhecido_com_intencao_nao_ativa_plano_presumido(self):
        intent = AlteracaoAssinaturaPaga.objects.create(ministerio=self.ministerio, plano_solicitado=self.destino,
            requisicao_checkout={'session_params': {'mode': 'subscription'}})
        self.assertEqual(self.webhook('invoice.paid', dict(id='in_price_incerto', customer='cus_paga',
            parent={'subscription_details': {'subscription': 'sub_atual', 'metadata': {'alteracao_paga_id': str(intent.pk)}}},
            amount_paid=2000, currency='brl', lines={'data': [{'pricing': {'price_details': {'price': 'price_desconhecido'}},
                'period': {'start': int((self.agora - timedelta(days=1)).timestamp()), 'end': int((self.agora + timedelta(days=20)).timestamp())}}]})).status_code, 200)
        intent.refresh_from_db()
        self.assertEqual((intent.estado_pagamento, intent.estado_ativacao), ('confirmado', 'pendente'))
