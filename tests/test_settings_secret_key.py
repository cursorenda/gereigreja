"""Configuração em processos novos, sem dotenv, credenciais ou conexões reais."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
# Dado público e fictício; não corresponde a credencial de ambiente algum.
CHAVE_FICTICIA = 'Somente-Teste-Isolado-SECRET-KEY-0123456789-ABCDEFGHIJKLMNOPQRSTUVWXYZ'
CHILD = r'''
import importlib, json, os, sys
from unittest.mock import patch
from core.postgresql_homologacao import impedir_arquivo_env, impedir_dotenv
impedir_arquivo_env(); impedir_dotenv()
from django.core.exceptions import ImproperlyConfigured
from django.db.backends.base.base import BaseDatabaseWrapper
def negar(*args, **kwargs):
    raise AssertionError('Acesso proibido no teste isolado')
with patch.object(BaseDatabaseWrapper, 'ensure_connection', side_effect=negar) as banco, \
     patch('psycopg2.connect', side_effect=negar) as driver, \
     patch('socket.socket.connect', side_effect=negar) as rede, \
     patch('socket.create_connection', side_effect=negar) as conexao:
    try:
        module = importlib.import_module(TARGET)
        import django
        django.setup()
        from django.conf import settings
        # Apenas comparações, nunca o valor da chave nas saídas.
        result = {'aceito': True, 'chave_preservada': module.SECRET_KEY == EXPECTED,
                  'engine': settings.DATABASES['default']['ENGINE'],
                  'banco_memoria': settings.DATABASES['default']['NAME'] == ':memory:'}
    except ImproperlyConfigured as error:
        if UNHANDLED:
            raise
        result = {'aceito': False, 'tipo': type(error).__name__, 'mensagem': str(error)}
    assert not any(x.called for x in (banco, driver, rede, conexao))
    result['conexoes'] = 0
    print(json.dumps(result))
'''


class SecretKeyProcessoIsoladoTests(unittest.TestCase):
    def executar(self, chave=None, *, target='core.settings', debug=False, selector=None,
                 traceback_esperado=False):
        # Não copiar credenciais/integrações herdadas para o processo filho.
        env = {k: os.environ[k] for k in ('SYSTEMROOT', 'WINDIR', 'COMSPEC', 'PATH',
               'USERPROFILE', 'LOCALAPPDATA', 'TEMP', 'TMP') if k in os.environ}
        env.update(DJANGO_SETTINGS_MODULE=selector or target, DJANGO_DEBUG=str(debug),
                   gereigreja_email_password='FicticioSomenteParaImportarSettings',
                   PYTHONIOENCODING='utf-8')
        if chave is not None:
            env['DJANGO_SECRET_KEY'] = chave
        if target in ('core.settings_test_postgresql', 'core.settings_stripe_homologacao'):
            env.update(GEREIGREJA_P313_CONFIRMAR='AUTORIZO_CLUSTER_DESCARTAVEL_P313',
                       GEREIGREJA_P313_RUN_ID='012345abcdef',
                       GEREIGREJA_P313_CLUSTER_ID='1234567890123456789',
                       GEREIGREJA_STRIPE_HOMOLOGACAO='SOMENTE_TEST_MODE')
        # O ambiente local existente fornece sua própria chave pública de desenvolvimento.
        expected = chave if target == 'core.settings' else 'gereigreja-local-only-not-for-production'
        code = ('TARGET=' + repr(target) + '\nEXPECTED=' + repr(expected)
                + '\nUNHANDLED=' + repr(traceback_esperado) + '\n' + CHILD)
        result = subprocess.run([sys.executable, '-B', '-c', code], cwd=ROOT, env=env,
                                capture_output=True, text=True, encoding='utf-8', timeout=40)
        if chave:
            self.assertNotIn(chave, result.stdout)
            self.assertNotIn(chave, result.stderr)
        if traceback_esperado:
            self.assertEqual(result.returncode, 1)
            self.assertIn('ImproperlyConfigured', result.stderr)
            self.assertIn('DJANGO_SECRET_KEY ausente ou insegura para este ambiente.', result.stderr)
            self.assertNotIn('Acesso proibido no teste isolado', result.stderr)
            return {'traceback_sanitizado': True}
        self.assertNotIn('Traceback', result.stderr)
        self.assertEqual(result.returncode, 0, 'Filho isolado não concluiu o contrato sanitizado.')
        evidence = json.loads(result.stdout)
        self.assertEqual(evidence['conexoes'], 0)
        return evidence

    def recusada(self, chave=None, **kwargs):
        result = self.executar(chave, **kwargs)
        self.assertFalse(result['aceito'])
        self.assertEqual(result['tipo'], 'ImproperlyConfigured')
        self.assertEqual(result['mensagem'], 'DJANGO_SECRET_KEY ausente ou insegura para este ambiente.')

    def test_producao_sem_chave_debug_false_recusada(self):
        self.recusada()

    def test_debug_true_nao_libera_producao_sem_chave(self):
        self.recusada(debug=True)

    def test_chave_vazia_recusada(self):
        self.recusada('')

    def test_chave_so_espacos_recusada(self):
        self.recusada(' ' * 64)

    def test_padrao_django_inseguro_recusado(self):
        self.recusada('django-insecure-' + CHAVE_FICTICIA)

    def test_traceback_nao_tratado_nao_expoe_a_chave(self):
        result = self.executar('django-insecure-' + CHAVE_FICTICIA, traceback_esperado=True)
        self.assertTrue(result['traceback_sanitizado'])

    def test_chave_curta_recusada(self):
        self.recusada('ficticia-curta')

    def test_chave_trivial_recusada(self):
        self.recusada('x' * 64)

    def test_chave_local_nao_pode_ser_usada_em_producao(self):
        self.recusada('gereigreja-local-only-not-for-production', debug=True)

    def test_seletor_local_sem_cadeia_de_importacao_nao_libera_chave_fraca(self):
        self.recusada('ficticia-curta', selector='core.settings_local')

    def test_selecao_produtiva_explicita_nao_recebe_excecao_local(self):
        self.recusada(target='core.settings_local', selector='core.settings')

    def test_chave_ficticia_forte_aceita_sem_alterar_valor(self):
        result = self.executar(CHAVE_FICTICIA)
        self.assertTrue(result['aceito'])
        self.assertTrue(result['chave_preservada'])

    def test_limite_de_50_caracteres_do_django_e_preservado(self):
        result = self.executar(CHAVE_FICTICIA[:50])
        self.assertTrue(result['aceito'])
        self.assertTrue(result['chave_preservada'])

    def test_unicode_e_espacos_em_chave_adequada_nao_sao_normalizados(self):
        result = self.executar('  ' + CHAVE_FICTICIA + '-áÇ漢字  ')
        self.assertTrue(result['aceito'])
        self.assertTrue(result['chave_preservada'])

    def test_local_legitimo_preservado(self):
        result = self.executar(target='core.settings_local')
        self.assertTrue(result['aceito'])
        self.assertTrue(result['chave_preservada'])
        self.assertEqual(result['engine'], 'django.db.backends.sqlite3')

    def test_settings_test_preservado(self):
        result = self.executar(target='core.settings_test')
        self.assertTrue(result['aceito'])
        self.assertTrue(result['banco_memoria'])

    def test_settings_test_migrations_importa_sem_executar_migrations(self):
        result = self.executar(target='core.settings_test_migrations')
        self.assertTrue(result['aceito'])
        self.assertTrue(result['banco_memoria'])

    def test_homologacao_postgresql_importa_sem_conectar(self):
        result = self.executar(target='core.settings_test_postgresql')
        self.assertTrue(result['aceito'])
        self.assertEqual(result['engine'], 'core.postgresql_homologacao_backend')

    def test_homologacao_stripe_importa_sem_conectar(self):
        result = self.executar(target='core.settings_stripe_homologacao')
        self.assertTrue(result['aceito'])
        self.assertEqual(result['engine'], 'core.postgresql_homologacao_backend')
