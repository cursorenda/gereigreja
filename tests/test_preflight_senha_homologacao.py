"""8U: subprocessos novos; nenhum runner de migrations ou conexão de banco."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


CHILD = r'''
import sys,json,os
sys.path.insert(0,os.getcwd())
from core.postgresql_homologacao import impedir_arquivo_env,impedir_dotenv
impedir_arquivo_env();impedir_dotenv()
case=sys.argv[1]
if case=='contraprova_antiga':
 os.environ['DJANGO_SETTINGS_MODULE']='core.settings_test'
 from django.contrib.auth.password_validation import validate_password
 from django.core.exceptions import AppRegistryNotReady
 try:validate_password('x')
 except AppRegistryNotReady:print(json.dumps({'erro':'AppRegistryNotReady','setup':False}))
 else:raise AssertionError('Contraprova nao reproduzida.')
 raise SystemExit(0)
assert not any(n=='django' or n.startswith('django.') for n in sys.modules)
from core.preflight_senha_homologacao import InicializacaoSenhaProtegida,PreflightRecusado
if case in ('settings_herdado','libpq_herdado'):
 os.environ['DJANGO_SETTINGS_MODULE' if case=='settings_herdado' else 'PGHOST']='valor-proibido-ficticio'
 try:
  with InicializacaoSenhaProtegida():pass
 except PreflightRecusado:
  assert 'django' not in sys.modules
  print(json.dumps({'recusado':True,'django_importado':False}))
 else:raise AssertionError('Ambiente inseguro aceito.')
 raise SystemExit(0)
runtime=InicializacaoSenhaProtegida()
with runtime:
 from django.apps import apps
 from django.conf import settings
 assert apps.ready and runtime.setup_calls==1
 assert settings.SETTINGS_MODULE=='core.settings_test_postgresql'
 assert settings.USE_I18N and settings.DATABASES['default']['NAME']=='p313_a63388b04844_test'
 if case=='valida':result=runtime.validar_dupla('DescartavelComplexa!8U_az9','DescartavelComplexa!8U_az9')
 elif case=='invalida':result=runtime.validar_dupla('x','x')
 elif case=='divergente':result=runtime.validar_dupla('DescartavelComplexa!8U_az9','DescartavelComplexa!8U_az9 ')
 elif case=='vazia':result=runtime.validar_dupla('','')
 elif case=='guardas':
  import socket,sqlite3,psycopg2,requests,stripe
  from unittest.mock import patch
  from django.db import connection
  with patch.object(psycopg2,'_connect',side_effect=AssertionError('Driver C nao pode ser chamado.')) as cdriver,patch.object(requests.sessions.Session,'send',side_effect=AssertionError('HTTP real nao pode ser chamado.')) as http:
   operations=[lambda:socket.create_connection(('destino.invalid',443)),lambda:psycopg2.connect(host='127.0.0.1',port=1),lambda:sqlite3.connect(':memory:'),lambda:connection.ensure_connection(),lambda:requests.get('https://destino.invalid'),lambda:stripe.Customer.create()]
   for op in operations:
    try:op()
    except PreflightRecusado:pass
    else:raise AssertionError('Guarda ausente.')
   assert cdriver.call_count==http.call_count==0
  result={'valida':False,'codigos':['guardas_confirmadas']}
 elif case=='dotenv':
  import tempfile
  from pathlib import Path
  target=Path(tempfile.gettempdir())/'arquivo-inexistente-8u-auditoria'/'.env'
  try:target.open('r')
  except PermissionError:pass
  else:raise AssertionError('Leitura dotenv nao bloqueada.')
  result={'valida':False,'codigos':['dotenv_bloqueado']}
 elif case=='setup_unico':
  from unittest.mock import patch
  import django
  with patch.object(django,'setup',side_effect=AssertionError('Segundo setup proibido.')) as again:
   try:runtime.__enter__()
   except PreflightRecusado:pass
   else:raise AssertionError('Reentrada aceita.')
   assert again.call_count==0
  result=runtime.validar('DescartavelComplexa!8U_az9')
 elif case=='sem_gravacao':
  from unittest.mock import patch
  from django.contrib.auth.models import User
  with patch.object(User,'save',side_effect=AssertionError('Nao salvar usuario.')) as save,patch.object(User,'set_password',side_effect=AssertionError('Nao redefinir senha.')) as setpass:
   result=runtime.validar_dupla('DescartavelComplexa!8U_az9','DescartavelComplexa!8U_az9')
   assert save.call_count==setpass.call_count==0
 else:raise AssertionError('Caso nao catalogado.')
 print(json.dumps({'resultado':result,'inicializacao':runtime.diagnostico()},ensure_ascii=True))
'''


class PreflightSenhaProcessoNovoTests(unittest.TestCase):
    def child(self, case):
        from homologar_assinatura_existente import ambiente_filho
        env = ambiente_filho(os.environ)
        result = subprocess.run([sys.executable, '-B', '-c', CHILD, case],
            cwd=Path(__file__).resolve().parents[1], env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=40)
        # Falhas não imprimem stdout/stderr, traceback ou valores descartáveis.
        self.assertEqual(result.returncode, 0, 'Processo offline falhou; saída omitida.')
        lines = [line for line in result.stdout.splitlines() if line.startswith('{')]
        self.assertTrue(bool(lines), 'Recibo sanitizado ausente.')
        payload = json.loads(lines[-1])
        for value in ('DescartavelComplexa!8U_az9', 'valor-proibido-ficticio'):
            self.assertTrue(value not in result.stdout and value not in result.stderr,
                            'Valor de entrada exposto; saída omitida.')
        return payload

    def test_contraprova_antiga_em_processo_sem_setup(self):
        self.assertEqual(self.child('contraprova_antiga')['erro'], 'AppRegistryNotReady')

    def test_setup_protegido_precede_validacao_valida(self):
        result = self.child('valida')
        self.assertTrue(result['resultado']['valida'])
        self.assertEqual(result['inicializacao']['setup_calls'], 1)
        self.assertTrue(result['inicializacao']['apps_ready'])
        self.assertEqual(result['inicializacao']['bloqueios'], [])

    def test_senha_invalida_preserva_codigo_real_sem_erro_de_registry(self):
        result = self.child('invalida')['resultado']
        self.assertFalse(result['valida'])
        self.assertIn('password_too_short', result['codigos'])

    def test_confirmacao_divergente_recusada(self):
        self.assertEqual(self.child('divergente')['resultado']['codigos'], ['confirmacao_divergente'])

    def test_entrada_vazia_recusada(self):
        self.assertEqual(self.child('vazia')['resultado']['codigos'], ['entrada_vazia'])

    def test_guarda_postgresql_rede_stripe_e_sqlite(self):
        self.assertEqual(self.child('guardas')['resultado']['codigos'], ['guardas_confirmadas'])

    def test_dotenv_recusado_antes_de_leitura(self):
        self.assertEqual(self.child('dotenv')['resultado']['codigos'], ['dotenv_bloqueado'])

    def test_settings_herdado_e_libpq_nao_sao_aceitos(self):
        for case in ('settings_herdado', 'libpq_herdado'):
            with self.subTest(case=case):self.assertTrue(self.child(case)['recusado'])

    def test_django_nao_e_inicializado_novamente(self):
        self.assertEqual(self.child('setup_unico')['inicializacao']['setup_calls'], 1)

    def test_nenhuma_gravacao_de_senha(self):
        self.assertTrue(self.child('sem_gravacao')['resultado']['valida'])
