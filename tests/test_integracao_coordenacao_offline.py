"""8AA: planos e contratos sem processos PostgreSQL, conexão ou credenciais."""
import unittest
from unittest.mock import patch
from core.adaptadores_coordenacao_offline import (
    AdaptadorPostgreSQLPreparado, ContratoDjango8T, ExecucaoRealBloqueada,
)
import homologar_assinatura_existente as existente


class AdaptadoresCoordenacaoTests(unittest.TestCase):
    def test_executor_existente_reutilizado_mas_nunca_acionado(self):
        adapter = AdaptadorPostgreSQLPreparado()
        # 8AB fecha a referência pública que antes permitia contornar executar().
        self.assertEqual(adapter.mecanismo_reutilizado,
                         'homologar_assinatura_existente.executar_ferramenta_sem_pipes')
        with self.assertRaises(ExecucaoRealBloqueada): adapter.executor_previsto()
        with patch.object(existente, 'executar_ferramenta_sem_pipes') as runner:
            with self.assertRaises(ExecucaoRealBloqueada): adapter.executar('start')
            with self.assertRaises(ExecucaoRealBloqueada): adapter.executar('stop_fast')
            runner.assert_not_called()

    def test_plano_start_stop_nao_chama_supervisor_autonomo(self):
        adapter = AdaptadorPostgreSQLPreparado()
        start = adapter.plano('start')
        stop = adapter.plano('stop_fast')
        self.assertEqual(start[0], r'C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe')
        self.assertEqual(start[1], 'start')
        self.assertIn('-h 127.0.0.1 -p 55439', start)
        self.assertEqual(stop[1], 'stop')
        self.assertIn('fast', stop)
        self.assertFalse(any('redefinir_8t' in value for value in (*start, *stop)))
        for action in ('reset', 'recover', 'kill', 'restart'):
            with self.assertRaises(ValueError): adapter.plano(action)

    def test_validacao_processual_reutiliza_controle_existente_sem_decisao(self):
        adapter = AdaptadorPostgreSQLPreparado()
        observation = {'cluster': existente.CLUSTER, 'data': existente.ROOT + r'\data',
            'estado': 'shut down', 'pid_arquivo': None, 'pid_windows': None,
            'pid_porta': None, 'pg_ctl_status': 3}
        with (patch.object(existente.ControlePostgreSQLPreparado, 'iniciar') as start,
              patch.object(existente.ControlePostgreSQLPreparado, 'encerrar') as stop):
            self.assertTrue(adapter.validar_observacao(observation, ativo=False))
            start.assert_not_called(); stop.assert_not_called()

    def test_pid_booleano_ou_observacao_malformada_nao_sao_identidade(self):
        adapter = AdaptadorPostgreSQLPreparado()
        self.assertFalse(adapter.validar_observacao(None, ativo=True))
        self.assertFalse(adapter.validar_observacao({'pid_arquivo':True}, ativo=True))

    def test_identidade_online_reutiliza_consulta_corrigida_em_memoria(self):
        adapter = AdaptadorPostgreSQLPreparado()
        row = (existente.DB, 'p313_test', '127.0.0.1', 55439,
               existente.ROOT + r'\data', existente.CLUSTER)
        self.assertEqual(adapter.validar_resultado_online(row, '17.6')['resultado'], 'aceito')
        for index, value in ((0, 'outro'), (1, 'outra'), (2, '::1'), (3, 1),
                             (4, r'C:\outro'), (5, '0000000000000000000')):
            wrong = list(row); wrong[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                adapter.validar_resultado_online(tuple(wrong), '17.6')
        with self.assertRaises(ValueError): adapter.validar_resultado_online(row, '17.7')

    def test_contrato_django_sem_ciclo_de_vida_ou_entrada_de_senha(self):
        contract = ContratoDjango8T()
        self.assertEqual((contract.usuario, contract.perfil, contract.ministerio), (1, 1, 1))
        self.assertEqual(contract.settings, 'core.settings_test_postgresql')
        for method in ('iniciar', 'encerrar', 'start', 'stop', 'connect', 'receber_senha'):
            self.assertFalse(hasattr(contract, method))
        with self.assertRaises(ExecucaoRealBloqueada): contract.executar()

    def test_importacao_em_processo_novo_nao_inicializa_django(self):
        import os, subprocess, sys
        env = existente.ambiente_filho({k: v for k, v in os.environ.items()
            if k.upper() in {'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','COMSPEC'}})
        code = '''
from core.postgresql_homologacao import impedir_arquivo_env,impedir_dotenv
impedir_arquivo_env();impedir_dotenv()
import sys
from unittest.mock import patch
with patch('subprocess.Popen',side_effect=AssertionError('processo proibido')), patch('socket.socket.connect',side_effect=AssertionError('rede proibida')):
 import core.adaptadores_coordenacao_offline
 assert not any(k=='django' or k.startswith('django.') for k in sys.modules)
'''
        r = subprocess.run([sys.executable, '-B', '-c', code], env=env,
                           capture_output=True, timeout=25)
        self.assertEqual(r.returncode, 0, 'Importação offline recusada.')

    def test_conexao_recebida_deve_ser_a_mesma_atestada_e_protegida(self):
        from types import SimpleNamespace
        conn = SimpleNamespace(settings_dict={'ENGINE':'core.postgresql_homologacao_backend',
            'NAME':existente.DB,'HOST':'127.0.0.1','PORT':'55439','USER':'p313_test'})
        evidence = {'conexao_id':id(conn),'cluster':existente.CLUSTER,
            'estado':'OPERACAO_AUTORIZADA','settings':'core.settings_test_postgresql','ids':(1,1,1)}
        contract = ContratoDjango8T()
        contract.exigir_conexao_atestada(conn, evidence)
        for key,value in (('conexao_id',0),('cluster','outro'),('estado','PORTA_ATESTADA'),
                          ('settings','core.settings'),('ids',(2,1,1))):
            wrong = dict(evidence);wrong[key]=value
            with self.subTest(key=key), self.assertRaises(ExecucaoRealBloqueada):
                contract.exigir_conexao_atestada(conn, wrong)
        conn.settings_dict['HOST']='externo.invalid'
        with self.assertRaises(ExecucaoRealBloqueada): contract.exigir_conexao_atestada(conn,evidence)


class FalhasPowerShellAATests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os,json,subprocess
        from pathlib import Path
        from tests.test_coordenacao_powershell_manual import HARNESS,SCRIPT
        extension = r'''
$extra=@();$script:Case='ok';$original=$adapters.Online
foreach($field in @('RunId','Cluster','Versao','Data','Host','Porta','Banco','Role')) {
 $script:WrongField=$field;$bad=$adapters.PSObject.Copy()
 $bad.Online={$r=& $original;if($script:WrongField -eq 'Porta'){$r.Porta=1}else{$r.($script:WrongField)='divergente'};return $r}
 $script:Starts=0;$script:Stops=0;$script:Ops=0
 $r=Invoke-GICoordSimulation $bad
 $extra+=[pscustomobject]@{caso=$field;result=$r;starts=$script:Starts;stops=$script:Stops;ops=$script:Ops}
}
foreach($case in @('interrupcao_antes','interrupcao_start','processo_encerrou')) {
 $bad=$adapters.PSObject.Copy()
 if($case -eq 'interrupcao_antes'){$bad.Intent={throw [OperationCanceledException]::new()}}
 if($case -eq 'interrupcao_start'){$bad.Start={$script:Starts++;throw [OperationCanceledException]::new()}}
 if($case -eq 'processo_encerrou'){$bad.Identify={return $null}}
 $script:Starts=0;$script:Stops=0;$script:Ops=0
 $r=Invoke-GICoordSimulation $bad
 $extra+=[pscustomobject]@{caso=$case;result=$r;starts=$script:Starts;stops=$script:Stops;ops=$script:Ops}
}
$ctx=New-GICoordContext;$ctx.State='DESCONHECIDO';$rejected=$false
try{Move-GICoordState $ctx 'OPERACAO_AUTORIZADA' $null}catch{$rejected=$true}
$extra+=[pscustomobject]@{caso='estado_desconhecido';rejeitado=$rejected}
$extra|ConvertTo-Json -Compress -Depth 9
'''
        code = HARNESS.replace('$results|ConvertTo-Json -Compress -Depth 10',extension)
        code = code.replace('__SCRIPT__',str(SCRIPT).replace("'","''"))
        exe=Path(os.environ['SYSTEMROOT'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP','COMSPEC'}}
        r=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',code],env=env,
                         capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=35)
        if r.returncode or r.stderr.strip():raise AssertionError('Falha no harness offline: '+r.stderr[-1200:])
        cls.results={x['caso']:x for x in json.loads(r.stdout)}

    def test_interrupcoes_sem_pid_nao_autorizam_stop(self):
        for case,starts in (('interrupcao_antes',0),('interrupcao_start',1),('processo_encerrou',1)):
            r=self.results[case]
            self.assertEqual((r['starts'],r['stops'],r['ops']),(starts,0,0))
            self.assertFalse(r['result']['Aprovado'])

    def test_estado_desconhecido_recusado(self):
        self.assertTrue(self.results['estado_desconhecido']['rejeitado'])


def _identity_case(field):
    def test(self):
        r=self.results[field]
        self.assertFalse(r['result']['Aprovado'])
        self.assertEqual((r['starts'],r['stops'],r['ops']),(1,1,0))
    return test


for _field in ('RunId','Cluster','Versao','Data','Host','Porta','Banco','Role'):
    setattr(FalhasPowerShellAATests,'test_online_recusa_'+_field,_identity_case(_field))
