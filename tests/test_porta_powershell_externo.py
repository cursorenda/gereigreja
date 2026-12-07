"""8Y: PowerShell real, provider TCP/CIM integralmente simulado; sem Pester."""
import json
import os
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/homologacao/Verificar-PortaPostgresql.ps1'

HARNESS = r'''
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
$tokens=$null; $parseErrors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$parseErrors)
if ($parseErrors.Count -ne 0) { throw 'Erro de sintaxe no script real' }
foreach($definition in $tree.EndBlock.Statements) {
 if ($definition -is [System.Management.Automation.Language.FunctionDefinitionAst]) {
  . ([scriptblock]::Create($definition.Extent.Text))
 }
}
function Get-GIPortMetadata { return [pscustomobject]@{ Windows=$true; PowerShell='5.1-sintetico'; Administrador=$false } }
$script:Calls=0; $script:Index=0; $script:Sleeps=0; $script:Mode='ok'
function Start-Sleep { param($Milliseconds) $script:Sleeps++ }
function Get-NetTCPConnection {
 param($ErrorAction)
 if ($ErrorAction -ne 'Stop') { throw 'Consulta deve falhar fechada' }
 $script:Calls++; $v=$script:Inputs[$script:Index]; $script:Index++
 if ($v -is [string]) {
  if ($v -eq 'negado') { throw [System.UnauthorizedAccessException]::new('Erro sintetico') }
  throw [System.InvalidOperationException]::new('Erro sintetico')
 }
 return $v
}
function Get-CimInstance {
 param($ClassName,$Filter,$Property,$ErrorAction)
 if ($ClassName -cne 'Win32_Process' -or $Filter -notmatch '^ProcessId = [1-9][0-9]*$' -or ($Property -join ',') -cne 'ProcessId,Name,CreationDate' -or $ErrorAction -ne 'Stop') { throw 'CIM fora do contrato' }
 if ($script:Mode -eq 'erro') { throw 'CIM sintetico indisponivel' }
 $owner=[int]($Filter -replace '[^0-9]','')
 if ($script:Mode -eq 'divergente') { $owner++ }
 return [pscustomobject]@{ProcessId=$owner;Name='processo-sintetico.exe';CreationDate=[datetime]'2026-12-02T00:00:00Z'}
}
function New-GITestRow($address,$owner=100,$state='Listen') { return [pscustomobject]@{LocalAddress=$address;LocalPort=55439;OwningProcess=$owner;State=$state} }
function Base { return @((New-GITestRow '127.0.0.1' 100 'Established'),(New-GITestRow '::1' 100 'Established')) }
function Case($name,$first,$second,$mode='ok') {
 $script:Inputs=@($first,$second);$script:Index=0;$script:Calls=0;$script:Sleeps=0;$script:Mode=$mode
 $r=Invoke-GIPortCheck
 return [pscustomobject]@{caso=$name;estado=$r.Estado;codigo=$r.CodigoSaida;consultas=$script:Calls;intervalos=$script:Sleeps;resultado=$r}
}
$results=@()
$results+=Case 'livre' (Base) (Base)
foreach($address in @('127.0.0.1','0.0.0.0','::1','::')) {
 $v=@((Base)+(New-GITestRow $address))
 $results+=Case ('listener_'+$address) $v $v
}
$v=@((Base)+(New-GITestRow '127.0.0.1'))
$results+=Case 'desapareceu' $v (Base)
$results+=Case 'apareceu' (Base) $v
$results+=Case 'pid_ausente' @((Base)+(New-GITestRow '127.0.0.1' $null)) @((Base)+(New-GITestRow '127.0.0.1' $null))
$results+=Case 'pid_invalido' @((Base)+(New-GITestRow '127.0.0.1' 0)) @((Base)+(New-GITestRow '127.0.0.1' 0))
$results+=Case 'pid_mudou' $v @((Base)+(New-GITestRow '127.0.0.1' 101))
$results+=Case 'cim_divergente' $v $v 'divergente'
$results+=Case 'cim_erro' $v $v 'erro'
$results+=Case 'tcp_erro' 'erro' (Base)
$results+=Case 'tcp_negado' 'negado' (Base)
$results+=Case 'tcp_erro_segunda' (Base) 'erro'
$results+=Case 'vazio' @() @()
$results+=Case 'malformado' @([pscustomobject]@{Outro=1}) (Base)
$results+=Case 'sem_ipv6' @((New-GITestRow '127.0.0.1' 100 'Established')) @((New-GITestRow '127.0.0.1' 100 'Established'))
$results+=Case 'contagem_global_mudou' (Base) @((Base)+(New-GITestRow '127.0.0.2' 101 'Established'))
function Get-GIPortMetadata { return [pscustomobject]@{ Windows=$false;PowerShell='sintetico';Administrador=$null } }
$script:Calls=0;$r=Invoke-GIPortCheck
$results+=[pscustomobject]@{caso='nao_windows';estado=$r.Estado;codigo=$r.CodigoSaida;consultas=$script:Calls;intervalos=0;resultado=$r}
$commands=@($tree.FindAll({param($node) $node -is [System.Management.Automation.Language.CommandAst]},$true) | ForEach-Object {$_.GetCommandName()} | Sort-Object -Unique)
@{casos=$results;comandos=$commands;versao_real=[string]$PSVersionTable.PSVersion}|ConvertTo-Json -Compress -Depth 10
'''


class PortaPowerShellExternoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        exe = Path(os.environ['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP'}}
        result = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command',
            HARNESS.replace('__SCRIPT__', str(SCRIPT).replace("'", "''"))], env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45)
        if result.returncode or result.stderr.strip():
            raise AssertionError('Harness PowerShell offline falhou: ' + result.stderr[-2000:])
        cls.receipt = json.loads(result.stdout)
        cls.results = {r['caso']: r for r in cls.receipt['casos']}
        cls.exe, cls.env = exe, env

    def check(self, name, state, code):
        result = self.results[name]
        self.assertEqual((result['estado'], result['codigo']), (state, code), name)
        return result

    def test_duas_amostras_livres_codigo_zero(self):
        result = self.check('livre', 'LIVRE', 0)
        self.assertEqual((result['consultas'], result['intervalos']), (2, 1))

    def test_ipv4_ipv6_wildcards_ocupados_codigo_dez(self):
        for address in ('127.0.0.1', '0.0.0.0', '::1', '::'):
            with self.subTest(address=address): self.check('listener_'+address, 'OCUPADA', 10)

    def test_listener_aparece_ou_desaparece(self):
        for case in ('apareceu', 'desapareceu'): self.check(case, 'INDETERMINADA', 20)

    def test_pid_ausente_invalido_ou_mudou(self):
        for case in ('pid_ausente', 'pid_invalido', 'pid_mudou', 'cim_divergente'):
            self.check(case, 'INDETERMINADA', 20)

    def test_cim_negado_nao_significa_processo_ausente(self):
        result = self.check('cim_erro', 'INDETERMINADA', 20)
        entry = result['resultado']['Amostras'][0]['Listeners'][0]
        self.assertEqual(entry['PID'], 100)
        self.assertEqual(entry['Identidade'], 'INDETERMINADA')

    def test_pid_e_processo_confirmados_quando_cim_valido(self):
        entry = self.results['listener_127.0.0.1']['resultado']['Amostras'][0]['Listeners'][0]
        self.assertEqual(entry['PID'], 100)
        self.assertEqual(entry['Identidade'], 'PID_E_PROCESSO_CONFIRMADOS')

    def test_falha_tcp_em_qualquer_amostra(self):
        for case in ('tcp_erro', 'tcp_negado', 'tcp_erro_segunda'): self.check(case, 'INDETERMINADA', 20)

    def test_vazio_malformado_ou_familia_nao_comprovada(self):
        for case in ('vazio', 'malformado', 'sem_ipv6'): self.check(case, 'INDETERMINADA', 20)

    def test_contagem_global_nao_precisa_coincidir(self):
        self.check('contagem_global_mudou', 'LIVRE', 0)

    def test_plataforma_invalida_nao_consulta_provider(self):
        result = self.check('nao_windows', 'INDETERMINADA', 20)
        self.assertEqual(result['consultas'], 0)

    def test_script_nao_contem_operacoes_proibidas(self):
        source = SCRIPT.read_text(encoding='utf-8').lower()
        for forbidden in ('start-process', 'stop-process', 'invoke-webrequest', 'invoke-restmethod',
                          'set-content', 'out-file', 'new-item', 'pg_ctl', 'psycopg',
                          'django', 'stripe', '$env:', '.env', 'tcpclient', 'tcplistener'):
            with self.subTest(command=forbidden): self.assertNotIn(forbidden, source)
        self.assertIn("$myinvocation.invocationname -ne '.'", source)
        self.assertIn('exit $result.codigosaida', source)

    def test_ast_sem_comandos_de_banco_rede_ou_escrita(self):
        allowed = {'Set-StrictMode', 'Get-NetTCPConnection', 'Get-CimInstance', 'Sort-Object',
                   'ForEach-Object', 'Get-GIPortMetadata', 'Get-GIPortSample',
                   'Resolve-GIPortSamples', 'Start-Sleep', 'Add-Member', 'Invoke-GIPortCheck',
                   'Write-Output', 'ConvertTo-Json'}
        self.assertTrue(set(self.receipt['comandos']) <= allowed)

    def test_codigos_reais_da_entrada_com_resultado_simulado(self):
        # Executar somente o bloco de apresentacao/exit, com a consulta substituida.
        # Nenhum main operacional, provider ou carregamento via -File e executado.
        setup = r'''
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if ($errors.Count -ne 0) { exit 99 }
function Invoke-GIPortCheck { return [pscustomobject]@{RUN_ID='a63388b04844';Porta=55439;Estado='SIMULADO';CodigoSaida=__CODE__} }
$entry=@($tree.EndBlock.Statements | Where-Object {$_ -is [System.Management.Automation.Language.IfStatementAst]})[-1]
$body=($entry.Clauses[0].Item2.Statements | ForEach-Object {$_.Extent.Text}) -join "`n"
& ([scriptblock]::Create($body))
'''
        for code in (0, 10, 20):
            with self.subTest(code=code):
                command = setup.replace('__SCRIPT__', str(SCRIPT).replace("'", "''")).replace('__CODE__', str(code))
                result = subprocess.run([str(self.exe), '-NoProfile', '-NonInteractive', '-Command', command],
                    env=self.env, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, code, 'Codigo de saida real divergente.')
