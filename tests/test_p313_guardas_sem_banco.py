"""Executar com unittest, sem Django setup, banco, sockets ou credenciais."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from core.postgresql_homologacao import (
    CONFIRMACAO, preparar_alvo, banco_descartavel, validar_parametros, validar_identidade, impedir_dotenv,
)


class GuardasP313Tests(unittest.TestCase):
    def setUp(self):
        self.rede = self.enterContext(patch('socket.socket', side_effect=AssertionError('Socket proibido')))
        self.env = {'GEREIGREJA_P313_CONFIRMAR': CONFIRMACAO,
                    'GEREIGREJA_P313_RUN_ID': '012345abcdef',
                    'GEREIGREJA_P313_CLUSTER_ID': '1234567890123456789'}
        self.alvo = preparar_alvo(self.env)
        db = banco_descartavel(self.alvo)
        self.params = {'host': db['HOST'], 'port': db['PORT'], 'user': db['USER'],
                       'dbname': db['NAME'], **db['OPTIONS']}
        self.addCleanup(self.rede.assert_not_called)

    def test_fechado_por_padrao(self):
        with self.assertRaises(ValueError):
            preparar_alvo({})

    def test_abertura_env_e_recusada_em_processo_isolado(self):
        codigo = """
from core.postgresql_homologacao import impedir_arquivo_env
impedir_arquivo_env()
for nome in ('C:/_P313_PROVA_INEXISTENTE_/.env', 'C:/_P313_PROVA_INEXISTENTE_/.env.local'):
    try:
        open(nome, 'rb')
    except PermissionError as exc:
        assert 'P3.13' in str(exc)
    else:
        raise AssertionError('Leitura dotenv não foi bloqueada')
print('Abertura recusada antes do acesso ao arquivo')
"""
        resultado = subprocess.run([sys.executable, '-B', '-c', codigo], capture_output=True,
                                   text=True, timeout=15, check=False)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn('Abertura recusada', resultado.stdout)

    def test_dotenv_tardio_nao_instancia_leitor(self):
        import dotenv
        import dotenv.main
        with patch.object(dotenv, 'load_dotenv'), patch.object(dotenv.main, 'load_dotenv'), \
                patch.object(dotenv.main, 'DotEnv', side_effect=AssertionError('Leitura proibida')) as leitor:
            impedir_dotenv()
            self.assertFalse(dotenv.load_dotenv('arquivo-proibido'))
            self.assertFalse(dotenv.main.load_dotenv('arquivo-proibido'))
            leitor.assert_not_called()

    def test_identificador_e_confirmacao_nao_sao_opcionais(self):
        for campo in self.env:
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                preparar_alvo(self.env | {campo: ''})

    def test_nao_le_credenciais_herdadas(self):
        class Ambiente(dict):
            def get(self, key, *args):
                if key.startswith('PG') or key == 'DATABASE_URL':
                    raise AssertionError('Credencial não deve ser lida')
                return super().get(key, *args)
        for nome in ('PGPASSWORD', 'PGSERVICE', 'PGPASSFILE', 'DATABASE_URL'):
            with self.subTest(nome=nome), self.assertRaises(ValueError):
                preparar_alvo(Ambiente(self.env | {nome: object()}))

    def test_rejeita_hosts_portas_bancos_e_usuarios_divergentes(self):
        for campo, valor in (('host', 'example.invalid'), ('host', 'localhost'),
                ('host', '::1'), ('port', '5432'), ('dbname', 'gereigreja'),
                ('dbname', 'postgres'), ('user', 'postgres'), ('passfile', '/outro')):
            with self.subTest(campo=campo, valor=valor), self.assertRaises(ValueError):
                validar_parametros(self.params | {campo: valor}, self.alvo)

    def test_rejeita_overrides_libpq(self):
        for campo in ('hostaddr', 'service', 'servicefile', 'password', 'dsn', 'conninfo', 'database', 'options'):
            with self.subTest(campo=campo), self.assertRaises(ValueError):
                validar_parametros(self.params | {campo: 'proibido'}, self.alvo)

    def test_so_admite_bancos_exatos_e_manutencao_explicita(self):
        for nome in (self.alvo['admin'], self.alvo['test']):
            validar_parametros(self.params | {'dbname': nome}, self.alvo)
        validar_parametros(self.params | {'dbname': 'postgres'}, self.alvo, manutencao=True)
        with self.assertRaises(ValueError):
            validar_parametros(self.params, self.alvo, manutencao=True)

    def test_identidade_exige_cluster_e_diretorio_exatos(self):
        validar_identidade(self.alvo['cluster'], str(self.alvo['data']), self.alvo)
        with self.assertRaises(ValueError):
            validar_identidade('9999999999999999', str(self.alvo['data']), self.alvo)
        with self.assertRaises(ValueError):
            validar_identidade(self.alvo['cluster'], str(self.alvo['root'] / 'outro'), self.alvo)

    def test_configuracao_e_exclusiva_sem_reutilizar_sqlite(self):
        db = banco_descartavel(self.alvo)
        self.assertEqual(db['ENGINE'], 'core.postgresql_homologacao_backend')
        self.assertEqual(db['CONN_MAX_AGE'], 0)
        self.assertNotEqual(db['NAME'], db['TEST']['NAME'])
        self.assertFalse(self.alvo['root'].is_relative_to(Path(__file__).resolve().parent.parent))
