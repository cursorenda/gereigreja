"""P3.15D.6A: catálogo restrito, sem Stripe ou PostgreSQL reais."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from core.stripe_homologacao import ConfiguracaoTeste, TransporteTeste, HomologacaoRecusada


class ProvisionamentoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch('tempfile.gettempdir', return_value=self.tmp))
        self.rede = self.enterContext(patch('socket.socket', side_effect=AssertionError('HTTP real proibido')))
        self.addCleanup(self.rede.assert_not_called)
        self.root = Path(self.tmp) / 'gereigreja-p313-a63388b04844'
        self.root.mkdir()
        from core.stripe_provisionamento import CatalogoProvisionamento
        self.catalogo = CatalogoProvisionamento(self.root)
        self.config = ConfiguracaoTeste('sk_test_ficticia', 'whsec_ficticio', 'acct_1RgbCBAnZfni1bcX')
        self.enviar = Mock(return_value=(b'{"object":"account","id":"acct_1RgbCBAnZfni1bcX"}', 200,
                                        {'Stripe-Version': '2025-06-30.basil'}))
        self.cliente = TransporteTeste(self.config, self.enviar, provisionamento=self.catalogo)
        self.cliente.confirmar_conta(autorizacao=self.config.conta)
        self.headers = {'Authorization': 'Bearer sk_test_ficticia', 'Stripe-Version': '2025-06-30.basil'}
        self.enviar.reset_mock()

    def objeto(self, tipo):
        if tipo == 'product':
            return {'id': 'prod_sintetico', 'object': 'product', 'livemode': False,
                    'active': True, **self.catalogo.parametros('product')}
        return {'id': 'price_sintetico', 'object': 'price', 'livemode': False, 'active': True,
                'type': 'recurring', **self.catalogo.parametros('price')}

    def criar(self, tipo):
        self.enviar.return_value = (json.dumps(self.objeto(tipo)), 200, {})
        return self.cliente.request('post', 'https://api.stripe.com/v1/' + tipo + 's',
            self.headers | {'Idempotency-Key': self.catalogo.chave(tipo)}, self.catalogo.parametros(tipo))

    def recusar(self, method, path, params=None, headers=None):
        if not self.cliente.confirmada:
            self.enviar.return_value = (b'{"object":"account","id":"acct_1RgbCBAnZfni1bcX"}',200,
                                       {'Stripe-Version':'2025-06-30.basil'})
            self.cliente.confirmar_conta(autorizacao=self.config.conta)
        self.enviar.reset_mock()
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.request(method, 'https://api.stripe.com' + path, headers or self.headers, params)
        self.enviar.assert_not_called()

    def test_product_exato_somente_no_contexto_atestado(self):
        self.criar('product')
        self.assertEqual(self.catalogo.identificador('product'), 'prod_sintetico')
        outro = TransporteTeste(self.config, self.enviar)
        self.enviar.reset_mock()
        with self.assertRaises(HomologacaoRecusada):
            outro.request('post', 'https://api.stripe.com/v1/products', self.headers, self.catalogo.parametros('product'))
        self.enviar.assert_not_called()

    def test_nome_run_e_chave_divergentes_recusados(self):
        params = self.catalogo.parametros('product')
        for divergente in (params | {'name': 'Outro'}, params | {'metadata': {'run_id': 'outro'}}):
            self.recusar('post', '/v1/products', divergente,
                         self.headers | {'Idempotency-Key': self.catalogo.chave('product')})
        self.recusar('post', '/v1/products', params, self.headers | {'Idempotency-Key': 'outra'})

    def test_price_exato_e_consulta_somente_objetos_proprios(self):
        self.criar('product'); self.criar('price')
        for tipo in ('product', 'price'):
            self.enviar.return_value = (json.dumps(self.objeto(tipo)), 200, {})
            self.cliente.request('get', 'https://api.stripe.com/v1/' + tipo + 's/' + self.catalogo.identificador(tipo), self.headers)
        self.recusar('get', '/v1/products/prod_outro')
        self.recusar('get', '/v1/prices/price_outro')
        self.recusar('get', '/v1/prices')

    def test_price_moeda_valor_recorrencia_product_e_campos_extras_recusados(self):
        self.criar('product')
        params = self.catalogo.parametros('price')
        for mod in ({'currency': 'usd'}, {'unit_amount': 999}, {'product': 'prod_outro'},
                    {'recurring': {'interval': 'year'}}, {'billing_scheme': 'tiered'}, {'tax_behavior': 'inclusive'}):
            self.recusar('post', '/v1/prices', params | mod,
                         self.headers | {'Idempotency-Key': self.catalogo.chave('price')})

    def test_customer_checkout_subscription_invoice_edicao_e_exclusao_bloqueados(self):
        for method, path in [('post', '/v1/customers'), ('post', '/v1/checkout/sessions'),
                ('get', '/v1/subscriptions'), ('get', '/v1/invoices'), ('get', '/v1/events/evt_outro'),
                ('delete', '/v1/products/prod_sintetico'), ('post', '/v1/products/prod_sintetico'),
                ('get', '/v1/products?limit=1')]:
            self.recusar(method, path, {})

    def test_timeout_retomada_mesma_chave_sem_recriar_apos_confirmacao(self):
        import stripe
        self.enviar.side_effect = TimeoutError('resposta perdida')
        with self.assertRaises(stripe.APIConnectionError):
            self.criar('product')
        primeira = self.enviar.call_args
        from core.stripe_provisionamento import CatalogoProvisionamento
        self.catalogo = CatalogoProvisionamento(self.root)
        self.cliente = TransporteTeste(self.config, self.enviar, provisionamento=self.catalogo)
        self.enviar.side_effect = None
        self.enviar.return_value = (b'{"object":"account","id":"acct_1RgbCBAnZfni1bcX"}', 200,
                                   {'Stripe-Version':'2025-06-30.basil'})
        self.cliente.confirmar_conta(autorizacao=self.config.conta)
        self.criar('product')
        self.assertEqual(self.enviar.call_args, primeira)
        self.enviar.reset_mock()
        self.criar('product')
        self.enviar.assert_not_called()
        self.assertNotIn('sk_test_', (self.root/'catalogo-stripe.json').read_text(encoding='utf-8'))

    def test_resposta_perdida_fora_da_janela_nao_reenvia_post(self):
        import stripe
        self.enviar.side_effect = TimeoutError()
        with self.assertRaises(stripe.APIConnectionError): self.criar('product')
        self.enviar.reset_mock()
        with patch('core.stripe_provisionamento.time.time', return_value=9999999999):
            with self.assertRaises(HomologacaoRecusada): self.criar('product')
        self.enviar.assert_not_called()

    def test_live_conta_api_e_objeto_incompatíveis_recusados(self):
        for config in (ConfiguracaoTeste('sk_test_ficticia','whsec_ficticio','acct_outra'),):
            with self.assertRaises(HomologacaoRecusada):
                TransporteTeste(config, self.enviar, provisionamento=self.catalogo)
        self.recusar('post','/v1/products',self.catalogo.parametros('product'),
                     self.headers | {'Authorization':'Bearer sk_live_ficticia'})
        self.recusar('post','/v1/products',self.catalogo.parametros('product'),
                     self.headers | {'Stripe-Version':'2024-06-20'})
        self.enviar.return_value = (json.dumps(self.objeto('product') | {'livemode': True}),200,{})
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.request('post','https://api.stripe.com/v1/products',
                self.headers | {'Idempotency-Key':self.catalogo.chave('product')},self.catalogo.parametros('product'))
        self.assertFalse(self.cliente.confirmada)
        self.assertIsNone(self.catalogo.identificador('product'))

    def test_journal_corrompido_lock_ou_contexto_divergente_falham_fechados(self):
        from core.stripe_provisionamento import CatalogoProvisionamento
        (self.root/'catalogo-stripe.lock').touch()
        self.recusar('post','/v1/products',self.catalogo.parametros('product'),
                     self.headers | {'Idempotency-Key':self.catalogo.chave('product')})
        (self.root/'catalogo-stripe.lock').unlink()
        (self.root/'catalogo-stripe.json').write_text('{}')
        with self.assertRaises(HomologacaoRecusada): CatalogoProvisionamento(self.root)

    def test_journal_ausente_apos_inicializacao_nao_e_recriado(self):
        from core.stripe_provisionamento import CatalogoProvisionamento
        (self.root/'catalogo-stripe.json').unlink()
        with self.assertRaises(HomologacaoRecusada): CatalogoProvisionamento(self.root)
        self.enviar.assert_not_called()

    def test_falha_persistencia_antes_do_post_nao_chama_transporte(self):
        with patch('core.stripe_provisionamento.os.replace', side_effect=OSError('falha de disco')):
            with self.assertRaises(OSError): self.criar('product')
        self.enviar.assert_not_called()

    def test_recurring_com_campos_opcionais_nulos_e_aceito_sem_trial(self):
        self.criar('product')
        obj = self.objeto('price')
        obj['recurring'].update(meter=None, trial_period_days=None)
        self.enviar.return_value = (json.dumps(obj),200,{})
        self.cliente.request('post','https://api.stripe.com/v1/prices',
            self.headers | {'Idempotency-Key':self.catalogo.chave('price')},self.catalogo.parametros('price'))
        self.assertEqual(self.catalogo.identificador('price'),'price_sintetico')

    def test_consulta_resposta_com_product_divergente_e_contextos_concorrentes_recusados(self):
        self.criar('product'); self.criar('price')
        self.enviar.return_value = (json.dumps(self.objeto('price') | {'product':'prod_outro'}),200,{})
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.request('get','https://api.stripe.com/v1/prices/price_sintetico',self.headers)
        self.enviar.reset_mock()
        (self.root/'catalogo-stripe.lock').touch()
        from core.stripe_provisionamento import CatalogoProvisionamento
        with self.assertRaises(HomologacaoRecusada): CatalogoProvisionamento(self.root)
        self.enviar.assert_not_called()

    def test_journal_ja_persistido_antes_do_http_e_parametros_sdk_iguais(self):
        from urllib.parse import urlencode
        params = self.catalogo.parametros('product')
        def enviar(*args):
            salvo=json.loads((self.root/'catalogo-stripe.json').read_text(encoding='utf-8'))['operacoes']['product']
            self.assertEqual(salvo['estado'],'pendente')
            self.assertEqual(salvo['chave'],self.catalogo.chave('product'))
            self.assertEqual(salvo['parametros'],params)
            self.assertIsInstance(salvo['primeiro_envio'],(int,float))
            return json.dumps(self.objeto('product')),200,{}
        self.enviar.side_effect=enviar
        self.cliente.request('post','https://api.stripe.com/v1/products',
            self.headers | {'Idempotency-Key':self.catalogo.chave('product')},
            urlencode({'name':params['name'],'metadata[run_id]':params['metadata']['run_id']}))
        self.assertEqual(self.catalogo.identificador('product'),'prod_sintetico')

    def test_resposta_incompativel_nao_libera_outra_criacao(self):
        self.enviar.return_value=(json.dumps(self.objeto('product') | {'name':'outro'}),200,{})
        with self.assertRaises(HomologacaoRecusada):
            self.cliente.request('post','https://api.stripe.com/v1/products',
                self.headers | {'Idempotency-Key':self.catalogo.chave('product')},self.catalogo.parametros('product'))
        salvo=json.loads((self.root/'catalogo-stripe.json').read_text(encoding='utf-8'))
        self.assertEqual(salvo['operacoes']['product']['estado'],'excecao')
        self.enviar.reset_mock()
        self.recusar('post','/v1/products',self.catalogo.parametros('product'),
                     self.headers | {'Idempotency-Key':self.catalogo.chave('product')})


class PortasProvisionamentoTests(unittest.TestCase):
    def test_8000_ocupada_apenas_informa_no_provisionamento(self):
        from core.stripe_provisionamento import validar_preflight
        with patch('core.stripe_provisionamento.porta_livre', side_effect=lambda p:p!=8000):
            self.assertEqual(validar_preflight({}), {'55439_livre':True,'8000_livre':False})
            with self.assertRaises(HomologacaoRecusada):validar_preflight({},servidor=True)

    def test_55439_ocupada_bloqueia_e_settings_herdados_sao_recusados(self):
        from core.stripe_provisionamento import validar_preflight
        with patch('core.stripe_provisionamento.porta_livre',return_value=False):
            with self.assertRaises(HomologacaoRecusada):validar_preflight({})
        for name in ('DJANGO_SETTINGS_MODULE','PGHOST','DATABASE_URL','STRIPE_API_KEY','HTTPS_PROXY'):
            with self.assertRaises(HomologacaoRecusada):validar_preflight({name:'ficticio'})
