"""Barreiras opt-in do ensaio local; não importar nas regras de produção."""
from dataclasses import dataclass, field
import re
import json
import hmac
import logging
from urllib.parse import urlsplit
from contextvars import ContextVar

from stripe._http_client import HTTPClient

API_VERSION = '2025-06-30.basil'


class HomologacaoRecusada(RuntimeError):
    pass


class EventoForaEnsaio(HomologacaoRecusada):
    """Envelope válido, mas pertencente a outro contexto de teste."""


class CorrelacaoPendente(HomologacaoRecusada):
    """Vínculo do ensaio provado; handler ainda não consegue reconciliá-lo."""


@dataclass(frozen=True)
class ConfiguracaoTeste:
    chave: str = field(repr=False)
    segredo_webhook: str = field(repr=False)
    conta: str

    def __post_init__(self):
        if (not re.fullmatch(r'sk_test_[A-Za-z0-9]+', self.chave)
                or not re.fullmatch(r'whsec_[A-Za-z0-9]+', self.segredo_webhook)
                or not re.fullmatch(r'acct_[A-Za-z0-9]+', self.conta)):
            raise HomologacaoRecusada('Credenciais de teste ou conta autorizada inválidas.')


class TransporteTeste(HTTPClient):
    """Transporte SDK 12.3: fechado até atestação remota explícita da conta.

    O envio é injetado. Este módulo não cria cliente de rede nem lê credenciais.
    Streams/async não têm fallback; somente os endpoints do ensaio são aceitos.
    """
    name = 'gereigreja-test-mode'

    def __init__(self, config, enviar, *, provisionamento=None):
        super().__init__()
        if provisionamento is not None:
            from .stripe_provisionamento import CatalogoProvisionamento, CONTA
            if type(provisionamento) is not CatalogoProvisionamento or config.conta != CONTA:
                raise HomologacaoRecusada('Contexto ou conta de provisionamento divergente.')
        self.provisionamento = provisionamento
        self._config = config
        self._enviar = enviar
        self._confirmada = False

    @property
    def confirmada(self):
        return self._confirmada

    @property
    def config(self):
        return self._config

    def confirmar_conta(self, *, autorizacao=None):
        self._confirmada = False
        if autorizacao != self.config.conta:
            raise HomologacaoRecusada('Autorize explicitamente a consulta da conta de teste.')
        corpo, status, headers = self._enviar_seguro('get', 'https://api.stripe.com/v1/account', {
            'Authorization': 'Bearer ' + self.config.chave, 'Stripe-Version': API_VERSION}, None)
        dados = self._json(corpo)
        self._validar_modo(dados)
        versao = {k.lower(): v for k, v in headers.items()}.get('stripe-version')
        if (status != 200 or dados.get('object') != 'account' or dados.get('id') != self.config.conta
                or versao != API_VERSION):
            raise HomologacaoRecusada('Conta ou versão remota não confirmada. Operações bloqueadas.')
        self._confirmada = True

    def _enviar_seguro(self, method, url, headers, post_data):
        from requests.exceptions import RequestException
        from stripe import APIConnectionError
        try:
            return self._enviar(method, url, headers, post_data)
        except (TimeoutError, ConnectionError, RequestException, APIConnectionError):
            # Não converter timeout em erro comercial definitivo nem alterar a
            # intenção financeira. A primeira atestação ainda não foi concedida.
            raise APIConnectionError('Comunicação de teste indisponível; resultado remoto incerto.') from None
        except Exception:
            self._confirmada = False
            raise HomologacaoRecusada('Comunicação do ensaio falhou; revalidar identidade.') from None

    @staticmethod
    def _json(corpo):
        try:
            dados = json.loads(corpo)
            if not isinstance(dados, dict):
                raise ValueError
            return dados
        except (ValueError, TypeError):
            raise HomologacaoRecusada('Resposta de teste inválida.') from None

    def request(self, method, url, headers, post_data=None, **kwargs):
        h = {k.lower(): v for k, v in headers.items()}
        destino = urlsplit(url)
        escrita = method.lower() == 'post' and destino.path in {
            '/v1/customers', '/v1/checkout/sessions', '/v1/billing_portal/sessions'}
        leitura = method.lower() == 'get' and re.fullmatch(
            r'/v1/(customers|subscriptions|invoices|checkout/sessions|events|prices)(/[A-Za-z0-9_]+)?', destino.path)
        if (not self.confirmada or not hmac.compare_digest(str(h.get('authorization', '')),
                'Bearer ' + self.config.chave) or h.get('stripe-version') != API_VERSION
                or 'stripe-account' in h or 'stripe-context' in h
                or destino.scheme != 'https' or destino.netloc != 'api.stripe.com'
                or destino.fragment or not (self.provisionamento is not None or escrita or leitura)):
            raise HomologacaoRecusada('Requisição fora do contrato isolado de teste.')
        if self.provisionamento is not None:
            try:
                return self.provisionamento.executar(method, destino, h, post_data,
                    lambda: self._enviar_seguro(method, url, headers, post_data))
            except HomologacaoRecusada:
                self._confirmada = False
                raise
        if escrita and getattr(self, 'ensaio', None) is not None:
            self.ensaio.preparar_envio(method, destino.path, headers, post_data)
        resposta = self._enviar_seguro(method, url, headers, post_data)
        try:
            self._validar_modo(self._json(resposta[0]))
        except HomologacaoRecusada:
            self._confirmada = False
            raise
        return resposta

    @classmethod
    def _validar_modo(cls, dados):
        if isinstance(dados, dict):
            if ('livemode' in dados and dados['livemode'] is not False) or (
                    isinstance(dados.get('object'), str)
                    and dados.get('object') in {'customer', 'subscription', 'invoice', 'checkout.session',
                                            'billing_portal.session', 'payment_intent'}
                    and dados.get('livemode') is not False):
                raise HomologacaoRecusada('Objeto não comprovado como Test Mode.')
            for valor in dados.values():
                cls._validar_modo(valor)
        elif isinstance(dados, list):
            for valor in dados:
                cls._validar_modo(valor)


def validar_banco(databases, alvo):
    from .postgresql_homologacao import validar_parametros
    try:
        if set(databases) != {'default'}:
            raise ValueError
        db = databases['default']
        if db['ENGINE'] != 'core.postgresql_homologacao_backend' or db['NAME'] != alvo['test']:
            raise ValueError
        params = {'host': db['HOST'], 'port': db['PORT'], 'user': db['USER'],
                  'dbname': db['NAME'], **db['OPTIONS']}
        if db.get('PASSWORD'):
            raise ValueError
        validar_parametros(params, alvo)
    except (ValueError, KeyError, TypeError):
        raise HomologacaoRecusada('Banco fora do alvo descartável protegido.') from None


def validar_webhook(corpo, assinatura, config):
    import stripe
    try:
        evento = stripe.Webhook.construct_event(corpo, assinatura, config.segredo_webhook)
        if (evento.get('livemode') is not False or evento.get('api_version') != API_VERSION
                or evento.get('account') not in (None, config.conta)
                or evento.get('context') not in (None, config.conta)):
            raise ValueError
        TransporteTeste._validar_modo(evento)
        return evento
    except Exception:
        raise HomologacaoRecusada('Webhook fora do contrato de teste ou assinatura inválida.') from None


def resumir_evento_assinado(corpo, assinatura, config):
    """Inspeção local de versão após criptografia; não autoriza processamento."""
    import stripe
    try:
        evento = stripe.Webhook.construct_event(corpo, assinatura, config.segredo_webhook)
    except Exception:
        raise HomologacaoRecusada('Assinatura inválida; sem resumo do payload.') from None
    eid, tipo, versao = evento.get('id'), evento.get('type'), evento.get('api_version')
    return {
        'evento_id': eid if isinstance(eid, str) and re.fullmatch(r'evt_[A-Za-z0-9_]+', eid) else None,
        'tipo': tipo if isinstance(tipo, str) and re.fullmatch(r'[a-z][a-z0-9_.]+', tipo) else None,
        'api_version': versao if isinstance(versao, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:\.[a-z]+)?', versao) else None,
        'livemode': evento.get('livemode') if type(evento.get('livemode')) is bool else None,
    }


def instalar_logs_sanitizados(config):
    import stripe
    from stripe import _util
    # O SDK também imprime diretamente em stderr quando STRIPE_LOG é herdado.
    # Esse caminho não passa pelo logging.LogRecordFactory.
    stripe.log = None
    _util.STRIPE_LOG = None
    anterior = logging.getLogRecordFactory()

    def criar(*args, **kwargs):
        record = anterior(*args, **kwargs)
        texto = record.getMessage()
        if re.search(r'authorization|stripe-signature|api[_-]?key', texto, re.I):
            texto = '[Detalhes sensíveis omitidos]'
        for segredo in (config.chave, config.segredo_webhook):
            texto = texto.replace(segredo, '[omitido]')
        texto = re.sub(r'(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]+|whsec_[A-Za-z0-9]+', '[omitido]', texto)
        record.msg, record.args = texto, ()
        record.exc_info, record.exc_text, record.stack_info = None, None, None
        return record

    logging.setLogRecordFactory(criar)


@dataclass
class ContextoTeste:
    config: ConfiguracaoTeste
    transporte: TransporteTeste = field(repr=False)

    def validar(self):
        from django.conf import settings
        import stripe
        if (not getattr(settings, 'STRIPE_HOMOLOGACAO', False) or not self.transporte.confirmada
                or stripe.api_key != self.config.chave or stripe.default_http_client is not self.transporte
                or stripe.api_version != API_VERSION or settings.STRIPE_SECRET_KEY != self.config.chave
                or settings.STRIPE_WEBHOOK_SECRET != self.config.segredo_webhook):
            raise HomologacaoRecusada('Contexto de homologação não confirmado.')
        validar_banco(settings.DATABASES, settings.P313_ALVO)
        ensaio = getattr(self.transporte, 'ensaio', None)
        if ensaio is None or ensaio.run_id != settings.P313_ALVO['run'] or ensaio.conta != self.config.conta:
            raise HomologacaoRecusada('Escopo do ensaio ausente ou incompatível com o cluster/conta.')

    def validar_origem(self, evento):
        # Eventos diretos não possuem event.account. A consulta usa a mesma
        # chave/conta atestada e ocorre antes do handler e dos locks ministeriais.
        evento_id = evento.get('id')
        if not isinstance(evento_id, str) or not re.fullmatch(r'evt_[A-Za-z0-9]+', evento_id):
            raise HomologacaoRecusada('Identificador de evento inválido.')
        corpo, status, _ = self.transporte.request('get', 'https://api.stripe.com/v1/events/' + evento_id,
            {'Authorization': 'Bearer ' + self.config.chave, 'Stripe-Version': API_VERSION})
        remoto = self.transporte._json(corpo)
        if status != 200 or any(remoto.get(chave) != evento.get(chave)
                for chave in ('id', 'object', 'livemode', 'type', 'api_version', 'data', 'account', 'context')):
            raise HomologacaoRecusada('Evento não confirmado na conta autorizada.')

    def validar_ensaio(self, evento):
        if getattr(self.transporte, 'ensaio', None) is None:
            raise HomologacaoRecusada('Ensaio não configurado.')
        def consultar(sid):
            corpo, status, _ = self.transporte.request('get', 'https://api.stripe.com/v1/subscriptions/' + sid,
                {'Authorization': 'Bearer ' + self.config.chave, 'Stripe-Version': API_VERSION})
            if status != 200:
                raise HomologacaoRecusada('Subscription não comprovada na conta autorizada.')
            return self.transporte._json(corpo)
        self.transporte.ensaio.validar_evento(evento, consultar)


_contexto_runtime = None


def instalar_contexto(config, transporte):
    """Somente o lançador do ensaio instala este contexto após atestação."""
    from django.conf import settings
    import stripe
    global _contexto_runtime
    if not getattr(settings, 'STRIPE_HOMOLOGACAO', False) or not transporte.confirmada or transporte.config != config:
        raise HomologacaoRecusada('Contexto não autorizado.')
    validar_banco(settings.DATABASES, settings.P313_ALVO)
    settings.STRIPE_SECRET_KEY = config.chave
    settings.STRIPE_WEBHOOK_SECRET = config.segredo_webhook
    stripe.api_key, stripe.api_version = config.chave, API_VERSION
    stripe.default_http_client = transporte
    stripe.enable_telemetry = False
    stripe.log = None
    instalar_logs_sanitizados(config)
    _contexto_runtime = ContextoTeste(config, transporte)
    _contexto_runtime.validar()
    return _contexto_runtime


class WebhookHomologacaoMiddleware:
    def __init__(self, get_response, *, contexto=None):
        self.get_response = get_response
        self.contexto = contexto

    def __call__(self, request):
        from django.http import HttpResponse
        contexto = self.contexto or _contexto_runtime
        try:
            if contexto is None:
                raise HomologacaoRecusada('Contexto ausente.')
            contexto.validar()
            if request.path.rstrip('/') == '/configuracao/stripe-webhook':
                evento = validar_webhook(request.body, request.META.get('HTTP_STRIPE_SIGNATURE', ''), contexto.config)
                contexto.validar_origem(evento)
                contexto.validar_ensaio(evento)
        except CorrelacaoPendente:
            return HttpResponse('Evento aguarda correlação; reentrega explícita necessária.', status=409,
                charset='utf-8', content_type='text/plain', headers={'X-GereIgreja-Webhook-Status': 'correlacao_pendente'})
        except EventoForaEnsaio:
            return HttpResponse('Evento fora do ensaio; não processado.', status=403,
                charset='utf-8', content_type='text/plain', headers={'X-GereIgreja-Webhook-Status': 'fora_do_ensaio'})
        except Exception:
            return HttpResponse('Homologação recusada.', status=403, charset='utf-8', content_type='text/plain',
                headers={'X-GereIgreja-Webhook-Status': 'recusado'})
        # O handler existente também valida a assinatura; corpo e cabeçalho intactos.
        return self.get_response(request)


_http_autorizado = ContextVar('stripe_http_autorizado', default=False)


def instalar_guarda_rede():
    """Somente no lançador: bloqueia outras integrações, inclusive fora do SDK."""
    import sys

    def auditar(evento, argumentos):
        if evento == 'socket.getaddrinfo':
            host = argumentos[0]
            if host != '127.0.0.1' and not (_http_autorizado.get() and host == 'api.stripe.com'):
                raise HomologacaoRecusada('Resolução de destino não autorizada.')
        elif evento in ('socket.connect', 'socket.bind'):
            endereco = argumentos[1]
            if not isinstance(endereco, tuple) or len(endereco) < 2:
                raise HomologacaoRecusada('Socket não autorizado.')
            host, porta = endereco[:2]
            local = host == '127.0.0.1' and porta == (8000 if evento == 'socket.bind' else 55439)
            remoto = evento == 'socket.connect' and _http_autorizado.get() and porta == 443
            if not (local or remoto):
                raise HomologacaoRecusada('Conexão fora do ensaio isolado.')

    sys.addaudithook(auditar)


def enviar_https_teste(method, url, headers, post_data):
    """Delegado exclusivo do lançador: TLS, sem proxies herdados ou redirects."""
    import requests
    token = _http_autorizado.set(True)
    try:
        with requests.Session() as sessao:
            sessao.trust_env = False
            resposta = sessao.request(method, url, headers=headers, data=post_data,
                                     timeout=15, allow_redirects=False, verify=True)
            return resposta.content, resposta.status_code, dict(resposta.headers)
    finally:
        _http_autorizado.reset(token)
