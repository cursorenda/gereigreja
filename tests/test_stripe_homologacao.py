"""Blindagem P3.15B: nenhum socket, credencial real ou banco."""
import unittest
import json
import hashlib
import hmac
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch


class ModoRecorrenteLancadorTests(unittest.TestCase):
    def test_b2_pipe_restrito_a_identidade_e_tentativa_exatas(self):
        from homologar_stripe import validar_modo
        env = {'GEREIGREJA_P313_RUN_ID': '2b6ec7637706',
               'GEREIGREJA_P313_CLUSTER_ID': '7715242240236219104'}
        args = SimpleNamespace(modo='recorrente', conta='acct_1RgbCBAnZfni1bcX', ministerio_id=1,
            plano_id=2, price_id='price_1UhxGQAnZfni1bcXJM9d92jm', execucao='b2d2ec763706',
            autorizar_recorrencia='EXECUTAR_RECORRENCIA_2b6ec7637706_b2d2ec763706',
            vincular_inicial=True, receber_inicial=False, chave_pipe_b2=True)
        validar_modo(args, env)
        for change in ({'chave_pipe_b2': False}, {'vincular_inicial': False}, {'receber_inicial': True},
                       {'execucao': 'b1d2ec763706'}, {'plano_id': 3}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validar_modo(SimpleNamespace(**(vars(args) | change)), env)
        with self.assertRaises(ValueError):
            validar_modo(args, env | {'GEREIGREJA_P313_CLUSTER_ID': '7714408141576184216'})

    def test_pipe_b2_exige_chave_valida_e_liberacao_sem_prompt(self):
        from io import StringIO
        import homologar_stripe
        segredo = 'sk_test_SinteticaB2'
        saida = StringIO()
        with patch('getpass.getpass', side_effect=AssertionError('Prompt filho proibido')):
            self.assertEqual(homologar_stripe.receber_chave_b2(
                StringIO(segredo + '\nC4_B2_CONTINUAR\n'), saida), segredo)
        self.assertEqual(saida.getvalue(), 'C4_B2_CHAVE_RECEBIDA\n')
        self.assertNotIn(segredo, saida.getvalue())
        for entrada in ('', '\n', 'sk_live_ficticia\n', segredo + '\n', segredo + '\nINVALIDO\n'):
            with self.subTest(tipo='entrada_recusada'), self.assertRaises(ValueError):
                homologar_stripe.receber_chave_b2(StringIO(entrada), StringIO())

    def test_b2_sem_liberacao_para_antes_de_django_claim_rede_e_prompt(self):
        import os
        import sys
        from io import StringIO
        import homologar_stripe
        import django
        env = dict(GEREIGREJA_STRIPE_HOMOLOGACAO='SOMENTE_TEST_MODE',
            GEREIGREJA_P313_RUN_ID='2b6ec7637706', GEREIGREJA_P313_CLUSTER_ID='7715242240236219104')
        out, err = StringIO(), StringIO()
        with patch.dict(os.environ, env), patch('sys.stdin', StringIO('sk_test_SentinelaB2\n')), \
             patch('sys.stdout', out), patch('sys.stderr', err), \
             patch.object(django, 'setup') as setup, patch.object(homologar_stripe, 'reservar_claim') as claim, \
             patch('core.stripe_homologacao.instalar_guarda_rede'), \
             patch('getpass.getpass') as prompt, \
             patch('requests.sessions.Session.request', side_effect=AssertionError('Rede proibida')) as rede:
            result = homologar_stripe.main(['--modo','recorrente','--conta','acct_1RgbCBAnZfni1bcX',
                '--ministerio-id','1','--plano-id','2','--price-id','price_1UhxGQAnZfni1bcXJM9d92jm',
                '--autorizar-rede','CONECTAR_SOMENTE_STRIPE_TEST_MODE','--execucao','b2d2ec763706',
                '--autorizar-recorrencia','EXECUTAR_RECORRENCIA_2b6ec7637706_b2d2ec763706',
                '--vincular-inicial','--chave-pipe-b2'])
        self.assertEqual(result, 1)
        for mock in (setup, claim, prompt, rede): mock.assert_not_called()
        self.assertNotIn('sk_test_SentinelaB2', out.getvalue() + err.getvalue())

    def _vinculacao_mockada(self, *, b2=False):
        import os
        import sys
        from types import ModuleType
        import homologar_stripe
        from core.stripe_homologacao import TransporteTeste
        import core.stripe_ensaio as modulo
        fake_django = ModuleType('django')
        fake_django.setup = Mock()
        fake_conf = ModuleType('django.conf')
        fake_conf.settings = SimpleNamespace(DATABASES={}, P313_ALVO={
            'run': '2b6ec7637706', 'root': SimpleNamespace()})
        escopo = Mock()
        escopo.price_id = 'price_1UhxGQAnZfni1bcXJM9d92jm'
        escopo.vincular_recorrencia.return_value = {'estado_pagamento': 'aguardando'}
        env = dict(GEREIGREJA_STRIPE_HOMOLOGACAO='SOMENTE_TEST_MODE',
            GEREIGREJA_P313_RUN_ID='2b6ec7637706', GEREIGREJA_P313_CLUSTER_ID='7715242240236219104')
        from contextlib import ExitStack
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, env))
            os.environ.pop('DJANGO_SETTINGS_MODULE', None)
            stack.enter_context(patch.dict(sys.modules, {'django': fake_django, 'django.conf': fake_conf}))
            stack.enter_context(patch.object(modulo, 'EscopoEnsaio', return_value=escopo))
            for name in ('impedir_arquivo_env', 'impedir_dotenv'):
                stack.enter_context(patch('core.postgresql_homologacao.' + name))
            for name in ('instalar_guarda_rede', 'validar_banco', 'instalar_logs_sanitizados'):
                stack.enter_context(patch('core.stripe_homologacao.' + name))
            listener = stack.enter_context(patch('django.core.management.call_command', side_effect=AssertionError('Listener proibido')))
            stack.enter_context(patch.object(TransporteTeste, 'confirmar_conta'))
            stack.enter_context(patch.object(TransporteTeste, 'request', return_value=('{}', 200, {})))
            stack.enter_context(patch('sys.stdin.isatty', return_value=not b2))
            prompt = stack.enter_context(patch('getpass.getpass', return_value='sk_test_ficticia'))
            if b2:
                from io import StringIO
                stack.enter_context(patch('sys.stdin', StringIO('sk_test_ficticia\nC4_B2_CONTINUAR\n')))
            stack.enter_context(patch.object(homologar_stripe, 'reservar_claim'))
            execucao = 'b2d2ec763706' if b2 else 'b1d2ec763706'
            result = homologar_stripe.main(['--modo','recorrente','--conta','acct_1RgbCBAnZfni1bcX',
                '--ministerio-id','1','--plano-id','2','--price-id',escopo.price_id,
                '--autorizar-rede','CONECTAR_SOMENTE_STRIPE_TEST_MODE','--execucao',execucao,
                '--autorizar-recorrencia','EXECUTAR_RECORRENCIA_2b6ec7637706_' + execucao,'--vincular-inicial']
                + (['--chave-pipe-b2'] if b2 else []))
            self.assertEqual(result, 0)
            if b2: prompt.assert_not_called()
            else: prompt.assert_called_once()
            escopo.vincular_recorrencia.assert_called_once()
            listener.assert_not_called()

    def test_vinculacao_termina_sem_listener_e_sem_pedir_segredo_de_webhook(self):
        self._vinculacao_mockada()

    def test_b2_nao_reabre_prompt_e_nao_exige_tty_do_filho(self):
        self._vinculacao_mockada(b2=True)

    def test_vinculacao_e_recepcao_exigem_identidade_e_execucoes_distintas(self):
        from homologar_stripe import validar_modo
        env = {'GEREIGREJA_P313_RUN_ID': '2b6ec7637706',
               'GEREIGREJA_P313_CLUSTER_ID': '7715242240236219104'}
        for binding, execution in ((True, 'b1d2ec763706'), (False, 'e1d2ec763706')):
            args = SimpleNamespace(modo='recorrente', conta='acct_1RgbCBAnZfni1bcX',
                ministerio_id=1, plano_id=2, price_id='price_1UhxGQAnZfni1bcXJM9d92jm',
                execucao=execution, vincular_inicial=binding, receber_inicial=not binding,
                autorizar_recorrencia='EXECUTAR_RECORRENCIA_2b6ec7637706_' + execution)
            validar_modo(args, env)
            for field, value in (('ministerio_id', 2), ('plano_id', 1), ('execucao', '000000000000')):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    validar_modo(SimpleNamespace(**(vars(args) | {field: value})), env)
            with self.assertRaises(ValueError):
                validar_modo(args, env | {'GEREIGREJA_P313_CLUSTER_ID': '7714408141576184216'})

    def argumentos(self, **campos):
        return SimpleNamespace(modo='recorrente', execucao='abcdef123456',
            autorizar_recorrencia='EXECUTAR_RECORRENCIA_b123456789ab_abcdef123456',
            conta='acct_1RgbCBAnZfni1bcX', **campos)

    def test_modo_recorrente_exige_autorizacao_especifica(self):
        from homologar_stripe import validar_modo
        env = {'GEREIGREJA_P313_RUN_ID': 'b123456789ab'}
        args = self.argumentos()
        validar_modo(args, env)
        for campo, valor in (('autorizar_recorrencia', None), ('execucao', None),
                ('conta', 'acct_outra')):
            with self.subTest(campo=campo):
                alterado = SimpleNamespace(**(vars(args) | {campo: valor}))
                with self.assertRaises(ValueError):
                    validar_modo(alterado, env)
        with self.assertRaises(ValueError):
            validar_modo(args, {'GEREIGREJA_P313_RUN_ID': 'a63388b04844'})

    def test_modo_inicial_preservado_sem_flags_recorrentes(self):
        from homologar_stripe import validar_modo
        args = SimpleNamespace(modo='inicial', execucao=None, autorizar_recorrencia=None)
        validar_modo(args, {})
        args.execucao = 'abcdef123456'
        with self.assertRaises(ValueError):
            validar_modo(args, {})

    def test_claim_recorrente_exclusiva_preserva_antecedentes(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from homologar_stripe import reservar_claim
        with TemporaryDirectory() as pasta:
            root = Path(pasta)
            anterior = root / 'stripe.claim'
            anterior.write_text('antecedente descartavel', encoding='ascii')
            evidencia = root / 'evidencia.json'
            evidencia.write_text('{}', encoding='ascii')
            reservar_claim(root, 'recorrente', 'abcdef123456')
            claim = root / 'stripe-recorrente-abcdef123456.claim'
            conteudo = claim.read_bytes()
            with self.assertRaises(FileExistsError):
                reservar_claim(root, 'recorrente', 'abcdef123456')
            self.assertEqual(claim.read_bytes(), conteudo)
            self.assertEqual(anterior.read_text(encoding='ascii'), 'antecedente descartavel')
            self.assertEqual(evidencia.read_text(encoding='ascii'), '{}')


class CredenciaisStripeTests(unittest.TestCase):
    def test_live_ausente_ou_invalida_falha_antes_do_transporte(self):
        from core.stripe_homologacao import ConfiguracaoTeste, HomologacaoRecusada
        with patch('socket.socket', side_effect=AssertionError('Rede proibida')) as rede:
            for chave in ('', 'sk_live_ficticia', 'rk_live_ficticia', 'qualquer', 'sk_test_'):
                with self.subTest(chave=chave), self.assertRaises(HomologacaoRecusada):
                    ConfiguracaoTeste(chave, 'whsec_ficticio', 'acct_autorizada')
            rede.assert_not_called()

    def test_segredo_webhook_e_conta_sao_obrigatorios(self):
        from core.stripe_homologacao import ConfiguracaoTeste, HomologacaoRecusada
        for segredo, conta in [('', 'acct_autorizada'), ('whsec_ficticio', ''),
                                ('whsec_ficticio', 'outra'), ('invalido', 'acct_autorizada')]:
            with self.assertRaises(HomologacaoRecusada):
                ConfiguracaoTeste('sk_test_ficticia', segredo, conta)


class TransporteStripeTests(unittest.TestCase):
    def setUp(self):
        from core.stripe_homologacao import ConfiguracaoTeste, TransporteTeste
        self.rede = self.enterContext(patch('socket.socket', side_effect=AssertionError('Rede proibida')))
        self.addCleanup(self.rede.assert_not_called)
        self.envio = Mock(return_value=(b'{"id":"acct_autorizada","object":"account"}', 200,
                                      {'stripe-version': '2025-06-30.basil'}))
        self.config = ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada')
        self.cliente = TransporteTeste(self.config, self.envio)
        self.headers = {'Authorization': 'Bearer sk_test_ficticia', 'Stripe-Version': '2025-06-30.basil'}

    def test_offline_padrao_e_falta_de_atestacao_impedem_operacao(self):
        from core.stripe_homologacao import HomologacaoRecusada
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.confirmar_conta()
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.request('post', 'https://api.stripe.com/v1/customers', self.headers, '{}')
        self.envio.assert_not_called()

    def test_conta_divergente_e_versao_divergente_nao_habilitam_financeiro(self):
        from core.stripe_homologacao import HomologacaoRecusada
        for corpo, versao in ((b'{"id":"acct_outra","object":"account"}', '2025-06-30.basil'),
                             (b'{"id":"acct_autorizada","object":"account"}', '2024-06-20')):
            self.envio.return_value = (corpo, 200, {'stripe-version': versao})
            with self.assertRaises(HomologacaoRecusada):
                self.cliente.confirmar_conta(autorizacao='acct_autorizada')
            with self.assertRaises(HomologacaoRecusada):
                self.cliente.request('post', 'https://api.stripe.com/v1/customers', self.headers, '{}')

    def test_chave_conta_versao_destino_e_live_sao_rechecados_por_operacao(self):
        from core.stripe_homologacao import HomologacaoRecusada
        self.cliente.confirmar_conta(autorizacao='acct_autorizada')
        for headers, url in ((self.headers | {'Authorization': 'Bearer sk_live_ficticia'}, 'https://api.stripe.com/v1/customers'),
                             (self.headers | {'Stripe-Account': 'acct_outra'}, 'https://api.stripe.com/v1/customers'),
                             (self.headers | {'Stripe-Version': 'errada'}, 'https://api.stripe.com/v1/customers'),
                             (self.headers, 'https://example.invalid/v1/customers')):
            self.envio.reset_mock()
            with self.assertRaises(HomologacaoRecusada):
                self.cliente.request('post', url, headers, '{}')
            self.envio.assert_not_called()
        self.envio.return_value = (b'{"id":"cus_ficticio","object":"customer","livemode":true}', 200, {})
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.request('post', 'https://api.stripe.com/v1/customers', self.headers, '{}')
        self.assertFalse(self.cliente.confirmada)

    def test_sdk_utiliza_mesma_barreira_sem_http_real(self):
        import stripe
        self.cliente.confirmar_conta(autorizacao='acct_autorizada')
        self.envio.return_value = (b'{"id":"cus_ficticio","object":"customer","livemode":false}', 200, {})
        cliente = stripe.StripeClient('sk_test_ficticia', http_client=self.cliente,
                                      stripe_version='2025-06-30.basil')
        self.assertEqual(cliente.customers.create(params={'metadata': {'sintetico': 'sim'}}).id, 'cus_ficticio')

    def test_escrita_do_ensaio_persiste_correlacao_antes_do_http(self):
        self.cliente.confirmar_conta(autorizacao='acct_autorizada')
        ensaio = Mock()
        self.cliente.ensaio = ensaio
        def enviar(*args):
            ensaio.preparar_envio.assert_called_once()
            return b'{"id":"cus_ficticio","object":"customer","livemode":false}', 200, {}
        self.envio.side_effect = enviar
        self.cliente.request('post', 'https://api.stripe.com/v1/customers', self.headers, '{}')
        ensaio.preparar_envio.assert_called_once_with('post', '/v1/customers', self.headers, '{}')

    def test_sdk_nao_pode_ignorar_barreira_com_chave_live_ou_troca_de_plano(self):
        import stripe
        from core.stripe_homologacao import HomologacaoRecusada
        self.cliente.confirmar_conta(autorizacao='acct_autorizada')
        self.envio.reset_mock()
        cliente = stripe.StripeClient('sk_live_ficticia', http_client=self.cliente,
                                      stripe_version='2025-06-30.basil')
        with self.assertRaises(HomologacaoRecusada):
            cliente.customers.create(params={})
        cliente = stripe.StripeClient('sk_test_ficticia', http_client=self.cliente,
                                      stripe_version='2025-06-30.basil')
        with self.assertRaises(HomologacaoRecusada):
            cliente.subscriptions.update('sub_ficticia', params={'items': []})
        self.envio.assert_not_called()

    def test_erro_do_transporte_nao_revela_segredo(self):
        import stripe
        self.envio.side_effect = TimeoutError('Authorization: Bearer sk_test_ficticia whsec_ficticio')
        with self.assertRaises(stripe.error.APIConnectionError) as erro:
            self.cliente.confirmar_conta(autorizacao='acct_autorizada')
        self.assertNotIn('sk_test_', str(erro.exception))
        self.assertNotIn('whsec_', repr(self.config))

    def test_timeout_preserva_semantica_transitoria_e_conta_ja_atestada(self):
        import stripe
        self.cliente.confirmar_conta(autorizacao='acct_autorizada')
        self.envio.side_effect = TimeoutError('Timeout sintético')
        with self.assertRaises(stripe.error.APIConnectionError):
            self.cliente.request('post', 'https://api.stripe.com/v1/customers', self.headers, '{}')
        self.assertTrue(self.cliente.confirmada)


class WebhookIsoladoTests(unittest.TestCase):
    def setUp(self):
        from core.stripe_homologacao import ConfiguracaoTeste
        self.config = ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada')
        self.evento = {'id': 'evt_ficticio', 'object': 'event', 'livemode': False,
                       'api_version': '2025-06-30.basil', 'type': 'invoice.paid',
                       'data': {'object': {'id': 'in_ficticia', 'object': 'invoice', 'livemode': False}}}
        self.rede = self.enterContext(patch('socket.socket', side_effect=AssertionError('Rede proibida')))
        self.addCleanup(self.rede.assert_not_called)

    def requisicao(self, evento=None):
        corpo = json.dumps(evento or self.evento).encode()
        t = str(int(time.time()))
        assinatura = hmac.new(b'whsec_ficticio', t.encode() + b'.' + corpo, hashlib.sha256).hexdigest()
        return SimpleNamespace(body=corpo, META={'HTTP_STRIPE_SIGNATURE': f't={t},v1={assinatura}'})

    def test_live_versao_conta_e_assinatura_invalida_nao_alcancam_mutacao(self):
        from core.stripe_homologacao import HomologacaoRecusada, validar_webhook
        mutacao = Mock()
        casos = [self.evento | {'livemode': True}, self.evento | {'account': 'acct_outra'},
                 self.evento | {'api_version': 'outra'}, self.evento | {'livemode': None}]
        for evento in casos:
            req = self.requisicao(evento)
            with self.assertRaises(HomologacaoRecusada):
                validar_webhook(req.body, req.META['HTTP_STRIPE_SIGNATURE'], self.config)
                mutacao()
        req = self.requisicao()
        with self.assertRaises(HomologacaoRecusada):
            validar_webhook(req.body + b' ', req.META['HTTP_STRIPE_SIGNATURE'], self.config)
            mutacao()
        mutacao.assert_not_called()

    def test_valido_preserva_corpo_bruto_e_e_aceito_somente_no_contexto(self):
        from core.stripe_homologacao import WebhookHomologacaoMiddleware
        req = self.requisicao()
        req.path = '/configuracao/stripe-webhook/'
        contexto = Mock()
        contexto.config = self.config
        mutacao = Mock(return_value='aceito')
        middleware = WebhookHomologacaoMiddleware(mutacao, contexto=contexto)
        self.assertEqual(middleware(req), 'aceito')
        mutacao.assert_called_once_with(req)
        contexto.validar.assert_called_once()
        mutacao.reset_mock()
        contexto.validar.side_effect = RuntimeError('Fora do ensaio')
        self.assertEqual(middleware(req).status_code, 403)
        mutacao.assert_not_called()

    def test_sem_contexto_nao_chama_handler(self):
        from core.stripe_homologacao import WebhookHomologacaoMiddleware
        req = self.requisicao()
        req.path = '/configuracao/stripe-webhook/'
        mutacao = Mock()
        with patch('core.stripe_homologacao._contexto_runtime', None):
            self.assertEqual(WebhookHomologacaoMiddleware(mutacao)(req).status_code, 403)
        mutacao.assert_not_called()

    def test_resumo_assinado_mostra_versao_sem_expor_payload_ou_presumir_ausente(self):
        from core.stripe_homologacao import resumir_evento_assinado, HomologacaoRecusada
        evento = self.evento | {'data': {'object': {'email': 'nao-expor@example.invalid',
                                                   'metadata': {'segredo': 'nao-expor'}}}}
        for versao in ('2025-06-30.basil', '2026-01-01.clover', None):
            req = self.requisicao(evento | {'api_version': versao})
            resumo = resumir_evento_assinado(req.body, req.META['HTTP_STRIPE_SIGNATURE'], self.config)
            self.assertEqual(resumo, {'evento_id': 'evt_ficticio', 'tipo': 'invoice.paid',
                                     'api_version': versao, 'livemode': False})
            self.assertNotIn('nao-expor', json.dumps(resumo))
        req = self.requisicao()
        with self.assertRaises(HomologacaoRecusada):
            resumir_evento_assinado(req.body, 't=1,v1=invalida', self.config)

    def test_evento_assinado_de_outra_conta_nao_e_aceito(self):
        from core.stripe_homologacao import ContextoTeste, TransporteTeste, HomologacaoRecusada
        envio = Mock(return_value=(b'{"id":"acct_autorizada","object":"account"}', 200,
                                   {'stripe-version': '2025-06-30.basil'}))
        transporte = TransporteTeste(self.config, envio)
        transporte.confirmar_conta(autorizacao='acct_autorizada')
        contexto = ContextoTeste(self.config, transporte)
        envio.return_value = (b'{"error":{"message":"Evento inexistente nesta conta"}}', 404, {})
        with self.assertRaises(HomologacaoRecusada):
            contexto.validar_origem(self.evento)
        envio.return_value = (json.dumps(self.evento).encode(), 200, {})
        contexto.validar_origem(self.evento)
        self.assertEqual(envio.call_args.args[1], 'https://api.stripe.com/v1/events/evt_ficticio')


class IsolamentoConfiguracaoTests(unittest.TestCase):
    def test_runtime_sem_conta_confirmada_ou_fora_da_homologacao_e_recusado(self):
        import stripe
        from core.stripe_homologacao import ConfiguracaoTeste, TransporteTeste, ContextoTeste, HomologacaoRecusada
        config = ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada')
        transporte = TransporteTeste(config, Mock())
        falso = SimpleNamespace(STRIPE_HOMOLOGACAO=True)
        with patch('django.conf.settings', falso):
            with self.assertRaises(HomologacaoRecusada):
                ContextoTeste(config, transporte).validar()
        self.assertFalse(transporte.confirmada)

    def test_banco_persistente_remoto_alias_ou_backend_sem_guarda_sao_recusados(self):
        from core.postgresql_homologacao import preparar_alvo, banco_descartavel
        from core.stripe_homologacao import validar_banco, HomologacaoRecusada
        alvo = preparar_alvo({'GEREIGREJA_P313_CONFIRMAR': 'AUTORIZO_CLUSTER_DESCARTAVEL_P313',
            'GEREIGREJA_P313_RUN_ID': '012345abcdef', 'GEREIGREJA_P313_CLUSTER_ID': '1234567890123456789'})
        banco = banco_descartavel(alvo)
        banco['NAME'] = alvo['test']
        validar_banco({'default': banco}, alvo)
        for campo, valor in [('HOST', 'example.invalid'), ('NAME', 'clientes'),
                              ('NAME', alvo['admin']), ('ENGINE', 'django.db.backends.postgresql'),
                              ('ENGINE', 'django.db.backends.sqlite3')]:
            with self.subTest(campo=campo), self.assertRaises(HomologacaoRecusada):
                validar_banco({'default': banco | {campo: valor}}, alvo)
        with self.assertRaises(HomologacaoRecusada):
            validar_banco({'default': banco, 'outro': banco}, alvo)

    def test_logs_nao_revelam_credenciais_headers_ou_excecoes(self):
        import io
        import logging
        from core.stripe_homologacao import ConfiguracaoTeste, instalar_logs_sanitizados
        original = logging.getLogRecordFactory()
        self.addCleanup(logging.setLogRecordFactory, original)
        instalar_logs_sanitizados(ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada'))
        stream = io.StringIO()
        logger = logging.getLogger('p315.prova')
        handler = logging.StreamHandler(stream)
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        logger.warning('Authorization: Bearer %s', 'sk_test_ficticia')
        try:
            raise RuntimeError('whsec_ficticio sk_live_outra')
        except RuntimeError:
            logger.exception('falha %s', 'whsec_ficticio')
        saida = stream.getvalue()
        self.assertNotIn('sk_test_', saida)
        self.assertNotIn('sk_live_', saida)
        self.assertNotIn('whsec_', saida)
        self.assertNotIn('Authorization', saida)

    def test_debug_do_sdk_nao_pode_contornar_sanitizacao_por_stderr(self):
        import io
        import logging
        import contextlib
        import stripe
        from stripe import _util
        from core.stripe_homologacao import ConfiguracaoTeste, instalar_logs_sanitizados
        anterior = logging.getLogRecordFactory()
        self.addCleanup(logging.setLogRecordFactory, anterior)
        stream = io.StringIO()
        with patch.object(stripe, 'log', 'debug'), patch.object(_util, 'STRIPE_LOG', 'debug'):
            instalar_logs_sanitizados(ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_autorizada'))
            with contextlib.redirect_stderr(stream):
                _util.log_debug('Authorization: Bearer sk_test_ficticia')
        self.assertEqual(stream.getvalue(), '')


class LancadorOfflineTests(unittest.TestCase):
    def executar(self, codigo):
        import subprocess
        import sys
        r = subprocess.run([sys.executable, '-B', '-c', codigo], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def test_recorrencia_sem_autorizacao_para_antes_de_django_prompt_e_rede(self):
        self.executar('''
import os, sys, socket, getpass
from unittest.mock import patch
import homologar_stripe
os.environ['GEREIGREJA_STRIPE_HOMOLOGACAO']='SOMENTE_TEST_MODE'
os.environ['GEREIGREJA_P313_RUN_ID']='b123456789ab'
with patch.object(socket,'socket',side_effect=AssertionError('Rede proibida')) as rede, patch.object(getpass,'getpass') as prompt:
 try:
  homologar_stripe.main(['--conta','acct_1RgbCBAnZfni1bcX','--ministerio-id','1',
   '--plano-id','1','--price-id','price_ficticio','--modo','recorrente',
   '--autorizar-rede','CONECTAR_SOMENTE_STRIPE_TEST_MODE'])
 except SystemExit as exc:
  assert exc.code==2
 else:
  raise AssertionError('Recorrencia aberta sem autorizacao')
 assert 'django' not in sys.modules
 rede.assert_not_called(); prompt.assert_not_called()
''')

    def test_settings_fechados_antes_de_settings_comuns_sem_sql_ou_rede(self):
        self.executar('''
import os,socket
from unittest.mock import patch
os.environ.pop('GEREIGREJA_STRIPE_HOMOLOGACAO',None)
with patch.object(socket,'socket',side_effect=AssertionError('Rede proibida')) as rede:
 try:
  import core.settings_stripe_homologacao
 except RuntimeError:
  pass
 else:
  raise AssertionError('Settings abertos sem autorizacao')
 rede.assert_not_called()
''')

    def test_settings_autorizados_so_apontam_ao_banco_descartavel_sem_conectar(self):
        self.executar('''
import os,sys
from unittest.mock import patch
os.environ.update(GEREIGREJA_STRIPE_HOMOLOGACAO='SOMENTE_TEST_MODE',
 GEREIGREJA_P313_CONFIRMAR='AUTORIZO_CLUSTER_DESCARTAVEL_P313',
 GEREIGREJA_P313_RUN_ID='012345abcdef',GEREIGREJA_P313_CLUSTER_ID='1234567890123456789')
assert not any(k.startswith('PG') or k=='DATABASE_URL' for k in os.environ)
def negar(evento,args):
 if evento in ('socket.connect','socket.getaddrinfo'):
  raise AssertionError('Rede proibida')
sys.addaudithook(negar)
from django.db.backends.base.base import BaseDatabaseWrapper
with patch.object(BaseDatabaseWrapper,'ensure_connection',side_effect=AssertionError('SQL proibido')) as sql:
 from core import settings_stripe_homologacao as s
 assert s.DATABASES['default']['ENGINE']=='core.postgresql_homologacao_backend'
 assert s.DATABASES['default']['NAME']=='p313_012345abcdef_test'
 assert set(s.DATABASES)=={'default'} and s.DEBUG is False
 assert s.STRIPE_SECRET_KEY=='' and s.STRIPE_WEBHOOK_SECRET==''
 assert s.MIDDLEWARE[0]=='core.stripe_homologacao.WebhookHomologacaoMiddleware'
 sql.assert_not_called()
''')

    def test_lancador_sem_optin_nao_pede_credenciais_nem_abre_rede(self):
        self.executar('''
import os,socket,getpass
from unittest.mock import patch
import homologar_stripe
os.environ.pop('GEREIGREJA_STRIPE_HOMOLOGACAO',None)
with patch.object(socket,'socket',side_effect=AssertionError('Rede proibida')) as rede, patch.object(getpass,'getpass') as prompt:
 try:
  homologar_stripe.main(['--conta','acct_autorizada','--ministerio-id','1','--plano-id','1',
   '--price-id','price_ficticio','--autorizar-rede','CONECTAR_SOMENTE_STRIPE_TEST_MODE'])
 except SystemExit as exc:
  assert exc.code==2
 else:
  raise AssertionError('Lancador aberto sem optin')
 rede.assert_not_called(); prompt.assert_not_called()
''')

    def test_guarda_recusa_socket_externo_sqlite_nao_e_usado(self):
        self.executar('''
import sys
from core.stripe_homologacao import instalar_guarda_rede,HomologacaoRecusada
instalar_guarda_rede()
for destino in [('example.invalid',443),('127.0.0.1',5432),('127.0.0.1',80)]:
 try:
  sys.audit('socket.connect',None,destino)
 except HomologacaoRecusada:
  pass
 else:
  raise AssertionError('Destino nao autorizado')
''')
