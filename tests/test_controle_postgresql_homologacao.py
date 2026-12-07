"""P3.15D.8J: mocks e Python descartável, nunca executar binários PostgreSQL."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from unittest.mock import Mock

import homologar_assinatura_existente as p


@contextmanager
def area_preservada(prefix):
    # Evidências sintéticas fora do repositório; sem limpeza automática.
    yield tempfile.mkdtemp(prefix=prefix)


class ControlePostgreSQLFalsoTests(unittest.TestCase):
    def setUp(self):
        self.eventos = []

    def offline(self):
        return {'cluster': p.CLUSTER, 'data': p.ROOT + r'\data', 'estado': 'shut down',
                'pid_arquivo': None, 'pid_windows': None, 'pid_porta': None, 'pg_ctl_status': 3}

    def ativo(self):
        return {**self.offline(), 'estado': 'in production', 'pid_arquivo': 12345,
                'pid_windows': 12345, 'pid_porta': 12345, 'pg_ctl_status': 0,
                'executavel': r'C:\Program Files\PostgreSQL\17\bin\postgres.exe',
                'inicio_processo': 'geracao-ficticia-1', 'endereco': '127.0.0.1', 'porta': 55439}

    def controle(self):
        return p.ControlePostgreSQLPreparado(self.eventos.append)

    def iniciar(self, controller):
        controller.iniciar(self.offline(), Mock(return_value=0), Mock(return_value=self.ativo()),
                           autorizacao=p.AUTORIZACAO_CONTROLE)

    def test_captura_pid_do_postmaster_e_nao_pid_do_pg_ctl(self):
        controller = self.controle()
        self.iniciar(controller)
        self.assertEqual(controller.pid, 12345)
        self.assertEqual(controller.estado, 'ativo')
        self.assertEqual(self.eventos[0]['estado'], 'inicio_pendente')

    def test_encerramento_controlado_exige_todas_as_provas(self):
        controller = self.controle()
        self.iniciar(controller)
        executar = Mock(return_value=0)
        controller.encerrar(self.ativo(), executar, Mock(return_value=self.offline()))
        executar.assert_called_once_with('stop_fast')
        self.assertEqual(controller.estado, 'encerrado')

    def test_timeout_preserva_intencao_e_proibe_reinicio(self):
        controller = self.controle()
        executar = Mock(side_effect=subprocess.TimeoutExpired('falso', 1))
        with self.assertRaises(subprocess.TimeoutExpired):
            controller.iniciar(self.offline(), executar, Mock(), autorizacao=p.AUTORIZACAO_CONTROLE)
        self.assertEqual(controller.estado, 'incerto')
        second = Mock()
        with self.assertRaises(RuntimeError):
            controller.iniciar(self.offline(), second, Mock(), autorizacao=p.AUTORIZACAO_CONTROLE)
        second.assert_not_called()
        self.assertEqual(self.eventos[-1]['estado'], 'incerto')

    def test_falha_pg_ctl_nao_dispara_nova_tentativa_ou_stop(self):
        controller = self.controle()
        execute = Mock(return_value=1)
        with self.assertRaises(RuntimeError):
            controller.iniciar(self.offline(), execute, Mock(return_value=self.ativo()),
                               autorizacao=p.AUTORIZACAO_CONTROLE)
        self.assertEqual(controller.estado, 'incerto')
        self.assertEqual(controller.pid, 12345)
        execute.assert_called_once_with('start')

    def test_pid_ou_geracao_divergente_impede_sinal(self):
        for key, value in (('pid_windows', 99999), ('inicio_processo', 'outro-processo'),
                           ('executavel', r'C:\outro\postgres.exe'), ('pid_porta', 99999)):
            with self.subTest(key=key):
                controller = self.controle()
                self.iniciar(controller)
                execute = Mock()
                with self.assertRaises(RuntimeError):
                    controller.encerrar({**self.ativo(), key: value}, execute, Mock())
                execute.assert_not_called()

    def test_processo_encerrado_inesperadamente_nao_e_shut_down(self):
        controller = self.controle()
        self.iniciar(controller)
        execute = Mock()
        with self.assertRaises(RuntimeError):
            controller.encerrar({**self.offline(), 'estado': 'in production'}, execute, Mock())
        execute.assert_not_called()
        self.assertEqual(controller.estado, 'incerto')

    def test_estado_incerto_anterior_nao_autoriza_recuperacao(self):
        controller = self.controle()
        execute = Mock()
        with self.assertRaises(RuntimeError):
            controller.iniciar({**self.offline(), 'estado': 'in production', 'pid_arquivo': 30268},
                               execute, Mock(), autorizacao=p.AUTORIZACAO_CONTROLE)
        execute.assert_not_called()

    def test_pg_ctl_status_contraditorio_impede_sinal(self):
        controller = self.controle()
        self.iniciar(controller)
        execute = Mock()
        with self.assertRaises(RuntimeError):
            controller.encerrar({**self.ativo(), 'pg_ctl_status': 3}, execute, Mock())
        execute.assert_not_called()

    def test_stop_falho_nao_e_reportado_como_encerramento_limpo(self):
        controller = self.controle()
        self.iniciar(controller)
        with self.assertRaises(RuntimeError):
            controller.encerrar(self.ativo(), Mock(return_value=1), Mock(return_value=self.offline()))
        self.assertEqual(controller.estado, 'incerto')

    def test_sem_autorizacao_nenhum_processo(self):
        execute = Mock()
        with self.assertRaises(RuntimeError):
            self.controle().iniciar(self.offline(), execute, Mock(), autorizacao='')
        execute.assert_not_called()

    def test_interrupcao_preserva_journal_sem_repetir(self):
        controller = self.controle()
        execute = Mock(side_effect=KeyboardInterrupt)
        with self.assertRaises(KeyboardInterrupt):
            controller.iniciar(self.offline(), execute, Mock(), autorizacao=p.AUTORIZACAO_CONTROLE)
        self.assertEqual([e['estado'] for e in self.eventos], ['inicio_pendente', 'incerto'])
        execute.assert_called_once_with('start')

    def test_stop_zero_sem_shut_down_nao_e_sucesso(self):
        controller = self.controle()
        self.iniciar(controller)
        with self.assertRaises(RuntimeError):
            controller.encerrar(self.ativo(), Mock(return_value=0),
                Mock(return_value={**self.offline(), 'estado': 'in production'}))
        self.assertEqual(controller.estado, 'incerto')


class FerramentaSemPipesTests(unittest.TestCase):
    def test_interrupcao_na_espera_nao_perde_referencia(self):
        with area_preservada(prefix='p315d8j-interromper-') as temp:
            proc = Mock(pid=789)
            proc.wait.side_effect = KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt) as caught:
                p.executar_ferramenta_sem_pipes(['falso'], {}, Path(temp) / 'saida.log',
                    popen=Mock(return_value=proc))
            self.assertIs(caught.exception.processo_controlador, proc)
            proc.kill.assert_not_called()
            proc.terminate.assert_not_called()

    def test_handles_log_e_referencia_preservados_no_timeout(self):
        with area_preservada(prefix='p315d8j-fake-') as temp:
            log = Path(temp) / 'controle.log'
            proc = Mock(pid=456)
            proc.wait.side_effect = subprocess.TimeoutExpired('falso', 1)
            factory = Mock(return_value=proc)
            result = p.executar_ferramenta_sem_pipes(['executavel-falso'], {}, log,
                timeout=1, popen=factory)
            self.assertTrue(result['incerto'])
            self.assertIs(result['processo'], proc)
            proc.kill.assert_not_called()
            proc.terminate.assert_not_called()
            kwargs = factory.call_args.kwargs
            self.assertNotEqual(kwargs['stdout'], subprocess.PIPE)
            self.assertEqual(kwargs['stderr'], subprocess.STDOUT)
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
            self.assertTrue(kwargs['close_fds'])
            self.assertTrue(log.exists())

    def test_descendente_com_handle_nao_prende_retorno_do_pai(self):
        with area_preservada(prefix='p315d8j-descendente-') as temp:
            root = Path(temp)
            release, done = root / 'liberar', root / 'concluido'
            child = ('import pathlib,time; r=pathlib.Path(' + repr(str(release)) + '); '
                'd=pathlib.Path(' + repr(str(done)) + '); end=time.monotonic()+5; '
                '\nwhile not r.exists() and time.monotonic()<end: time.sleep(.01)\n'
                'd.touch(); print("DESCENDENTE_TERMINOU",flush=True)')
            parent = 'import subprocess,sys; subprocess.Popen([sys.executable,"-c",' + repr(child) + ']); print("PAI_TERMINOU",flush=True)'
            try:
                result = p.executar_ferramenta_sem_pipes([sys.executable, '-c', parent],
                    p.ambiente_filho({key: os.environ[key] for key in ('SystemRoot', 'TEMP', 'TMP') if key in os.environ}),
                    root / 'saida.log', timeout=3)
                self.assertFalse(result['incerto'])
                self.assertEqual(result['codigo'], 0)
                self.assertFalse(done.exists(), 'O pai deveria retornar antes de liberar o descendente.')
            finally:
                release.touch()
                end = time.monotonic() + 6
                while not done.exists() and time.monotonic() < end:
                    time.sleep(.01)
            self.assertTrue(done.exists())

    def test_log_existente_nao_e_sobrescrito(self):
        with area_preservada(prefix='p315d8j-preservar-') as temp:
            log = Path(temp) / 'existente.log'
            log.write_text('evidencia anterior', encoding='utf-8')
            factory = Mock()
            with self.assertRaises(FileExistsError):
                p.executar_ferramenta_sem_pipes(['falso'], {}, log, popen=factory)
            factory.assert_not_called()
            self.assertEqual(log.read_text(encoding='utf-8'), 'evidencia anterior')
