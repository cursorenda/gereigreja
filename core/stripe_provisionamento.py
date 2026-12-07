"""Catálogo P3.15D.6A. Somente homologação explícita; nenhum I/O no import."""
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import time
from urllib.parse import parse_qsl

from .stripe_homologacao import HomologacaoRecusada

RUN_ID = 'a63388b04844'
CONTA = 'acct_1RgbCBAnZfni1bcX'
NOME = 'GereIgreja — P315D — ' + RUN_ID
# A retenção mínima da chave Stripe é 24h; margem conservadora para retomada.
JANELA_REENVIO = 23 * 60 * 60


def porta_livre(porta):
    """Somente bind local temporário, sem conectar ao serviço existente."""
    with socket.socket() as sock:
        try:
            sock.bind(('127.0.0.1', porta))
        except OSError:
            return False
    return True


def validar_preflight(environ, *, servidor=False):
    if any(k.startswith(('PG', 'STRIPE')) or k in (
            'DATABASE_URL', 'DJANGO_SETTINGS_MODULE', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY'
    ) for k in (name.upper() for name in environ)):
        raise HomologacaoRecusada('Ambiente herdado incompatível; não foram lidos valores.')
    resultado = {'55439_livre': porta_livre(55439), '8000_livre': porta_livre(8000)}
    if not resultado['55439_livre'] or (servidor and not resultado['8000_livre']):
        raise HomologacaoRecusada('Porta obrigatória ocupada; nenhum processo foi encerrado.')
    return resultado


def _plano(dados, prefixo=''):
    if not isinstance(dados, dict):
        return {prefixo: str(dados)}
    resultado = {}
    for chave, valor in dados.items():
        resultado.update(_plano(valor, f'{prefixo}[{chave}]' if prefixo else chave))
    return resultado


class CatalogoProvisionamento:
    """Journal não secreto, lock exclusivo e operações com parâmetros congelados.

    Crash preserva o lock para análise manual. Nunca apagar o journal para retry.
    Timeout preserva chave/parâmetros; fora de 23h exige conciliação administrativa.
    Não é um transporte alternativo: somente TransporteTeste pode delegar o envio.
    """

    def __init__(self, root):
        root = Path(root)
        esperado = Path(tempfile.gettempdir()) / ('gereigreja-p313-' + RUN_ID)
        for caminho in (root, *root.parents):
            if caminho.is_symlink() or (caminho.exists() and
                    getattr(caminho.stat(), 'st_file_attributes', 0) & 0x400):
                raise HomologacaoRecusada('Reparse point não permitido no contexto.')
        if root.resolve() != esperado.resolve() or not root.is_dir():
            raise HomologacaoRecusada('Diretório do ensaio divergente ou ausente.')
        self.root = root
        self.journal = root / 'catalogo-stripe.json'
        self.lock = root / 'catalogo-stripe.lock'
        with self._exclusivo():
            if not self.journal.exists():
                try:
                    with (root / 'catalogo-stripe.claim').open('x', encoding='ascii') as claim:
                        claim.write('Contexto exclusivo; preservar journal e claim.\n')
                        claim.flush()
                        os.fsync(claim.fileno())
                except OSError:
                    raise HomologacaoRecusada('Journal ausente após inicialização; não recriar.') from None
                self._salvar({'run_id': RUN_ID, 'conta': CONTA, 'operacoes': {
                    tipo: {'chave': self.chave(tipo), 'primeiro_envio': None,
                           'estado': 'novo', 'objeto': None, 'parametros': None}
                    for tipo in ('product', 'price')}})
            self._carregar()

    def _exclusivo(self):
        from contextlib import contextmanager

        @contextmanager
        def bloquear():
            try:
                fd = os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except OSError:
                raise HomologacaoRecusada('Contexto ocupado ou pendente de análise após falha.') from None
            try:
                os.close(fd)
                yield
            finally:
                self.lock.unlink()
        return bloquear()

    def chave(self, tipo):
        if tipo not in ('product', 'price'):
            raise HomologacaoRecusada('Operação de catálogo desconhecida.')
        return f'gi-p315d6-{RUN_ID}-{tipo}-v1'

    def _salvar(self, estado):
        temporario = self.root / 'catalogo-stripe.json.tmp'
        if self.journal.is_symlink() or temporario.exists() or temporario.is_symlink():
            raise HomologacaoRecusada('Journal inseguro ou persistência interrompida.')
        with temporario.open('x', encoding='utf-8') as arquivo:
            json.dump(estado, arquivo, ensure_ascii=False)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, self.journal)

    def _carregar(self):
        try:
            if self.journal.is_symlink() or getattr(self.journal.stat(), 'st_file_attributes', 0) & 0x400:
                raise ValueError
            estado = json.loads(self.journal.read_text(encoding='utf-8'))
            if (set(estado) != {'run_id', 'conta', 'operacoes'} or estado['run_id'] != RUN_ID
                    or estado['conta'] != CONTA or set(estado['operacoes']) != {'product', 'price'}):
                raise ValueError
            for tipo, op in estado['operacoes'].items():
                if (set(op) != {'chave', 'primeiro_envio', 'estado', 'objeto', 'parametros'}
                        or op['chave'] != self.chave(tipo)
                        or op['estado'] not in ('novo', 'pendente', 'confirmado', 'excecao')
                        or (op['estado'] == 'novo' and (op['primeiro_envio'] is not None
                            or op['objeto'] is not None or op['parametros'] is not None))
                        or (op['estado'] != 'novo' and (type(op['primeiro_envio']) not in (int, float)
                            or op['parametros'] != self.parametros(tipo, estado)))):
                    raise ValueError
                if op['estado'] == 'confirmado':
                    self._validar_objeto(tipo, op['objeto'], estado)
                elif op['objeto'] is not None:
                    raise ValueError
            return estado
        except (OSError, ValueError, TypeError, KeyError):
            raise HomologacaoRecusada('Journal ausente, inconsistente ou ilegível; não reinicializar.') from None

    def identificador(self, tipo):
        op = self._carregar()['operacoes'][tipo]
        return op['objeto']['id'] if op['estado'] == 'confirmado' else None

    def parametros(self, tipo, estado=None):
        self.chave(tipo)
        if tipo == 'product':
            return {'name': NOME, 'metadata': {'run_id': RUN_ID}}
        estado = estado or self._carregar()
        produto = estado['operacoes']['product']['objeto']
        if not produto:
            raise HomologacaoRecusada('Product próprio ainda não confirmado.')
        return {'product': produto['id'], 'currency': 'brl', 'unit_amount': 1000,
                'recurring': {'interval': 'month', 'interval_count': 1, 'usage_type': 'licensed'},
                'billing_scheme': 'per_unit', 'metadata': {'run_id': RUN_ID}}

    def _validar_objeto(self, tipo, obj, estado):
        parametros = self.parametros(tipo, estado)
        if (not isinstance(obj, dict) or obj.get('object') != tipo or obj.get('livemode') is not False
                or obj.get('active') is not True or not re.fullmatch(
                    ('prod_' if tipo == 'product' else 'price_') + r'[A-Za-z0-9]+', str(obj.get('id', '')))
                or any(obj.get(k) != v for k, v in parametros.items() if k != 'recurring')
                or (tipo == 'price' and (obj.get('type') != 'recurring'
                    or not isinstance(obj.get('recurring'), dict)
                    or any(obj['recurring'].get(k) != v for k, v in parametros['recurring'].items())
                    or type(obj.get('unit_amount')) is not int or obj.get('transform_quantity')
                    or obj.get('custom_unit_amount') or obj.get('recurring', {}).get('trial_period_days')))):
            raise HomologacaoRecusada('Objeto remoto incompatível com o catálogo aprovado.')

    def executar(self, method, destino, headers, dados, enviar):
        if destino.query or destino.fragment:
            raise HomologacaoRecusada('Consultas indiscriminadas não autorizadas.')
        with self._exclusivo():
            estado = self._carregar()
            tipo = next((t for t in ('product', 'price') if destino.path == '/v1/' + t + 's'
                         or destino.path.startswith('/v1/' + t + 's/')), None)
            if tipo is None:
                raise HomologacaoRecusada('Somente catálogo no provisionamento.')
            op = estado['operacoes'][tipo]
            if method.lower() == 'get':
                if (op['estado'] != 'confirmado' or dados not in (None, '', {})
                        or destino.path != '/v1/' + tipo + 's/' + op['objeto']['id']):
                    raise HomologacaoRecusada('Somente consulta do objeto próprio confirmado.')
            elif method.lower() == 'post' and destino.path == '/v1/' + tipo + 's':
                if isinstance(dados, (str, bytes)):
                    pares = parse_qsl(dados.decode() if isinstance(dados, bytes) else dados, keep_blank_values=True)
                    recebido = dict(pares)
                    if len(recebido) != len(pares):
                        raise HomologacaoRecusada('Parâmetros repetidos.')
                else:
                    recebido = _plano(dados)
                if (headers.get('idempotency-key') != op['chave']
                        or recebido != _plano(self.parametros(tipo, estado))):
                    raise HomologacaoRecusada('Parâmetros ou chave divergem da intenção persistida.')
                if op['estado'] == 'confirmado':
                    return json.dumps(op['objeto']), 200, {}
                agora = time.time()
                if (op['estado'] == 'excecao' or (op['primeiro_envio'] is not None
                        and not 0 <= agora - op['primeiro_envio'] < JANELA_REENVIO)):
                    raise HomologacaoRecusada('Resultado exige conciliação; novo POST bloqueado.')
                if op['estado'] == 'novo':
                    op.update(estado='pendente', primeiro_envio=agora,
                              parametros=self.parametros(tipo, estado))
                    self._salvar(estado)
            else:
                raise HomologacaoRecusada('Edição e exclusão não autorizadas.')
            resposta = enviar()
            try:
                corpo, status, _ = resposta
                obj = json.loads(corpo)
                if status != 200:
                    raise HomologacaoRecusada('Resposta não confirmada; exige conciliação.')
                self._validar_objeto(tipo, obj, estado)
                if op['objeto'] and obj['id'] != op['objeto']['id']:
                    raise HomologacaoRecusada('Identificador remoto divergente.')
            except (ValueError, TypeError, HomologacaoRecusada):
                if method.lower() == 'post':
                    op['estado'] = 'excecao'
                    self._salvar(estado)
                raise HomologacaoRecusada('Catálogo não confirmado; interromper e conciliar.') from None
            if method.lower() == 'post':
                seguro = {k: obj[k] for k in (*self.parametros(tipo, estado), 'id', 'object', 'livemode', 'active')}
                if tipo == 'price':
                    seguro['type'] = obj['type']
                    seguro['recurring'] = self.parametros(tipo, estado)['recurring']
                op.update(estado='confirmado', objeto=seguro)
                self._salvar(estado)
            return resposta
