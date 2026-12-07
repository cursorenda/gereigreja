"""8AB: script real analisado por AST; filesystem, binários e TCP simulados."""
import json
import os
from pathlib import Path
import subprocess
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts/homologacao/Preflight-LeituraPostgresql.ps1'
HARNESS=r'''
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
foreach($path in @('__PORT__','__COORD__','__SCRIPT__')) {
 $tokens=$null;$errors=$null
 $tree=[System.Management.Automation.Language.Parser]::ParseFile($path,[ref]$tokens,[ref]$errors)
 if($errors.Count -ne 0){throw 'Script ausente ou malformado'}
 foreach($d in $tree.EndBlock.Statements){if($d -is [System.Management.Automation.Language.FunctionDefinitionAst]){. ([scriptblock]::Create($d.Extent.Text))}}
}
$script:Case='ok';$script:Commands=@();$script:PortCalls=0
function Get-GIPortMetadata {return [pscustomobject]@{Windows=($script:Case -ne 'windows');PowerShell='5.1-sintetico';Administrador=($script:Case -eq 'admin')}}
function Assert-GIReadOnlyEnvironment {if($script:Case -eq 'env'){throw (New-GIReadOnlyBlocked 'ambiente')}}
function Assert-GIReadOnlyPaths {param($reference)
 if($script:Case -eq 'diretorio'){throw (New-GIReadOnlyBlocked 'diretorio')}
 if($script:Case -eq 'permissao'){throw [UnauthorizedAccessException]::new()}
}
function Invoke-GIReadOnlyBinary {param($mode)
 $script:Commands+=$mode
 if($script:Case -eq 'binario_falha'){throw [InvalidOperationException]::new()}
 switch($mode) {
  'POSTGRES_VERSION' {if($script:Case -eq 'versao'){return 'postgres (PostgreSQL) 17.7'};return 'postgres (PostgreSQL) 17.6'}
  'PGCTL_VERSION' {return 'pg_ctl (PostgreSQL) 17.6'}
  'CONTROL_VERSION' {return 'pg_controldata (PostgreSQL) 17.6'}
  'CONTROL_ID' {
   $id='7714408141576184216';$state='shut down'
   if($script:Case -eq 'identidade'){$id='0000000000000000000'}
   if($script:Case -eq 'estado'){$state='in production'}
   if($script:Case -eq 'malformado'){return 'sem identidade'}
   return "Database system identifier: $id`nDatabase cluster state: $state"
  }
  default{throw 'Comando fora do contrato'}
 }
}
function Test-GIReadOnlyPidFile {return ($script:Case -eq 'pid')}
function Test-GIReadOnlyBackup {param($reference)
 if($script:Case -eq 'backup'){throw (New-GIReadOnlyBlocked 'backup')}
 return [pscustomobject]@{Integro=$true;Arquivos=3}
}
function Invoke-GIPortCheck {
 $script:PortCalls++
 $s=[pscustomobject]@{Ok=$true;Familias=@(2,23);Listeners=@()}
 $r=[pscustomobject]@{RUN_ID='a63388b04844';Porta=55439;Estado='LIVRE';CodigoSaida=0;Amostras=@($s,$s);Contexto=[pscustomobject]@{Windows=$true}}
 switch($script:Case){
  'ocupada'{$r.Estado='OCUPADA';$r.CodigoSaida=10}
  'indeterminada'{$r.Estado='INDETERMINADA';$r.CodigoSaida=20}
  'ipv4'{$s.Familias=@(23)}
  'ipv6'{$s.Familias=@(2)}
  'codigo'{$r.CodigoSaida=20}
  'antigo'{return '{"Estado":"LIVRE"}'}
 }
 return $r
}
$out=@()
foreach($case in @('ok','windows','admin','env','diretorio','permissao','versao','identidade','estado','malformado','pid','backup','ocupada','indeterminada','ipv4','ipv6','codigo','antigo','binario_falha')){
 $script:Case=$case;$script:Commands=@();$script:PortCalls=0
 $r=Invoke-GIPreflightLeitura
 $out+=[pscustomobject]@{caso=$case;resultado=$r;comandos=$script:Commands;porta_consultada=$script:PortCalls}
}
$badModes=@()
foreach($mode in @('start','stop','restart','postgres','pg_ctl start','--autorizar','CONTROL_ID;start')){
 $rejected=$false;try{Get-GIReadOnlyCommand $mode|Out-Null}catch{$rejected=$true}
 $badModes+=$rejected
}
@{casos=$out;modos_recusados=$badModes}|ConvertTo-Json -Depth 10 -Compress
'''


class PreflightLeituraPowerShellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        code=HARNESS.replace('__PORT__',str(ROOT/'scripts/homologacao/Verificar-PortaPostgresql.ps1'))
        code=code.replace('__COORD__',str(ROOT/'scripts/homologacao/Preparar-CoordenacaoPostgresql.ps1'))
        code=code.replace('__SCRIPT__',str(SCRIPT))
        exe=Path(os.environ['SYSTEMROOT'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP'}}
        r=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',code],env=env,
                         capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=35)
        if r.returncode or r.stderr.strip():raise AssertionError('Harness de leitura recusado: '+r.stderr[-1500:])
        cls.receipt=json.loads(r.stdout);cls.results={x['caso']:x for x in cls.receipt['casos']}

    def test_preflight_correto_aprova_somente_analise(self):
        r=self.results['ok']
        self.assertEqual((r['resultado']['Estado'],r['resultado']['CodigoSaida']),('APROVADO PARA ANALISE',0))
        self.assertFalse(r['resultado']['AutorizaStart'])
        self.assertEqual(r['comandos'],['POSTGRES_VERSION','PGCTL_VERSION','CONTROL_VERSION','CONTROL_ID'])
        self.assertEqual(r['porta_consultada'],1)

    def test_equivalentes_start_stop_nao_sao_comandos_de_leitura(self):
        self.assertTrue(all(self.receipt['modos_recusados']))

    def test_script_sem_gravacao_conexao_ou_worker(self):
        source=SCRIPT.read_text(encoding='utf-8').lower()
        for token in ('new-gicoordtestjournal','invoke-gicoordsimulation','set-content','out-file',
                      'writealltext','read-host','get-credential','taskkill','psycopg','tcpclient',
                      'remove-item','invoke-webrequest','invoke-restmethod'):
            self.assertNotIn(token,source)
        self.assertNotIn('.kill(',source)


class BackupPreflightSinteticoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import hashlib,tempfile
        base=Path(tempfile.mkdtemp(prefix='gereigreja-8ab-backup-fixtures-'))
        fixtures=[]
        for case in ('correto','alterado','extra','ausente','manifesto'):
            backup=base/case;(backup/'data').mkdir(parents=True)
            content=b'fixture sintetica, sem banco nem credencial'
            path=backup/'data/sintetico.txt';path.write_bytes(content)
            manifest={'system_identifier':'7714408141576184216','inventario':[
                {'path':'sintetico.txt','sha256':hashlib.sha256(content).hexdigest()}]}
            raw=json.dumps(manifest).encode('utf-8');(backup/'inventario.json').write_bytes(raw)
            digest=hashlib.sha256(raw).hexdigest()
            if case=='alterado':path.write_bytes(b'fixture modificada')
            if case=='extra':(backup/'data/extra.txt').write_bytes(b'extra sintetico')
            # Nao apagar nem mesmo arquivos de fixtures: representar falta no manifesto.
            if case=='ausente':
                manifest['inventario'][0]['path']='nao-existe.txt'
                raw=json.dumps(manifest).encode('utf-8')
                (backup/'inventario.json').write_bytes(raw);digest=hashlib.sha256(raw).hexdigest()
            if case=='manifesto':digest='0'*64
            fixtures.append({'case':case,'backup':str(backup),'sha':digest})
        payload=json.dumps(fixtures).replace("'","''")
        script=r'''
$ErrorActionPreference='Stop'
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if($errors.Count -ne 0){throw 'Sintaxe invalida'}
foreach($d in $tree.EndBlock.Statements){if($d -is [System.Management.Automation.Language.FunctionDefinitionAst]){. ([scriptblock]::Create($d.Extent.Text))}}
$out=@()
foreach($fixture in ('__PAYLOAD__'|ConvertFrom-Json)) {
 $ref=[pscustomobject]@{Backup=$fixture.backup;ManifestSHA=$fixture.sha;Cluster='7714408141576184216'}
 $ok=$false
 try{$r=Test-GIReadOnlyBackup $ref;$ok=$r.Integro}catch{}
 $out+=[pscustomobject]@{caso=$fixture.case;ok=$ok}
}
$safe=@()
foreach($relative in @('..\outro','C:\outro','.env','pgpass.conf','global\x:stream')) {
 $rejected=$false
 try{Get-GISafeBackupPath 'C:\fixture' $relative|Out-Null}catch{$rejected=$true}
 $safe+=$rejected
}
@{casos=$out;recusados=$safe}|ConvertTo-Json -Compress -Depth 5
'''
        script=script.replace('__SCRIPT__',str(SCRIPT).replace("'","''")).replace('__PAYLOAD__',payload)
        exe=Path(os.environ['SYSTEMROOT'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP'}}
        r=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',script],env=env,
                         capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
        if r.returncode or r.stderr.strip():raise AssertionError('Backup sintetico recusado: '+r.stderr[-1000:])
        cls.receipt=json.loads(r.stdout);cls.results={x['caso']:x['ok'] for x in cls.receipt['casos']}

    def test_backup_sintetico_integro(self):self.assertTrue(self.results['correto'])
    def test_backup_alterado_incompleto_ou_manifesto_divergente(self):
        for case in ('alterado','extra','ausente','manifesto'):self.assertFalse(self.results[case])
    def test_traversal_ads_e_arquivos_sensiveis_recusados_sem_abertura(self):
        self.assertTrue(all(self.receipt['recusados']))


def _refuse(case,code):
    def test(self):
        r=self.results[case]['resultado']
        self.assertEqual(r['CodigoSaida'],code)
        self.assertFalse(r['AutorizaStart'])
    return test


for _case in ('windows','admin','env','diretorio','versao','identidade','estado','pid','backup','ocupada'):
    setattr(PreflightLeituraPowerShellTests,'test_bloqueia_'+_case,_refuse(_case,10))
for _case in ('permissao','malformado','indeterminada','ipv4','ipv6','codigo','antigo','binario_falha'):
    setattr(PreflightLeituraPowerShellTests,'test_indeterminado_'+_case,_refuse(_case,20))
