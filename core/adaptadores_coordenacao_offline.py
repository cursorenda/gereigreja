"""8AA: adaptadores de preparação. Importar não inicia Django ou processos.

PowerShell é o único dono das decisões de ciclo de vida. Este módulo não tem
loop de supervisão nem executores habilitados; somente planos/validações.
"""
from dataclasses import dataclass, field
import homologar_assinatura_existente as legado


class ExecucaoRealBloqueada(RuntimeError):
    pass


def _nao_decidir_ciclo(_evento):
    raise ExecucaoRealBloqueada('Somente o coordenador pode decidir start/stop.')


class AdaptadorPostgreSQLPreparado:
    mecanismo_reutilizado = 'homologar_assinatura_existente.executar_ferramenta_sem_pipes'

    @staticmethod
    def executor_previsto(*args, **kwargs):
        # Nunca devolver o ponteiro executável legado por uma rota indireta.
        raise ExecucaoRealBloqueada('Executor de processos não habilitado, inclusive por chamada indireta.')

    def __init__(self):
        # Reutiliza somente ativo/encerrado; iniciar/encerrar não são acionados.
        self._validacao = legado.ControlePostgreSQLPreparado(_nao_decidir_ciclo)

    def plano(self, acao):
        binary = r'C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe'
        data = legado.ROOT + r'\data'
        if acao == 'start':
            return (binary, 'start', '-D', data, '-p',
                    r'C:\Program Files\PostgreSQL\17\bin\postgres.exe',
                    '-l', '<LOG_EXCLUSIVO_DA_EXECUCAO_FUTURA>',
                    '-o', '-h 127.0.0.1 -p 55439', '-w', '-t', '30')
        if acao == 'stop_fast':
            return (binary, 'stop', '-D', data, '-m', 'fast', '-w', '-t', '30')
        raise ValueError('Operação de processo fora do contrato.')

    def executar(self, acao):
        raise ExecucaoRealBloqueada('Executor operacional não habilitado nesta preparação.')

    def validar_observacao(self, observacao, *, ativo):
        if not isinstance(observacao, dict):
            return False
        if ativo and type(observacao.get('pid_arquivo')) is not int:
            return False
        check = self._validacao.ativo if ativo else self._validacao.encerrado
        return check(observacao)

    def validar_resultado_online(self, row, versao):
        """Valida valores em memória, NÃO consulta nem atesta servidor real."""
        if versao != '17.6':
            raise ValueError('Versão divergente.')

        class CursorMemoria:
            def execute(self, sql):
                if sql != legado.SQL_IDENTIDADE_POSTGRESQL:
                    raise ValueError('Consulta de identidade divergente.')

            def fetchone(self):
                return row

        return legado.atestar_identidade_postgresql(CursorMemoria(), lambda _: None)


@dataclass(frozen=True)
class ContratoDjango8T:
    settings: str = field(default='core.settings_test_postgresql', init=False)
    usuario: int = field(default=1, init=False)
    perfil: int = field(default=1, init=False)
    ministerio: int = field(default=1, init=False)

    def exigir_conexao_atestada(self, conexao, atestado):
        """Contrato local: não abre conexão, não inicializa Django, não autentica."""
        expected = {'ENGINE': 'core.postgresql_homologacao_backend', 'NAME': legado.DB,
                    'HOST': '127.0.0.1', 'PORT': '55439', 'USER': 'p313_test'}
        config = conexao.settings_dict
        if any(config.get(key) != value for key, value in expected.items()):
            raise ExecucaoRealBloqueada('Conexão fora do alvo protegido.')
        if not isinstance(atestado, dict):
            raise ExecucaoRealBloqueada('Atestado inválido.')
        ids = atestado.get('ids')
        if (not isinstance(ids, tuple) or len(ids) != 3
                or any(type(value) is not int or value != 1 for value in ids)):
            raise ExecucaoRealBloqueada('Identificadores do worker inválidos.')
        if (atestado.get('conexao_id') != id(conexao) or atestado.get('cluster') != legado.CLUSTER
                or atestado.get('estado') != 'OPERACAO_AUTORIZADA'
                or atestado.get('settings') != self.settings
                or atestado.get('ids') != (self.usuario, self.perfil, self.ministerio)):
            raise ExecucaoRealBloqueada('Conexão sem identidade/escopo aprovado pelo coordenador.')

    def executar(self):
        # A implementação real de senha/login exige revisão e autorização futura.
        raise ExecucaoRealBloqueada('Operação Django 8T não habilitada.')
