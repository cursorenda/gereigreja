"""8V: nenhuma conexão de banco; listeners somente simulados."""
import unittest
from unittest.mock import Mock, patch

from core.porta_homologacao_windows import (
    atestar_porta, exigir_livre, exigir_pid, normalizar_linhas,
    interpretar_comando, PortaIndeterminada, bind_efemero,
    consultar_nativa, consultar_cim,
)


def row(address='127.0.0.1', pid=100):
    return {'endereco': address, 'porta': 55439, 'pid': pid}


def source(rows=(), **extra):
    return {'ok': True, 'linhas': list(rows), **extra}


class PortaHomologacaoTests(unittest.TestCase):
    def attest(self, rows=()):
        return atestar_porta(nativa=lambda port: source(rows),
                             independente=lambda port: source(rows))

    def test_porta_livre_exige_duas_fontes_e_repeticao(self):
        native = Mock(return_value=source())
        independent = Mock(return_value=source())
        result = atestar_porta(nativa=native, independente=independent)
        exigir_livre(result)
        self.assertEqual(result['estado'], 'livre')
        self.assertEqual(native.call_count, 2)
        self.assertEqual(independent.call_count, 2)

    def test_listener_loopback_wildcard_e_ipv6_bloqueiam(self):
        for address in ('127.0.0.1', '0.0.0.0', '::', '::1', '::ffff:127.0.0.1'):
            with self.subTest(address=address):
                result = self.attest([row(address)])
                self.assertEqual(result['estado'], 'ocupada')
                with self.assertRaises(PortaIndeterminada): exigir_livre(result)

    def test_acesso_negado_nao_vira_porta_livre(self):
        result = atestar_porta(nativa=lambda port: {'ok': False, 'codigo': 5},
                              independente=lambda port: source())
        self.assertEqual(result['estado'], 'indeterminada')
        with self.assertRaises(PortaIndeterminada): exigir_livre(result)

    def test_falha_comando_e_saida_invalida_sao_recusadas(self):
        for code, stdout in ((1, ''), (0, ''), (0, '[]'), (0, '{}'), (0, 'not-json'),
                (0, '{"ok":true,"observados":0,"linhas":[]}'),
                (0, '{"ok":true,"observados":1,"linhas":[{}]}')):
            with self.subTest(code=code, formato=len(stdout)):
                self.assertFalse(interpretar_comando(code, stdout)['ok'])

    def test_json_confirmado_sem_alvo_e_aceito(self):
        result = interpretar_comando(0, '{"ok":true,"observados":2,"linhas":[]}')
        self.assertTrue(result['ok'])

    def test_pid_ausente_ou_invalido_recusa(self):
        for pid in (None, 0, -1, True, '100'):
            with self.assertRaises(ValueError): normalizar_linhas([row(pid=pid)], 55439)

    def test_porta_ou_ip_invalido_recusa(self):
        for item in ({**row(), 'porta': 1}, row('invalido'), {**row(), 'extra': 1}):
            with self.assertRaises(ValueError): normalizar_linhas([item], 55439)

    def test_pid_correto_e_divergente(self):
        result = self.attest([row()])
        exigir_pid(result, 100)
        with self.assertRaises(PortaIndeterminada): exigir_pid(result, 101)
        with self.assertRaises(PortaIndeterminada): exigir_pid(self.attest([row('0.0.0.0')]), 100)

    def test_fontes_divergentes_sao_indeterminadas(self):
        result = atestar_porta(nativa=lambda port: source([row()]),
                              independente=lambda port: source())
        self.assertEqual(result['estado'], 'indeterminada')

    def test_corrida_entre_amostras_impede_start(self):
        native = Mock(side_effect=[source(), source([row()])])
        independent = Mock(side_effect=[source(), source([row()])])
        result = atestar_porta(nativa=native, independente=independent)
        self.assertEqual(result['estado'], 'indeterminada')
        with self.assertRaises(PortaIndeterminada): exigir_livre(result)

    def test_excecao_de_fonte_nao_aprova(self):
        result = atestar_porta(nativa=Mock(side_effect=PermissionError),
                              independente=lambda port: source())
        self.assertEqual(result['estado'], 'indeterminada')

    def test_bind_fechado_imediatamente_sem_listen(self):
        sock = Mock()
        sock.getsockname.return_value = ('127.0.0.1', 49152)
        self.assertEqual(bind_efemero(criar_socket=lambda: sock)['estado'], 'bind_efemero_confirmado')
        sock.bind.assert_called_once_with(('127.0.0.1', 0))
        sock.close.assert_called_once()
        sock.listen.assert_not_called()

    def test_bind_fecha_socket_tambem_na_falha(self):
        sock = Mock()
        sock.bind.side_effect = PermissionError
        self.assertEqual(bind_efemero(criar_socket=lambda: sock)['estado'], 'indeterminada')
        sock.close.assert_called_once()
        sock.listen.assert_not_called()

    def test_resultado_bind_nao_substitui_atestacao(self):
        with self.assertRaises(PortaIndeterminada): exigir_livre({'estado': 'bind_efemero_confirmado'})

    def test_erro_na_segunda_amostra_nao_preserva_aprovacao(self):
        native = Mock(side_effect=[source(), {'ok': False, 'codigo': 5}])
        result = atestar_porta(nativa=native, independente=lambda port: source())
        self.assertEqual(result['estado'], 'indeterminada')

    def test_api_estrutura_buffer_ipv4_ipv6_e_assinatura(self):
        import ctypes
        from ctypes import wintypes
        import struct
        import socket
        from types import SimpleNamespace
        payloads = {
            2: struct.pack('<I6I', 1, 2, int.from_bytes(socket.inet_aton('127.0.0.1'), 'little'),
                           socket.htons(55439), 0, 0, 100),
            23: struct.pack('<I16sII16sIIII', 1, bytes(16), 0, socket.htons(55439), bytes(16), 0, 0, 2, 101),
        }
        def call(buffer, size, ordered, af, table, reserved):
            self.assertEqual((af in (2, 23), table, reserved), (True, 3, 0))
            payload = payloads[af]
            size._obj.value = len(payload)
            if buffer is None: return 122
            ctypes.memmove(buffer, payload, len(payload))
            return 0
        f = Mock(side_effect=call)
        with patch('ctypes.WinDLL', return_value=SimpleNamespace(GetExtendedTcpTable=f)):
            result = consultar_nativa(55439)
        self.assertTrue(result['ok'])
        self.assertEqual(normalizar_linhas(result['linhas'], 55439),
                         [('127.0.0.1', 55439, 100), ('::', 55439, 101)])
        self.assertIs(f.restype, wintypes.DWORD)
        self.assertEqual(f.call_count, 4)

    def test_api_acesso_negado_e_buffer_malformado(self):
        import ctypes
        from types import SimpleNamespace
        for initial in (5, 87):
            f = Mock(return_value=initial)
            with patch('ctypes.WinDLL', return_value=SimpleNamespace(GetExtendedTcpTable=f)):
                result = consultar_nativa(55439)
            self.assertFalse(result['ok'])
            self.assertEqual(result['codigo'], initial)
            self.assertEqual(f.call_count, 1)
        def invalid(buffer, size, *args):
            size._obj.value = 4
            if buffer is None: return 122
            ctypes.memmove(buffer, b'\x01\x00\x00\x00', 4)
            return 0
        with patch('ctypes.WinDLL', return_value=SimpleNamespace(GetExtendedTcpTable=Mock(side_effect=invalid))):
            self.assertFalse(consultar_nativa(55439)['ok'])

    def test_buffer_instavel_nao_cria_retry_infinito(self):
        from types import SimpleNamespace
        def unstable(buffer, size, *args):
            size._obj.value = 4
            return 122
        f = Mock(side_effect=unstable)
        with patch('ctypes.WinDLL', return_value=SimpleNamespace(GetExtendedTcpTable=f)):
            self.assertFalse(consultar_nativa(55439)['ok'])
        self.assertEqual(f.call_count, 4)

    def test_cim_falha_ou_timeout_nao_sao_lista_vazia(self):
        import subprocess
        from types import SimpleNamespace
        cases = (SimpleNamespace(returncode=7, stdout='', stderr=''),
                 SimpleNamespace(returncode=0, stdout='{}', stderr=''))
        for case in cases:
            with patch('subprocess.run', return_value=case):
                self.assertFalse(consultar_cim(55439)['ok'])
        with patch('subprocess.run', side_effect=subprocess.TimeoutExpired('ficticio', 1)):
            self.assertFalse(consultar_cim(55439)['ok'])

    def test_cim_ambiente_sem_settings_banco_proxy_ou_profile(self):
        import os
        from types import SimpleNamespace
        with patch.dict(os.environ, {'DJANGO_SETTINGS_MODULE': 'ficticio', 'PGHOST': 'ficticio',
                                     'HTTPS_PROXY': 'ficticio', 'PSModulePath': 'ficticio'}):
            with patch('subprocess.run', return_value=SimpleNamespace(returncode=0,
                    stdout='{"ok":true,"observados":1,"linhas":[]}', stderr='')) as run:
                self.assertTrue(consultar_cim(55439)['ok'])
        env = run.call_args.kwargs['env']
        self.assertFalse(any(k in env for k in ('DJANGO_SETTINGS_MODULE', 'PGHOST', 'HTTPS_PROXY', 'PSModulePath')))
        self.assertIn('-NoProfile', run.call_args.args[0])
        self.assertNotIn('shell', run.call_args.kwargs)

    def test_porta_nao_inteira_nao_pode_compor_comando(self):
        with patch('subprocess.run') as run:
            for value in ('55439;comando', True, 0, 65536):
                for operation in (consultar_cim, consultar_nativa, atestar_porta):
                    with self.assertRaises(ValueError): operation(value)
            run.assert_not_called()

    def test_socket_real_efemero_fica_fechado_sem_listener(self):
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        result = bind_efemero(criar_socket=lambda: sock)
        self.assertIn(result['estado'], ('indeterminada', 'bind_efemero_confirmado'))
        self.assertEqual(sock.fileno(), -1)

    def test_processo_novo_sem_django_rede_banco_ou_dotenv(self):
        import os
        import subprocess
        import sys
        from homologar_assinatura_existente import ambiente_filho
        code = r'''
import sys
from core.postgresql_homologacao import impedir_arquivo_env,impedir_dotenv
impedir_arquivo_env();impedir_dotenv()
from unittest.mock import patch
from contextlib import ExitStack
def negar(*args,**kwargs):raise AssertionError('I/O proibido no teste offline.')
with ExitStack() as stack:
 for target in ('socket.socket.connect','socket.create_connection','socket.getaddrinfo',
                'psycopg2.connect','sqlite3.connect','sqlite3.dbapi2.connect',
                'requests.sessions.Session.request'):
  stack.enter_context(patch(target,side_effect=negar))
 for method in ('request','request_raw','request_stream','request_async','request_raw_async','request_stream_async'):
  stack.enter_context(patch('stripe._api_requestor._APIRequestor.'+method,side_effect=negar))
 from core.porta_homologacao_windows import atestar_porta,exigir_livre
 source=lambda port:{'ok':True,'linhas':[]}
 exigir_livre(atestar_porta(nativa=source,independente=source))
 assert not any(k=='django' or k.startswith('django.') for k in sys.modules)
 try:open('arquivo-inexistente-8v/.env')
 except PermissionError:pass
 else:raise AssertionError('Guarda dotenv ausente.')
print('processo_novo_offline_aprovado')
'''
        # O runner Django já instalou variáveis de integrações fictícias.
        # Construir outro ambiente explícito, sem repassá-las ao processo novo.
        permitidas = {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATH', 'PATHEXT',
                      'TEMP', 'TMP', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA'}
        ambiente = {k: v for k, v in os.environ.items() if k.upper() in permitidas}
        result = subprocess.run([sys.executable, '-B', '-c', code],
            env=ambiente_filho(ambiente), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, 'Processo protegido recusado; saída omitida.')
        self.assertIn('processo_novo_offline_aprovado', result.stdout)


if __name__ == '__main__':
    unittest.main()
