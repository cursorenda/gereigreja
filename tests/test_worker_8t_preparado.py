"""8AB: barreiras e worker em processos novos, sem senha de usuário real."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from core.adaptadores_coordenacao_offline import AdaptadorPostgreSQLPreparado, ExecucaoRealBloqueada


class BarreiraOperacionalTests(unittest.TestCase):
    def test_todas_entradas_do_adaptador_bloqueiam_antes_de_processos(self):
        adapter = AdaptadorPostgreSQLPreparado()
        folder = Path(tempfile.mkdtemp(prefix='gereigreja-8ab-barreira-'))
        with patch('subprocess.Popen', return_value=SimpleNamespace(pid=999, wait=lambda timeout: 0)) as popen:
            for index, args in enumerate((['pg_ctl','start'],['pg_ctl','stop'],['postgres'],['cmd','/c','pg_ctl start'])):
                with self.subTest(index=index), self.assertRaises(ExecucaoRealBloqueada):
                    adapter.executor_previsto(args, {}, folder / f'nao-criar-{index}.log')
            popen.assert_not_called()
        self.assertEqual(list(folder.iterdir()), [])

    def test_parse_env_e_json_nao_habilitam_execucao(self):
        adapter = AdaptadorPostgreSQLPreparado()
        with patch.dict(os.environ, {'AUTORIZAR_PG':'true','MODO_TESTE':'0'}):
            for value in (None, '', 'start', 'stop', {'autorizar':True}, '{"autorizar":true}', ['restart']):
                with self.subTest(tipo=type(value).__name__), self.assertRaises(ExecucaoRealBloqueada):
                    adapter.executar(value)

    def test_contrato_worker_nao_aceita_bool_como_identificador(self):
        from core.worker_8t_preparado import Worker8TPreparado
        conn=SimpleNamespace(settings_dict={'ENGINE':'core.postgresql_homologacao_backend',
             'NAME':'p313_a63388b04844_test','HOST':'127.0.0.1','PORT':'55439','USER':'p313_test'})
        evidence={'conexao_id':id(conn),'cluster':'7714408141576184216',
                  'estado':'OPERACAO_AUTORIZADA','settings':'core.settings_test_postgresql','ids':(True,1,1)}
        with self.assertRaises(ExecucaoRealBloqueada):Worker8TPreparado().exigir_conexao_atestada(conn,evidence)


CHILD = r'''
import os,sys,json
sys.path.insert(0,os.getcwd())
from core.postgresql_homologacao import impedir_arquivo_env,impedir_dotenv
impedir_arquivo_env();impedir_dotenv()
from core.worker_8t_preparado import Worker8TPreparado
worker=Worker8TPreparado()
case=sys.argv[1]
if case=='import':
 assert 'django' not in sys.modules
 assert not any(hasattr(worker,x) for x in ('start','stop','iniciar','encerrar','connect'))
 from unittest.mock import patch
 from core.adaptadores_coordenacao_offline import ExecucaoRealBloqueada
 with patch('getpass.getpass',side_effect=AssertionError('Entrada proibida.')) as reader,patch('subprocess.Popen',side_effect=AssertionError('Processo proibido.')):
  for operation in (worker.executar,worker.solicitar_senha):
   try:operation()
   except ExecucaoRealBloqueada:pass
   else:raise AssertionError('Worker operacional liberado.')
  reader.assert_not_called()
 print(json.dumps({'bloqueado':True}));raise SystemExit(0)
if case=='ids':
 from core.adaptadores_coordenacao_offline import ExecucaoRealBloqueada
 for ids in ((2,1,1),(1,2,1),(1,1,2),(True,1,1)):
  try:worker.validar_descartavel('Descartavel!AB_az9','Descartavel!AB_az9',ids=ids)
  except ExecucaoRealBloqueada:pass
  else:raise AssertionError('Escopo indevido.')
 assert 'django' not in sys.modules
 print(json.dumps({'ids_recusados':True}));raise SystemExit(0)
first='Descartavel!AB_az9'
second=first
if case=='fraca':first=second='x'
if case=='divergente':second+=' '
result=worker.validar_descartavel(first,second)
assert result['inicializacao']['setup_calls']==1
assert result['inicializacao']['apps_ready'] and result['inicializacao']['bloqueios']==[]
print(json.dumps(result))
'''


class Worker8TProcessoNovoTests(unittest.TestCase):
    def run_case(self, case):
        from homologar_assinatura_existente import ambiente_filho
        basic = {k: v for k, v in os.environ.items() if k.upper() in
                 {'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','COMSPEC','LOCALAPPDATA','USERPROFILE'}}
        r = subprocess.run([sys.executable,'-B','-c',CHILD,case],env=ambiente_filho(basic),
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=40)
        self.assertEqual(r.returncode,0,'Processo do worker recusado; entrada omitida.')
        self.assertNotIn('Descartavel!AB_az9',r.stdout+r.stderr)
        return json.loads([x for x in r.stdout.splitlines() if x.startswith('{')][-1])

    def test_importacao_sem_django_entrada_ou_operacao(self):self.assertTrue(self.run_case('import')['bloqueado'])
    def test_ids_fixos_antes_de_setup(self):self.assertTrue(self.run_case('ids')['ids_recusados'])
    def test_validacao_real_depois_setup(self):self.assertTrue(self.run_case('valida')['validacao']['valida'])
    def test_rejeicao_real_preservada(self):self.assertIn('password_too_short',self.run_case('fraca')['validacao']['codigos'])
    def test_confirmacao_exata_sem_trim(self):self.assertEqual(self.run_case('divergente')['validacao']['codigos'],['confirmacao_divergente'])
