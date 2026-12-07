"""Valida o fluxo real de captura com processo/StringReaders simulados."""
import json
import os
from pathlib import Path
import subprocess
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'scripts/homologacao/Iniciar-PreflightIsolado.ps1'
HARNESS=r'''
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if($errors.Count -ne 0){throw 'Sintaxe invalida'}
foreach($d in $tree.EndBlock.Statements){if($d -is [System.Management.Automation.Language.FunctionDefinitionAst]){. ([scriptblock]::Create($d.Extent.Text))}}
function Approved {
 $sample=[pscustomobject]@{UTC='2026-12-03T00:00:00Z';Ok=$true;Motivo='consulta_confirmada';CodigoErro=$null;TotalTCP=2;Listeners=@();Familias=@(2,23)}
 return [pscustomobject]@{RUN_ID='a63388b04844';Estado='APROVADO PARA ANALISE';CodigoSaida=0;AutorizaStart=$false;
  Contexto=[pscustomobject]@{Windows=$true;PowerShell='5.1';Administrador=$false};
  Cluster='7714408141576184216';Versao='17.6';EstadoOffline='shut down';Porta=55439;BackupArquivos=2638;
  DiretoriosCanonicos=$true;PostmasterPidAusente=$true;VersoesExecutaveis=@{postgres='17.6';pg_ctl='17.6';pg_controldata='17.6'};
  BancoEsperado='p313_a63388b04844_test';RoleEsperada='p313_test';AtestacaoOnline=$false;Amostras=@($sample,$sample);
  Limites='Somente analise'}
}
function FakeProcess($code,$stdout,$stderr,$start=$true) {
 $p=[pscustomobject]@{ExitCode=$code;StandardOutput=[IO.StringReader]::new($stdout);StandardError=[IO.StringReader]::new($stderr);
                     StartResult=$start;Started=$false;Waited=$false;Disposed=$false}
 $p|Add-Member ScriptMethod Start {$this.Started=$true;return $this.StartResult}
 $p|Add-Member ScriptMethod WaitForExit {$this.Waited=$true}
 $p|Add-Member ScriptMethod Dispose {$this.Disposed=$true;$this.StandardOutput.Dispose();$this.StandardError.Dispose()}
 return $p
}
$results=@()
foreach($case in @('sucesso','bloqueado','indeterminado','falha','ausente','isolamento','incompleto','json','stderr','contradicao','duas_saidas','ipv6','listener','start_falha')) {
 $r=Approved;$code=0;$stdout=$null;$stderr='';$start=$true
 switch($case){
  'bloqueado' {$code=10;$r=[pscustomobject]@{RUN_ID='a63388b04844';Estado='BLOQUEADO';CodigoSaida=10;AutorizaStart=$false;Motivo='divergencia';Contexto=$null;CodigoErro=1;Limites='Somente analise'}}
  'indeterminado' {$code=20;$r=[pscustomobject]@{RUN_ID='a63388b04844';Estado='INDETERMINADO';CodigoSaida=20;AutorizaStart=$false;Motivo='evidencia_insuficiente';Contexto=$null;CodigoErro=1;Limites='Somente analise'}}
  'falha' {$code=1}
  'ausente' {$stdout=''}
  'isolamento' {$stdout='{"Tipo":"isolamento","AutorizaStart":false}'}
  'incompleto' {$r.PSObject.Properties.Remove('BackupArquivos')}
  'json' {$stdout='{malformado'}
  'stderr' {$stderr='detalhe-sensivel-sintetico-nao-exibir'}
  'contradicao' {$r.CodigoSaida=10}
  'duas_saidas' {$stdout='{"Tipo":"isolamento"}'+"`n"+($r|ConvertTo-Json -Depth 9 -Compress)}
  'ipv6' {$r.Amostras[0].Familias=@(2)}
  'listener' {$r.Amostras[0].Listeners=@([pscustomobject]@{PID=123})}
  'start_falha' {$start=$false}
 }
 if($null -eq $stdout){$stdout=$r|ConvertTo-Json -Depth 9 -Compress}
 $p=FakeProcess $code $stdout $stderr $start
 $result=Invoke-GIReadOnlyChildProcess $p
 $results+=[pscustomobject]@{caso=$case;resultado=$result;started=$p.Started;waited=$p.Waited;disposed=$p.Disposed}
}
$results|ConvertTo-Json -Depth 12 -Compress
'''


class LancadorResultadoPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        exe=Path(os.environ['SYSTEMROOT'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP'}}
        r=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',
            HARNESS.replace('__SCRIPT__',str(SCRIPT).replace("'","''"))],env=env,
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
        if r.returncode or r.stderr.strip():raise AssertionError('Harness simulado falhou: '+r.stderr[-1000:])
        cls.results={x['caso']:x for x in json.loads(r.stdout)}
        cls.output=r.stdout
        cls.exe,cls.env=exe,env

    def test_sucesso_exige_relatorio_integral_e_preserva_saida(self):
        r=self.results['sucesso']
        self.assertEqual(r['resultado']['CodigoSaida'],0)
        self.assertEqual(r['resultado']['BackupArquivos'],2638)
        self.assertEqual(len(r['resultado']['Amostras']),2)
        self.assertTrue(r['started'] and r['waited'] and r['disposed'])

    def test_bloqueio_propaga_codigo_dez(self):self.assertEqual(self.results['bloqueado']['resultado']['CodigoSaida'],10)
    def test_indeterminado_propaga_codigo_vinte(self):self.assertEqual(self.results['indeterminado']['resultado']['CodigoSaida'],20)
    def test_stderr_nao_e_reproduzido(self):self.assertNotIn('detalhe-sensivel-sintetico-nao-exibir',self.output)
    def test_todos_processos_descartados(self):self.assertTrue(all(r['disposed'] for r in self.results.values()))

    def main_simulado(self, empty):
        # Reusa o bloco principal real; apenas a fabrica de processos e substituida.
        code=HARNESS.split('$results=@()',1)[0]
        code=code.replace('__SCRIPT__',str(SCRIPT).replace("'","''"))
        code+=r'''
$script:Empty=__EMPTY__
function New-GIReadOnlyChildProcessObject {
 param($Info)
 $text='';if(-not $script:Empty){$text=Approved|ConvertTo-Json -Depth 9 -Compress}
 return (FakeProcess 0 $text '')
}
$entry=@($tree.EndBlock.Statements|Where-Object{$_ -is [System.Management.Automation.Language.IfStatementAst]})[-1]
$body=($entry.Clauses[0].Item2.Statements|ForEach-Object{$_.Extent.Text}) -join "`n"
& ([scriptblock]::Create($body))
'''.replace('__EMPTY__','$true' if empty else '$false')
        r=subprocess.run([str(self.exe),'-NoProfile','-NonInteractive','-Command',code],
            env=self.env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
        documents=[];remaining=r.stdout.strip();decoder=json.JSONDecoder()
        while remaining:
            value,end=decoder.raw_decode(remaining);documents.append(value);remaining=remaining[end:].strip()
        self.assertEqual(len(documents),2)
        self.assertEqual(documents[0]['Tipo'],'isolamento')
        return r,documents[1]

    def test_main_exibe_relatorio_completo_e_propaga_zero(self):
        r,report=self.main_simulado(False)
        self.assertEqual(r.returncode,0)
        self.assertEqual(report['Estado'],'APROVADO PARA ANALISE')
        self.assertEqual(report['Cluster'],'7714408141576184216')

    def test_main_nao_retorna_zero_com_apenas_isolamento(self):
        r,report=self.main_simulado(True)
        self.assertEqual(r.returncode,20)
        self.assertEqual(report['Estado'],'INDETERMINADO')

    def test_contrato_compativel_com_preflight_real_totalmente_simulado(self):
        from tests.test_preflight_leitura_powershell import HARNESS as PREFLIGHT, ROOT
        code=PREFLIGHT.replace('__PORT__',str(ROOT/'scripts/homologacao/Verificar-PortaPostgresql.ps1'))
        code=code.replace('__COORD__',str(ROOT/'scripts/homologacao/Preparar-CoordenacaoPostgresql.ps1'))
        code=code.replace('__SCRIPT__',str(ROOT/'scripts/homologacao/Preflight-LeituraPostgresql.ps1'))
        code=code.replace("PowerShell='5.1-sintetico'","PowerShell='5.1.0.0'")
        # Provider simulado com o esquema completo que o 8Y realmente produz.
        code=code.replace("$s=[pscustomobject]@{Ok=$true;Familias=@(2,23);Listeners=@()}",
            "$s=[pscustomobject]@{UTC='2026-12-03T00:00:00Z';Ok=$true;Motivo='consulta_confirmada';CodigoErro=$null;TotalTCP=2;Familias=@(2,23);Listeners=@()}")
        code=code.replace('@{casos=$out;modos_recusados=$badModes}|ConvertTo-Json -Depth 10 -Compress',r'''
$preflight=($out|Where-Object{$_.caso -ceq 'ok'}).resultado
$tokens=$null;$errors=$null
$launcher=[System.Management.Automation.Language.Parser]::ParseFile('__LAUNCHER__',[ref]$tokens,[ref]$errors)
foreach($definition in $launcher.EndBlock.Statements){if($definition -is [System.Management.Automation.Language.FunctionDefinitionAst]){. ([scriptblock]::Create($definition.Extent.Text))}}
$r=Resolve-GIReadOnlyChildResult 0 ($preflight|ConvertTo-Json -Depth 9) ''
@{preflight=$preflight.CodigoSaida;lancador=$r.CodigoSaida;estado=$r.Estado}|ConvertTo-Json -Compress
'''.replace('__LAUNCHER__',str(SCRIPT).replace("'","''")))
        r=subprocess.run([str(self.exe),'-NoProfile','-NonInteractive','-Command',code],env=self.env,
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
        self.assertEqual(r.returncode,0,'Contrato integrado simulado recusado.')
        report=json.loads(r.stdout)
        self.assertEqual((report['preflight'],report['lancador']),(0,0))


def _fail_closed(case):
    def test(self):
        r=self.results[case]['resultado']
        self.assertEqual(r['CodigoSaida'],20)
        self.assertEqual(r['Estado'],'INDETERMINADO')
        self.assertIs(r['AutorizaStart'],False)
    return test


for _case in ('falha','ausente','isolamento','incompleto','json','stderr','contradicao',
              'duas_saidas','ipv6','listener','start_falha'):
    setattr(LancadorResultadoPreflightTests,'test_recusa_'+_case,_fail_closed(_case))
