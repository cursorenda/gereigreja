"""Probe opt-in P3.15D.8H. Importar NÃO inicia Django, banco ou serviços."""

RUN = 'a63388b04844'
CLUSTER = '7714408141576184216'
ROOT = r'C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844'
DB = 'p313_a63388b04844_test'
CONTA = 'acct_1RgbCBAnZfni1bcX'
API = '2025-06-30.basil'
CUSTOMER = 'cus_VjduSuvUE2bUt2'
SUB = 'sub_1UiAgbAnZfni1bcXtGk6llsx'
INVOICE = 'in_1UiAgZAnZfni1bcXy5FzJDzB'
PRICE = 'price_1UhxGQAnZfni1bcXJM9d92jm'
PRODUCT = 'prod_VjQ6sokKU5OCkR'
PI = 'pi_3UiAgZAnZfni1bcX1IXTgTmS'
INICIO, FIM = 1796206971, 1798885371
AUTORIZACAO = 'AUTORIZO_PROBE_EXISTENTE_a63388b04844'
EVIDENCIA_SHA256 = '4115fdc43f9cd8295899bc2129ff6759798654e63818863cb25868eb370dc0db'
CONCILIACAO_SHA256 = '645b46d8d930e221ba504a0ada24bc00723ea90de243c2f5eda486ee4bf21b07'
AUTORIZACAO_CONTROLE = 'AUTORIZO_CONTROLE_DESCARTAVEL_a63388b04844'
SQL_IDENTIDADE_POSTGRESQL = (
    "SELECT current_database(), current_user, host(inet_server_addr()), "
    "inet_server_port(), current_setting('data_directory'), system_identifier::text "
    "FROM pg_control_system()"
)


def atestar_identidade_postgresql(cursor, registrar):
    """SELECT de atestação; nenhuma mutação, credencial ou fallback permissivo.

    A consulta retorna o host sem máscara. IPv4Interface também cobre um retorno
    legado /32, sem cortar strings e sem aceitar uma rede mais ampla ou IPv6.
    O callback recebe somente campos de diagnóstico permitidos e deve persistir
    a evidência antes de o chamador liberar qualquer consulta da fixture.
    """
    import ipaddress
    import re
    from pathlib import Path
    from core.postgresql_homologacao import validar_identidade
    try:
        cursor.execute(SQL_IDENTIDADE_POSTGRESQL)
        row = cursor.fetchone()
    except BaseException as error:
        registrar({'tipo': 'identidade_postgresql', 'resultado': 'recusado',
                   'motivo': 'consulta_falhou', 'erro_tipo': type(error).__name__})
        raise
    evidence = {'tipo': 'identidade_postgresql', 'resultado': 'recusado'}
    if not isinstance(row, (tuple, list)) or len(row) != 6:
        registrar({**evidence, 'motivo': 'formato_invalido'})
        raise ValueError('Formato de identidade PostgreSQL recusado.')
    database, role, address, port, directory, cluster = row
    def texto_seguro(value, pattern):
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else '[formato_inesperado]'
    evidence.update(banco=texto_seguro(database, r'[a-zA-Z0-9_]{1,63}'),
        role=texto_seguro(role, r'[a-zA-Z0-9_]{1,63}'),
        endereco_recebido=None if address is None else texto_seguro(address, r'[0-9a-fA-F.:/]{1,64}'),
        porta=port if type(port) is int else '[formato_inesperado]',
        system_identifier=texto_seguro(cluster, r'[0-9]{10,30}'),
        diretorio_confere=False)
    try:
        # Independente da comparação de endpoint: preservar identidade E diretório.
        validar_identidade(cluster, directory, {'cluster': CLUSTER, 'data': Path(ROOT) / 'data'})
        evidence['diretorio_confere'] = True
        if database != DB or role != 'p313_test' or type(port) is not int or port != 55439:
            raise ValueError('Endpoint divergente.')
        if not isinstance(address, str):
            raise ValueError('Endereço ausente ou inválido.')
        interface = ipaddress.ip_interface(address)
        if interface.version != 4 or interface.network.prefixlen != 32 or str(interface.ip) != '127.0.0.1':
            raise ValueError('Endereço não autorizado.')
    except (ValueError, TypeError, OSError):
        registrar({**evidence, 'motivo': 'identidade_divergente'})
        raise ValueError('Identidade PostgreSQL recusada; acesso não liberado.') from None
    evidence.update(resultado='aceito', endereco_normalizado='127.0.0.1')
    registrar(evidence)
    return evidence


def executar_ferramenta_sem_pipes(argv, environ, log, *, timeout=20, popen=None):
    """Auxiliar de execução futura; NÃO chamado pelo main/probe automaticamente.

    Um descendente pode herdar handles. wait() não espera EOF desses handles.
    Timeout não mata pg_ctl nem descendentes: retorna referência e estado incerto.
    O chamador deve journalizar intenção ANTES de entrar aqui e continuar dono do
    supervisor; não usar terminal/job descartável para controlar PostgreSQL.
    """
    from pathlib import Path
    import subprocess
    import sys
    kwargs = {'env': dict(environ), 'stdin': subprocess.DEVNULL,
              'stderr': subprocess.STDOUT, 'close_fds': True, 'shell': False}
    if sys.platform == 'win32':
        kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
    with Path(log).open('xb') as output:
        proc = (popen or subprocess.Popen)(argv, stdout=output, **kwargs)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return {'codigo': None, 'incerto': True, 'processo': proc, 'pid_controlador': proc.pid}
        except BaseException as error:
            # O supervisor deve persistir a intenção e manter esta referência
            # também se Ctrl+C/SystemExit interromper a espera.
            error.processo_controlador = proc
            raise
    return {'codigo': code, 'incerto': False, 'processo': proc, 'pid_controlador': proc.pid}


class ControlePostgreSQLPreparado:
    """Máquina de estados opt-in, exercitada só com fakes nesta etapa.

    Não coleta identidade nem inicia processos por conta própria. Os callbacks
    reais exigirão supervisor duradouro, contexto Windows validado e nova
    autorização. registrar deve persistir evidência antes de qualquer execução;
    em testes é apenas uma lista. Não usa PID do pg_ctl como PID do postmaster.
    Recuperação de um cluster já incerto NÃO está implementada/autorizada aqui.
    """
    def __init__(self, registrar):
        self.registrar = registrar
        self.estado = 'novo'
        self.pid = None
        self.geracao = None

    def transicao(self, estado):
        self.estado = estado
        self.registrar({'estado': estado, 'pid_postmaster': self.pid})

    def recusar(self):
        self.transicao('incerto')
        raise RuntimeError('Controle incerto: preservar arquivos e não repetir automaticamente.')

    @staticmethod
    def identidade(observacao):
        import ntpath
        return (observacao.get('cluster') == CLUSTER
                and ntpath.normcase(ntpath.normpath(observacao.get('data', '')))
                == ntpath.normcase(ntpath.normpath(ROOT + r'\data')))

    def ativo(self, observacao):
        import ntpath
        pid = observacao.get('pid_arquivo')
        return (self.identidade(observacao) and isinstance(pid, int) and pid > 0
                and observacao.get('pid_windows') == pid and observacao.get('pid_porta') == pid
                and observacao.get('endereco') == '127.0.0.1' and observacao.get('porta') == 55439
                and observacao.get('pg_ctl_status') == 0 and observacao.get('estado') == 'in production'
                and observacao.get('inicio_processo')
                and ntpath.normcase(ntpath.normpath(observacao.get('executavel', '')))
                == ntpath.normcase(r'C:\Program Files\PostgreSQL\17\bin\postgres.exe'))

    def encerrado(self, observacao):
        return (self.identidade(observacao) and observacao.get('estado') == 'shut down'
                and all(observacao.get(key) is None for key in ('pid_arquivo', 'pid_windows', 'pid_porta'))
                and observacao.get('pg_ctl_status') == 3)

    def iniciar(self, antes, executar, observar, *, autorizacao):
        if (autorizacao != AUTORIZACAO_CONTROLE or self.estado != 'novo' or not self.encerrado(antes)):
            self.recusar()
        self.transicao('inicio_pendente')  # Evidência anterior ao comando, não após seu retorno.
        try:
            code = executar('start')
            atual = observar()
            if self.ativo(atual):
                self.pid, self.geracao = atual['pid_arquivo'], atual['inicio_processo']
            if code != 0 or not self.ativo(atual):
                self.recusar()
            self.transicao('ativo')
        except BaseException:
            if self.estado != 'incerto':
                self.transicao('incerto')
            raise

    def encerrar(self, antes, executar, observar):
        if (self.estado != 'ativo' or not self.ativo(antes) or antes['pid_arquivo'] != self.pid
                or antes['inicio_processo'] != self.geracao):
            self.recusar()
        self.transicao('encerramento_pendente')
        try:
            if executar('stop_fast') != 0 or not self.encerrado(observar()):
                self.recusar()
            self.transicao('encerrado')
        except BaseException:
            if self.estado != 'incerto':
                self.transicao('incerto')
            raise


def ambiente_filho(environ):
    """Ambiente novo; única omissão corretiva autorizada: settings herdados.

    Outros overrides perigosos continuam sendo recusados, não descartados para
    fazer a guarda passar. Não modifica o mapping do pai nem variáveis Windows.
    """
    validar_ambiente({key: '' for key in environ if key.upper() != 'DJANGO_SETTINGS_MODULE'})
    permitidas = {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATH', 'PATHEXT',
                  'TEMP', 'TMP', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA',
                  'PROGRAMDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)',
                  'COMMONPROGRAMFILES', 'COMMONPROGRAMFILES(X86)', 'OS'}
    child = {key: environ[key] for key in environ if key.upper() in permitidas}
    # pg_controldata tem saída localizada no Windows. Fixar o idioma do filho
    # permite conferir o estado sem depender do idioma herdado do operador.
    child['LC_ALL'] = 'C'
    validar_ambiente(child)
    return child


def bloquear_rede_e_stripe(stack, replay_invoice):
    """Instalado antes de Django; SDK e transporte recusam tudo salvo replay local."""
    from unittest.mock import patch
    from types import SimpleNamespace
    recusas, replays = [], []
    def negar(*args, **kwargs):
        recusas.append('transporte_bloqueado')
        raise RuntimeError('HTTP/Stripe bloqueado no probe existente.')
    def listar(**kwargs):
        if kwargs != {'customer': CUSTOMER, 'limit': 10}:
            return negar()
        replays.append('P3.15D.8E_REPLAY_LOCAL_SEM_CONSULTA_ATUAL')
        return SimpleNamespace(data=[dict(replay_invoice)])
    stack.enter_context(patch('socket.socket.connect', side_effect=negar))
    stack.enter_context(patch('socket.create_connection', side_effect=negar))
    stack.enter_context(patch('requests.sessions.Session.request', side_effect=negar))
    # Sem chave em memória; os interceptadores abrangem recursos não listados.
    for method in ('request', 'request_raw', 'request_stream',
                   'request_async', 'request_raw_async', 'request_stream_async'):
        stack.enter_context(patch('stripe._api_requestor._APIRequestor.' + method, side_effect=negar))
    stack.enter_context(patch('stripe.Invoice.list', side_effect=listar))
    return recusas, replays


def validar_ambiente(environ):
    """Não imprime valores herdados nem elimina configuração silenciosamente."""
    proibidos = {'DJANGO_SETTINGS_MODULE', 'DATABASE_URL', 'HTTP_PROXY', 'HTTPS_PROXY',
                 'ALL_PROXY', 'NO_PROXY', 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE',
                 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'PYTHONPATH', 'PYTHONHOME'}
    if any(key.upper() in proibidos or key.upper().startswith(('PG', 'STRIPE_', 'GEREIGREJA_'))
           for key in environ):
        raise ValueError('Ambiente herdado incompatível; nenhum valor foi registrado.')


def validar_evidencia(e, conciliacao):
    """Somente os JSON sanitizados já coletados; não é consulta remota atual."""
    if (e.get('run_id') != RUN or e.get('conta_confirmada') != CONTA
            or e.get('api_efetiva') != API or e.get('api_solicitada') != API
            or conciliacao.get('resultado') != 'aprovada_no_escopo_do_customer'
            or conciliacao.get('total_verificacoes') != 21
            or conciliacao.get('verificacoes_aprovadas') != 21
            or not all(conciliacao.get('verificacoes', {}).values())):
        raise ValueError('Evidência anterior incompleta ou divergente.')
    invoice, subscription = e['invoice_autorizada'], e['subscription_autorizada']
    price, product, customer = e['price'], e['product'], e['customer']
    if (customer['id'] != CUSTOMER or customer['livemode'] is not False
            or subscription['id'] != SUB or subscription['customer'] != CUSTOMER
            or subscription['livemode'] is not False or subscription['status'] != 'active'
            or subscription['latest_invoice'] != INVOICE
            or invoice['id'] != INVOICE or invoice['customer'] != CUSTOMER
            or invoice['subscription'] != SUB or invoice['livemode'] is not False
            or invoice['status'] != 'paid' or invoice['currency'] != 'brl'
            or invoice['amount_paid'] != 1000 or invoice['amount_due'] != 1000
            or len(e['invoices']) != 1 or len(e['subscriptions']) != 1
            or e['invoices'][0]['id'] != INVOICE or e['subscriptions'][0]['id'] != SUB
            or price['id'] != PRICE or price['product'] != PRODUCT
            or price['unit_amount'] != 1000 or price['currency'] != 'brl'
            or price['recurring']['interval'] != 'month' or price['run_id'] != RUN
            or price['livemode'] is not False or product['id'] != PRODUCT
            or product['livemode'] is not False or product['run_id'] != RUN
            or len(invoice['lines']) != 1 or invoice['lines_has_more'] is not False):
        raise ValueError('Objetos anteriores incompatíveis com o ensaio.')
    line = invoice['lines'][0]
    payment = invoice['payments'][0]['payment_intent']
    if (line['period_start']['timestamp'] != INICIO or line['period_end']['timestamp'] != FIM
            or line['price_id'] != PRICE or line['product_id'] != PRODUCT
            or line['quantity'] != 1 or payment['id'] != PI
            or payment['livemode'] is not False or payment['status'] != 'succeeded'
            or payment['amount_received'] != 1000 or payment['customer'] != CUSTOMER):
        raise ValueError('Período ou pagamento anterior divergente.')
    return {key: invoice[key] for key in ('id', 'customer', 'status', 'currency', 'amount_paid', 'amount_due')}


def identidade_offline():
    """Somente arquivos de identidade e pg_controldata, nunca pgpass/.env."""
    from pathlib import Path
    import subprocess
    root = Path(ROOT)
    data = root / 'data'
    for path in (root, data, root / 'pgpass.conf'):
        if not path.exists() or path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            raise ValueError('Diretório ausente ou indireto.')
    binary = Path(r'C:\Program Files\PostgreSQL\17\bin\pg_controldata.exe')
    version = subprocess.check_output([str(binary), '--version'], text=True, timeout=5)
    if '17.6' not in version:
        raise ValueError('Versão PostgreSQL divergente.')
    control = subprocess.check_output([str(binary), str(data)], text=True, timeout=5)
    if not any(line.rsplit(':', 1)[-1].strip() == CLUSTER for line in control.splitlines()):
        raise ValueError('Identidade offline divergente.')
    pid = (data / 'postmaster.pid').read_text().splitlines()
    if (len(pid) < 6 or not pid[0].isdigit() or Path(pid[1]).resolve() != data.resolve()
            or pid[3] != '55439' or pid[5] != '127.0.0.1'):
        raise ValueError('PID, diretório, bind ou porta divergente.')
    return int(pid[0])


def validar_conexao(args, params, alvo):
    from core.postgresql_homologacao import validar_parametros
    if args or params.get('dbname') != DB:
        raise ValueError('Somente banco sintético exato; DSN/administrativo proibidos.')
    validar_parametros(params, alvo)


def validar_fixture(user, ministerio, plano):
    from decimal import Decimal
    from django.utils import timezone
    from contas.constants import ADMIN_MINISTERIO
    from configuracao.models import AssinaturaMinisterio, AlteracaoAssinaturaPaga, HistoricoAssinatura, PerfilUsuario
    from configuracao.models_onboarding import OnboardingStatus
    from configuracao.models import EventoFunil
    from configuracao.services_assinatura import contar_pessoas_ativas
    if (user.pk != 1 or user.username != f'p315d_{RUN}' or not user.is_active or user.is_superuser
            or ministerio.pk != 1 or not ministerio.ativo or ministerio.administrador_principal_id != user.pk
            or ministerio.stripe_customer_id != CUSTOMER
            or not user.groups.filter(name=ADMIN_MINISTERIO).exists()
            or not PerfilUsuario.objects.filter(user=user, ministerio=ministerio).exists()
            or ministerio.igrejas.count() != 1 or ministerio.igrejas.get().pk != 1
            or plano.pk != 2 or plano.codigo_plano != f'p315d_{RUN}' or plano.nome != 'crescimento'
            or plano.preco_mensal != Decimal('10') or plano.limite_membros != 2 or plano.limite_igrejas != 1
            or plano.stripe_price_id_mensal != PRICE or not plano.ativo
            or not plano.permite_modulo_secretaria
            or any((plano.permite_modulo_agenda, plano.permite_modulo_eventos,
                    plano.permite_modulo_financeiro, plano.permite_modulo_escola_biblica,
                    plano.permite_modulo_comunicacao, plano.permite_suporte_tickets, plano.suporte_prioritario))
            or contar_pessoas_ativas(ministerio) != 1
            or not OnboardingStatus.objects.filter(usuario=user).exists()
            or not EventoFunil.objects.filter(ministerio=ministerio, tipo='primeiro_login').exists()):
        raise ValueError('Fixture diverge; nenhuma correção automática autorizada.')
    assinatura = AssinaturaMinisterio.objects.get(ministerio=ministerio)
    alteracao = AlteracaoAssinaturaPaga.objects.get(ministerio=ministerio)
    historico = HistoricoAssinatura.objects.get(ministerio=ministerio)
    if (assinatura.plano_id != 2 or assinatura.status != 'ativa'
            or assinatura.ciclo_pagamento != 'mensal' or assinatura.id_transacao_gateway != SUB
            or int(assinatura.data_inicio.timestamp()) != INICIO or int(assinatura.data_fim.timestamp()) != FIM
            or not assinatura.data_inicio <= timezone.now() < assinatura.data_fim
            or alteracao.plano_solicitado_id != 2 or alteracao.stripe_customer_id != CUSTOMER
            or alteracao.stripe_subscription_id != SUB or alteracao.stripe_invoice_id != INVOICE
            or alteracao.valor_minor != 1000 or alteracao.moeda != 'brl'
            or alteracao.estado_pagamento != 'confirmado' or alteracao.estado_ativacao != 'ativada'
            or historico.stripe_invoice_id != INVOICE or historico.status != 'paga'
            or historico.valor != Decimal('10') or historico.alteracao_paga_id != alteracao.pk):
        raise ValueError('Assinatura ou histórico diverge/venceu; interromper sem revalidar direitos.')


def resumo_retomada(root):
    """Digest de antecedentes conhecidos, nunca credenciais ou arquivos do banco."""
    import hashlib
    import json
    from pathlib import Path
    root = Path(root)
    if (root.resolve() != root.absolute() or root.is_symlink()
            or getattr(root.stat(), 'st_file_attributes', 0) & 0x400):
        raise ValueError('Diretório de retomada não canônico.')
    names = ('p315d8h-probe.claim', 'p315d8h-resultado.json',
             'p315d8q-diagnostico-login.json', 'p315d8l-identidade-probe.json')
    records = {}
    for name in names:
        path = root / name
        if (path.is_symlink() or (path.exists() and (not path.is_file()
                or getattr(path.stat(), 'st_file_attributes', 0) & 0x400))):
            raise ValueError('Antecedente inseguro; preservar e revisar.')
        if path.exists():
            records[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    if 'p315d8h-probe.claim' not in records:
        raise ValueError('Retomada exige claim anterior conhecida.')
    return hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()


def reservar_retomada(root, token, digest, autorizacao):
    """Uma única retomada C3; reserva permanece mesmo em falha/interrupção."""
    import json
    import re
    from pathlib import Path
    if (not re.fullmatch(r'[0-9a-f]{12}', token)
            or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or autorizacao != f'AUTORIZO_C3_{RUN}_{token}'):
        raise ValueError('Autorização específica da retomada ausente.')
    root = Path(root)
    outputs = {name: root / f'c3-{token}-{name}.json'
               for name in ('identidade', 'resultado', 'diagnostico')}
    claim = root / 'c3-execucao.claim'
    if (claim.exists() or claim.is_symlink()
            or any(root.glob('c3-*-*.json'))
            or any(path.exists() or path.is_symlink() for path in outputs.values())):
        raise ValueError('Execução ou evidência C3 já existente; não repetir.')
    if resumo_retomada(root) != digest:
        raise ValueError('Antecedentes divergentes da aprovação; nenhuma retomada permitida.')
    try:
        with claim.open('x', encoding='utf-8') as target:
            json.dump({'run_id': RUN, 'token': token, 'antecedentes_sha256': digest,
                       'autorizacao': autorizacao, 'nao_repetir': True}, target)
    except FileExistsError:
        raise ValueError('Outra execução já reservou C3.') from None
    if resumo_retomada(root) != digest:
        raise ValueError('Antecedentes mudaram durante a reserva; execução bloqueada.')
    return dict(outputs, claim=claim)


def main(argv=None):
    # A guarda de open é a primeira ação: precede Django, dotenv e settings.
    from core.postgresql_homologacao import impedir_arquivo_env
    impedir_arquivo_env()
    import sys
    args = sys.argv[1:] if argv is None else argv
    if (len(args) != 6 or args[0] != '--executar' or args[2] != '--retomar'
            or args[4] != '--antecedentes-sha256'):
        print('Fechado: exige autorização específica; nenhum banco/serviço inicializado.')
        return 2
    import os
    import json
    import hashlib
    import getpass
    import logging
    import warnings
    from pathlib import Path
    from contextlib import ExitStack
    from unittest.mock import patch
    validar_ambiente(os.environ)
    from core.postgresql_homologacao import impedir_dotenv, preparar_alvo, CONFIRMACAO
    impedir_dotenv()
    pid = identidade_offline()
    evidence_dir = Path(ROOT).parent / f'gereigreja-p315d8e-{RUN}'
    evidence = evidence_dir / 'evidencias.json'
    reconciliation = evidence_dir / 'conciliacao-final.json'
    evidence_bytes, reconciliation_bytes = evidence.read_bytes(), reconciliation.read_bytes()
    if (hashlib.sha256(evidence_bytes).hexdigest() != EVIDENCIA_SHA256
            or hashlib.sha256(reconciliation_bytes).hexdigest() != CONCILIACAO_SHA256):
        raise ValueError('Evidência anterior alterada; interromper sem atualizar a referência.')
    replay_invoice = validar_evidencia(json.loads(evidence_bytes), json.loads(reconciliation_bytes))
    # Reserva exclusiva antes de qualquer conexão ou prompt. A autorização antiga
    # não serve para a retomada, e nenhum arquivo histórico é sobrescrito.
    outputs = reservar_retomada(ROOT, args[3], args[5], args[1])
    os.environ.update(TEMP=str(Path(ROOT).parent), TMP=str(Path(ROOT).parent),
        DJANGO_SETTINGS_MODULE='core.settings_test_postgresql', GEREIGREJA_P313_CONFIRMAR=CONFIRMACAO,
        GEREIGREJA_P313_RUN_ID=RUN, GEREIGREJA_P313_CLUSTER_ID=CLUSTER)
    import tempfile
    tempfile.tempdir = None
    alvo = preparar_alvo(os.environ)
    if str(alvo['root']) != ROOT:
        raise ValueError('TEMP/TMP resolveu outro diretório.')
    # Não usar cliente financeiro, chave, atestação fictícia ou contexto Stripe.
    # psycopg2 ignora socket.socket Python: validar também antes do driver C.
    import psycopg2
    original_connect = psycopg2.connect
    def connect(*args, **kwargs):
        validar_conexao(args, kwargs, alvo)
        return original_connect(**kwargs)
    logging.disable(logging.CRITICAL)  # Não emitir payloads/SQL/credenciais da aplicação.
    with ExitStack() as stack:
        stack.enter_context(patch('psycopg2.connect', side_effect=connect))
        refusals, replay_calls = bloquear_rede_e_stripe(stack, replay_invoice)
        from django.conf import settings
        settings.DATABASES['default']['NAME'] = DB
        from django.db import connection
        if settings.DATABASES['default']['ENGINE'] != 'core.postgresql_homologacao_backend':
            raise ValueError('Backend protegido obrigatório.')
        from core.probe_assinatura_existente import GuardaAssinaturaExistente, executar_http
        startup_guard = GuardaAssinaturaExistente(1, 1, {'tecnicas': {'auditorias_login': []}})
        with connection.execute_wrapper(startup_guard):
            import django
            django.setup()
            def registrar_identidade(evidence):
                with outputs['identidade'].open('x', encoding='utf-8') as target:
                    json.dump(evidence, target, ensure_ascii=False, indent=2)
            with connection.cursor() as cursor:
                atestar_identidade_postgresql(cursor, registrar_identidade)
            if startup_guard.recusas:
                raise ValueError('Identidade online divergente ou escrita na inicialização.')
            from configuracao.models import Ministerio, Plano
            from django.contrib.auth.models import User
            user, ministerio, plano = User.objects.get(pk=1), Ministerio.objects.get(pk=1), Plano.objects.get(pk=2)
            validar_fixture(user, ministerio, plano)
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            senha = getpass.getpass('Senha sintética existente (oculta; não é chave Stripe): ')
        try:
            result = executar_http(user, ministerio, plano, senha)
            if refusals or len(replay_calls) != 1:
                raise ValueError('Tentativa externa ou replay inesperado.')
            result.update(run_id=RUN, system_identifier=CLUSTER, postgres_pid=pid,
                banco=DB, origem_faturas='REPLAY_P3.15D.8E_SEM_NOVA_CONSULTA',
                tentativa_c3=args[3], antecedentes_sha256=args[5],
                evidencia_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest(),
                sem_http_externo=True, sem_limpeza=True)
            output = outputs['resultado']
            with output.open('x', encoding='utf-8') as target:
                json.dump(result, target, ensure_ascii=False, indent=2)
            print(json.dumps(result, ensure_ascii=False))
        except BaseException as error:
            diagnostico = getattr(error, 'diagnostico_login', None)
            if diagnostico:
                # Apenas códigos/metadados catalogados pelo auxiliar; nunca str(error),
                # mensagens do formulário, payload, cookie ou conteúdo de sessão.
                output = outputs['diagnostico']
                with output.open('x', encoding='utf-8') as target:
                    json.dump({'status': 'interrompido_no_login', 'run_id': RUN,
                        'tentativa_c3': args[3], 'antecedentes_sha256': args[5],
                        'system_identifier': CLUSTER, 'diagnostico_login': diagnostico,
                        'nao_repetir': True}, target, ensure_ascii=False, indent=2)
            raise
        finally:
            senha = None
            connection.close()
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as error:
        # Nunca imprimir exceção, traceback, senha, parâmetros ou cabeçalhos.
        print('{"status":"interrompido","tipo":"' + type(error).__name__ + '","nao_repetir":true}')
        raise SystemExit(1)
