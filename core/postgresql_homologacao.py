"""Alvo P3.13 fechado por padrão. Nenhum I/O de banco ou leitura de secrets."""
from pathlib import Path
import re
import tempfile


CONFIRMACAO = 'AUTORIZO_CLUSTER_DESCARTAVEL_P313'
HOST = '127.0.0.1'
PORT = '55439'
USER = 'p313_test'


def impedir_arquivo_env():
    """Guarda irreversível, somente no processo de homologação PostgreSQL."""
    import os
    import sys

    def auditar(evento, argumentos):
        if evento == 'open' and isinstance(argumentos[0], (str, bytes, os.PathLike)):
            nome = os.fsdecode(argumentos[0]).replace('\\', '/').rsplit('/', 1)[-1].lower()
            if nome == '.env' or nome.startswith('.env.'):
                raise PermissionError('P3.13: abertura de arquivo dotenv proibida antes de qualquer leitura.')

    sys.addaudithook(auditar)


def impedir_dotenv():
    """Bloqueia também imports tardios de rotas no processo de homologação."""
    import dotenv
    import dotenv.main

    def desabilitado(*args, **kwargs):
        return False

    dotenv.load_dotenv = desabilitado
    dotenv.main.load_dotenv = desabilitado


def preparar_alvo(environ):
    if environ.get('GEREIGREJA_P313_CONFIRMAR') != CONFIRMACAO:
        raise ValueError('P3.13 fechada: autorize explicitamente o cluster descartável antes de usar estes settings.')
    # Inspeciona nomes, nunca valores de credenciais de outros ambientes.
    if any(key.startswith('PG') or key == 'DATABASE_URL' for key in environ):
        raise ValueError('Remova variáveis libpq/URL herdadas antes do ensaio; seus valores não foram lidos.')
    run = environ.get('GEREIGREJA_P313_RUN_ID', '')
    cluster = environ.get('GEREIGREJA_P313_CLUSTER_ID', '')
    if not re.fullmatch(r'[a-f0-9]{12}', run):
        raise ValueError('RUN_ID deve identificar uma instalação nova: 12 caracteres hexadecimais.')
    if not re.fullmatch(r'[0-9]{10,30}', cluster):
        raise ValueError('Informe o system_identifier do cluster novo, obtido localmente por pg_controldata.')
    root = Path(tempfile.gettempdir()).resolve() / f'gereigreja-p313-{run}'
    repo = Path(__file__).resolve().parent.parent
    if root.is_relative_to(repo):
        raise ValueError('O diretório descartável precisa ficar fora do repositório.')
    for path in (root, root / 'data', root / 'pgpass.conf'):
        if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            raise ValueError('Symlink/junction não é alvo descartável P3.13 válido.')
    return {
        'run': run, 'cluster': cluster, 'root': root, 'data': root / 'data',
        'passfile': root / 'pgpass.conf', 'admin': f'p313_{run}_admin',
        'test': f'p313_{run}_test',
    }


def banco_descartavel(alvo):
    return {
        'ENGINE': 'core.postgresql_homologacao_backend',
        'NAME': alvo['admin'], 'HOST': HOST, 'PORT': PORT, 'USER': USER,
        'PASSWORD': '', 'CONN_MAX_AGE': 0,
        'OPTIONS': {
            'passfile': str(alvo['passfile']), 'connect_timeout': 3,
            'application_name': f"p313_{alvo['run']}",
            'options': '-c lock_timeout=5000 -c statement_timeout=10000 -c idle_in_transaction_session_timeout=15000',
        },
        'TEST': {'NAME': alvo['test']},
    }


def validar_parametros(params, alvo, *, manutencao=False):
    nomes = {alvo['admin'], alvo['test']}
    if manutencao:
        nomes = {'postgres'}
    if (params.get('host') != HOST or str(params.get('port')) != PORT
            or params.get('user') != USER or params.get('dbname') not in nomes
            or params.get('passfile') != str(alvo['passfile'])):
        raise ValueError('Conexão fora do alvo P3.13 negada antes de abrir socket.')
    if any(key in params for key in ('hostaddr', 'service', 'servicefile', 'dsn', 'conninfo', 'database')) or params.get('password'):
        raise ValueError('Overrides libpq/credenciais herdadas proibidos no ensaio.')
    for key, value in banco_descartavel(alvo)['OPTIONS'].items():
        if params.get(key) != value:
            raise ValueError('Opções de conexão divergentes do ensaio protegido.')


def validar_identidade(cluster, data_directory, alvo):
    if str(cluster) != alvo['cluster'] or Path(data_directory).resolve() != alvo['data'].resolve():
        raise ValueError('Identidade ou diretório do servidor divergente: nenhuma operação de teste será autorizada.')
