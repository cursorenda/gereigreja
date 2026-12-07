"""P3.14A: fronteiras HTTP/Stripe reais, provedor mockado e banco descartável."""
from types import SimpleNamespace
from datetime import timedelta
import stripe
from unittest.mock import patch
from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from configuracao.models import AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura, Ministerio, Plano
from tests import test_contratacao_stripe as contratos


class StripeSemLockTests(TransactionTestCase):
    setUp = contratos.ContratacaoStripeTests.setUp
    contratar = contratos.ContratacaoStripeTests.contratar
    pessoa = contratos.ContratacaoStripeTests.pessoa
    confirmar_pagamento = contratos.ContratacaoStripeTests.confirmar_pagamento

    def test_checkout_persiste_intencao_e_libera_transacao_antes_do_provedor(self):
        self.ministerio.stripe_customer_id = None
        self.ministerio.save(update_fields=['stripe_customer_id'])
        observadas = []
        for mock in (self.customer, self.customer_get, self.subs, self.faturas, self.sessoes, self.create):
            resposta = mock.return_value

            def fora(*args, resultado=resposta, **kwargs):
                observadas.append(connection.in_atomic_block)
                self.assertFalse(connection.in_atomic_block, 'HTTP Stripe retém transação')
                self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_pagamento, 'aguardando')
                return resultado

            mock.side_effect = fora
        resposta = self.contratar()
        self.assertEqual(observadas, [False] * 6)
        self.assertRedirects(resposta, self.sessao['url'], fetch_redirect_response=False)

    def test_reconciliacao_http_e_faturas_nao_retem_transacao(self):
        observadas = []

        def checkout(*args, **kwargs):
            observadas.append(connection.in_atomic_block)
            self.assertFalse(connection.in_atomic_block)
            return {'metadata': {}}

        def faturas(*args, **kwargs):
            observadas.append(connection.in_atomic_block)
            self.assertFalse(connection.in_atomic_block)
            return SimpleNamespace(data=[])

        self.retrieve.side_effect = checkout
        self.faturas.side_effect = faturas
        resposta = self.client.get(self.billing, {'status': 'success', 'session_id': 'cs_ficticia'})
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(observadas, [False, False])

    def test_timeout_tardio_nao_remove_bloqueio_definitivo_de_outra_tentativa(self):
        def resposta_perdida(**kwargs):
            self.subs.return_value = {'data': [{'id': 'sub_ambigua', 'status': 'active'}], 'has_more': False}
            self.assertEqual(self.contratar().status_code, 302)
            self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_sincronizacao, 'excecao')
            raise stripe.error.APIConnectionError('resposta perdida fictícia')

        self.create.side_effect = resposta_perdida
        self.contratar()
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_sincronizacao, 'excecao')

    def test_webhook_antes_da_resposta_http_preserva_pagamento_e_ativacao(self):
        def confirmar(**kwargs):
            self.assertFalse(connection.in_atomic_block)
            self.confirmar_pagamento()
            return self.sessao

        self.create.side_effect = confirmar
        resposta = self.contratar()
        self.assertTrue(resposta['Location'].endswith(self.billing))
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_ativacao), ('confirmado', 'ativada'))
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga').count(), 1)
        self.confirmar_pagamento()
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao).count(), 1)

    def test_timeout_apos_webhook_nao_regride_estado_confirmado(self):
        def confirmar_sem_resposta(**kwargs):
            self.confirmar_pagamento()
            raise stripe.error.APIConnectionError('resposta perdida fictícia')

        self.create.side_effect = confirmar_sem_resposta
        self.contratar()
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_sincronizacao,
                          alteracao.estado_ativacao), ('confirmado', 'confirmada', 'ativada'))
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao).count(), 1)

    def test_duas_requisicoes_intercaladas_compartilham_chave_e_intencao(self):
        respostas = []

        def criar(**kwargs):
            self.assertFalse(connection.in_atomic_block)
            if self.create.call_count == 1:
                respostas.append(self.contratar())
            return self.sessao

        self.create.side_effect = criar
        respostas.append(self.contratar())
        self.assertEqual(len(respostas), 2)
        for resposta in respostas:
            self.assertRedirects(resposta, self.sessao['url'], fetch_redirect_response=False)
        self.assertEqual(self.create.call_count, 2)
        self.assertEqual(self.create.call_args_list[0], self.create.call_args_list[1])
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)
        self.assertFalse(HistoricoAssinatura.objects.exists())
        self.assertFalse(AssinaturaMinisterio.objects.exists())

    def test_processo_interrompido_reutiliza_intencao_e_parametros(self):
        self.create.side_effect = KeyboardInterrupt('interrupção sintética')
        with self.assertRaises(KeyboardInterrupt):
            self.contratar()
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual(alteracao.estado_pagamento, 'aguardando')
        self.assertIsNone(alteracao.stripe_checkout_id)
        self.create.side_effect = None
        self.assertRedirects(self.contratar(), self.sessao['url'], fetch_redirect_response=False)
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().pk, alteracao.pk)
        self.assertEqual(self.create.call_args_list[0], self.create.call_args_list[1])

    def test_chave_em_uso_permite_retry_sem_nova_intencao(self):
        self.create.side_effect = [stripe.error.InvalidRequestError('chave em uso', None,
            code='idempotency_key_in_use'), self.sessao]
        self.contratar()
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_sincronizacao, 'pendente')
        self.assertRedirects(self.contratar(), self.sessao['url'], fetch_redirect_response=False)
        self.assertEqual(self.create.call_args_list[0], self.create.call_args_list[1])
        self.assertEqual(AlteracaoAssinaturaPaga.objects.count(), 1)

    def test_parametros_divergentes_para_mesma_chave_exigem_conciliacao(self):
        self.create.side_effect = stripe.error.IdempotencyError('parâmetros divergentes')
        self.contratar()
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().estado_sincronizacao, 'excecao')
        self.contratar()
        self.assertEqual(self.create.call_count, 1)

    def test_customer_conhecido_apos_timeout_na_inspecao_nao_e_recriado(self):
        self.ministerio.stripe_customer_id = None
        self.ministerio.save(update_fields=['stripe_customer_id'])
        self.customer_get.side_effect = [stripe.error.APIConnectionError('timeout'), self.customer_get.return_value]
        self.contratar()
        self.assertEqual(AlteracaoAssinaturaPaga.objects.get().stripe_customer_id, 'cus_primeira')
        self.assertRedirects(self.contratar(), self.sessao['url'], fetch_redirect_response=False)
        self.assertEqual(self.customer.call_count, 1)

    def test_capacidade_durante_http_preserva_checkout_pagamento_e_regularizacao(self):
        from secretaria.models import Pessoa
        from configuracao.services_assinatura import salvar_pessoa_com_capacidade
        gratuito = Plano.objects.create(codigo_plano='pioneiro', nome='pioneiro',
            limite_membros=5, limite_igrejas=1)
        anterior = AssinaturaMinisterio.objects.create(ministerio=self.ministerio, plano=gratuito,
            status='gratuita', data_inicio=timezone.now())
        pessoas = []

        def consumir(**kwargs):
            self.assertFalse(connection.in_atomic_block)
            for _ in range(3):
                pessoa = Pessoa(nome='Consumo sintético', igreja=self.igreja,
                    status_pessoa=self.ativo, tipo_pessoa=self.tipo)
                salvar_pessoa_com_capacidade(pessoa)
                pessoas.append(pessoa)
            return self.sessao

        self.create.side_effect = consumir
        resposta = self.contratar()
        self.assertTrue(resposta['Location'].endswith(self.billing))
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual(alteracao.stripe_checkout_id, self.sessao['id'])
        self.assertEqual(alteracao.estado_pagamento, 'aguardando')
        alteracao = self.confirmar_pagamento()
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_ativacao), ('confirmado', 'pendente'))
        anterior.refresh_from_db()
        self.assertEqual(anterior.plano_id, gratuito.pk)
        resposta = self.client.post(self.billing, {'action': 'reduzir_consumo_pessoa', 'pessoa_id': pessoas[-1].pk})
        self.assertEqual(resposta.status_code, 302)
        self.client.post(self.billing, {'revalidar_alteracao': alteracao.pk})
        alteracao.refresh_from_db()
        self.assertEqual(alteracao.estado_ativacao, 'ativada')
        self.assertEqual(self.create.call_count, 1)
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga').count(), 1)

    def test_faturas_de_snapshot_obsoleto_nao_sao_expostas(self):
        def mudar_customer(**kwargs):
            Ministerio.objects.filter(pk=self.ministerio.pk).update(stripe_customer_id='cus_novo')
            return SimpleNamespace(data=[{'number': 'FATURA_OBSOLETA_SINTETICA'}])

        self.faturas.side_effect = mudar_customer
        resposta = self.client.get(self.billing)
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context['invoices'], [])
        self.assertNotContains(resposta, 'FATURA_OBSOLETA_SINTETICA')

    def test_falha_na_listagem_nao_desfaz_reconciliacao_de_pagamento(self):
        self.contratar()
        agora = timezone.now()
        self.retrieve.return_value = self.sessao | dict(status='complete', payment_status='paid',
            amount_total=9000, currency='brl', invoice='in_primeira', metadata=self.create.call_args.kwargs['metadata'],
            subscription={'id': 'sub_nova', 'status': 'active', 'items': {'data': [{
                'current_period_start': int(agora.timestamp()),
                'current_period_end': int((agora + timedelta(days=30)).timestamp())}]}})
        self.faturas.side_effect = stripe.error.APIConnectionError('listagem indisponível')
        resposta = self.client.get(self.billing, {'status': 'success', 'session_id': self.sessao['id']})
        self.assertEqual(resposta.status_code, 200)
        alteracao = AlteracaoAssinaturaPaga.objects.get()
        self.assertEqual((alteracao.estado_pagamento, alteracao.estado_ativacao), ('confirmado', 'ativada'))
        self.assertEqual(HistoricoAssinatura.objects.filter(alteracao_paga=alteracao, status='paga').count(), 1)

    def test_paginacao_lazy_tambem_ocorre_fora_de_transacao(self):
        teste = self

        class Paginas:
            def auto_paging_iter(self):
                teste.assertFalse(connection.in_atomic_block)
                yield from ()

        self.subs.return_value = Paginas()
        self.assertRedirects(self.contratar(), self.sessao['url'], fetch_redirect_response=False)
