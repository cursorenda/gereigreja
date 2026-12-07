"""8Z: contratos simulados. Nenhum supervisor ou binário PostgreSQL executado."""
import json
import os
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/homologacao/Preparar-CoordenacaoPostgresql.ps1'
HARNESS = r'''
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if ($errors.Count -ne 0) {throw 'Script ausente ou malformado'}
foreach($def in $tree.EndBlock.Statements) {
 if($def -is [System.Management.Automation.Language.FunctionDefinitionAst]) { . ([scriptblock]::Create($def.Extent.Text)) }
}
$script:Case='ok';$script:Starts=0;$script:Stops=0;$script:Ops=0;$script:Queries=0;$script:Trace=@()
function Invoke-GIPortCheck {
 $script:Queries++
 $script:Trace+='porta'
 $sample=[pscustomobject]@{Ok=$true;Familias=@(2,23);Listeners=@()}
 $r=[pscustomobject]@{RUN_ID='a63388b04844';Porta=55439;Estado='LIVRE';CodigoSaida=0;Amostras=@($sample,$sample);Contexto=[pscustomobject]@{Windows=$true;Administrador=$false}}
 switch($script:Case) {
  'ocupada' {$r.Estado='OCUPADA';$r.CodigoSaida=10}
  'indeterminada' {$r.Estado='INDETERMINADA';$r.CodigoSaida=20}
  'codigo' {$r.CodigoSaida=10}
  'json' {return '{json invalido'}
  'ausente' {return $null}
  'ipv4' {$sample.Familias=@(23)}
  'ipv6' {$sample.Familias=@(2)}
  'listener' {$sample.Listeners=@([pscustomobject]@{PID=100})}
  'amostra_falha' {$sample.Ok=$false}
 }
 return $r
}
function Offline {
 $script:Trace+='offline'
 $r=Get-GICoordTarget
 $r|Add-Member Estado 'shut down'
 foreach($k in @('DiretorioCanonico','SemReparse','SemPID','SemProcesso','BackupIntegro','SemLibpq','Scram')) {$r|Add-Member $k $true}
 switch($script:Case) {
  'diretorio' {$r.Data='C:\outro'}
  'cluster' {$r.Cluster='0000000000000000000'}
  'estado' {$r.Estado='in production'}
  'processo_previo' {$r.SemProcesso=$false}
  'backup' {$r.BackupIntegro=$false}
  'libpq' {$r.SemLibpq=$false}
 }
 return $r
}
function ProcessIdentity {
 $r=Get-GICoordTarget
 $r|Add-Member PID 12345
 $r|Add-Member Geracao 'instancia-sintetica-1'
 switch($script:Case) {
  'processo_inesperado' {$r.Executavel='C:\outro.exe'}
  'pid_ausente' {$r.PID=0}
  'pid_mudou' {if($script:Ops -gt 0){$r.PID=12346}}
 }
 return $r
}
$adapters=[pscustomobject]@{
 Offline={Offline}
 Intent={param($context) $script:Trace+='intent';[pscustomobject]@{Duravel=($script:Case -ne 'intent_falha');Nonce=$context.Nonce;RunId=$context.RunId}}
 Start={$script:Trace+='start';$script:Starts++;if($script:Case -eq 'start_falha'){throw 'Falha sintetica'};[pscustomobject]@{Codigo=0;Proprio=$true;Processo=(ProcessIdentity)}}
 Identify={$script:Trace+='identify';ProcessIdentity}
 Online={$script:Trace+='online';if($script:Case -eq 'online_falha'){throw 'Falha sintetica'};Get-GICoordTarget}
 Operation={$script:Trace+='operation';$script:Ops++;if($script:Case -eq 'interrupcao'){throw [OperationCanceledException]::new()}}
 Stop={param($process,$mode) if($mode -cne 'fast'){throw 'Modo proibido'};$script:Trace+='stop';$script:Stops++;if($script:Case -eq 'stop_falha'){return 1};return 0}
 Final={Offline}
}
$results=@()
foreach($case in @('ok','ocupada','indeterminada','codigo','json','ausente','ipv4','ipv6','listener','amostra_falha','diretorio','cluster','estado','processo_previo','backup','libpq','intent_falha','pid_ausente','processo_inesperado','pid_mudou','start_falha','online_falha','stop_falha','interrupcao')) {
 $script:Case=$case;$script:Starts=0;$script:Stops=0;$script:Ops=0;$script:Queries=0;$script:Trace=@()
 $result=Invoke-GICoordSimulation $adapters
 $results += [pscustomobject]@{caso=$case;resultado=$result;starts=$script:Starts;stops=$script:Stops;ops=$script:Ops;queries=$script:Queries;trace=$script:Trace}
}
$script:Case='ok'
foreach($case in @('antigo','processo_diferente','runspace_diferente','consumido','serializado')) {
 $ctx=New-GICoordContext;$receipt=Get-GICoordReceipt $ctx
 switch($case) {
  'antigo' {$ctx=New-GICoordContext}
  'processo_diferente' {$receipt.ProcessId++}
  'runspace_diferente' {$receipt.Runspace=[guid]::NewGuid()}
  'consumido' {Assert-GICoordReceipt $ctx $receipt}
  'serializado' {$receipt=($receipt.Value|ConvertTo-Json -Depth 8|ConvertFrom-Json)}
 }
 $rejected=$false
 try{Assert-GICoordReceipt $ctx $receipt}catch{$rejected=$true}
 $results += [pscustomobject]@{caso=$case;rejeitado=$rejected}
}
$results|ConvertTo-Json -Compress -Depth 10
'''


class CoordenacaoPowerShellManualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def snapshot():
            paths = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard', '-z'],
                cwd=ROOT, capture_output=True, check=True).stdout.decode('utf-8').split('\0')
            return {p: ((ROOT / p).stat().st_size, (ROOT / p).stat().st_mtime_ns)
                    for p in paths if p and (ROOT / p).is_file()}
        cls.untracked_before = snapshot()
        exe = Path(os.environ['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP'}}
        r = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command',
            HARNESS.replace('__SCRIPT__', str(SCRIPT).replace("'", "''"))],
            env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=40)
        if r.returncode or r.stderr.strip():
            raise AssertionError('Harness offline recusado: ' + r.stderr[-1500:])
        cls.results = {x['caso']: x for x in json.loads(r.stdout)}
        cls.untracked_after = snapshot()
        cls.exe, cls.env = exe, env

    def test_fluxo_completo_simulado_uma_inicializacao(self):
        r = self.results['ok']
        self.assertTrue(r['resultado']['Aprovado'])
        self.assertEqual((r['starts'], r['stops'], r['ops'], r['queries']), (1, 1, 1, 2))

    def test_start_nao_se_repete_quando_falha(self):
        r = self.results['start_falha']
        self.assertEqual((r['starts'], r['stops'], r['ops']), (1, 0, 0))
        self.assertFalse(r['resultado']['Aprovado'])

    def test_online_falha_mas_instancia_propria_e_encerrada(self):
        r = self.results['online_falha']
        self.assertEqual((r['starts'], r['stops'], r['ops']), (1, 1, 0))

    def test_interrupcao_executa_encerramento(self):
        r = self.results['interrupcao']
        self.assertEqual((r['starts'], r['stops']), (1, 1))
        self.assertFalse(r['resultado']['Aprovado'])

    def test_stop_falha_nao_declara_sucesso(self):
        self.assertFalse(self.results['stop_falha']['resultado']['Aprovado'])

    def test_identidade_duvidosa_nao_para_terceiros(self):
        for case in ('pid_mudou', 'processo_inesperado', 'pid_ausente'):
            self.assertEqual(self.results[case]['stops'], 0)
            self.assertFalse(self.results[case]['resultado']['Aprovado'])

    def test_fluxo_c3_continua_sem_operacoes_reais(self):
        # A nova entrada C4 e operacional por autorizacao especifica. O contrato
        # anterior continua integral nas funcoes legadas, sem habilita-las.
        source = SCRIPT.read_text(encoding='utf-8').split('function Get-GIC4Target')[0].lower()
        for token in ('start-process', 'stop-process', 'taskkill', 'invoke-webrequest',
                      'invoke-restmethod', 'get-credential', 'read-host', 'convertfrom-json',
                      'set-content', 'out-file', '.env', 'psycopg'):
            self.assertNotIn(token, source)
        self.assertIn('exit 20', SCRIPT.read_text(encoding='utf-8').lower())

    def test_porta_e_a_ultima_verificacao_externa_antes_start(self):
        trace = self.results['ok']['trace']
        self.assertEqual(trace[:4], ['offline', 'intent', 'porta', 'start'])
        self.assertEqual(trace, ['offline', 'intent', 'porta', 'start', 'identify',
                                'online', 'operation', 'identify', 'stop', 'offline', 'porta'])

    def test_arquivos_nao_rastreados_preservados(self):
        self.assertEqual(self.untracked_before, self.untracked_after)

    def test_entrada_do_plano_nao_executa_coordenacao(self):
        command = r'''
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if ($errors.Count -ne 0) {exit 99}
$entry=@($tree.EndBlock.Statements | Where-Object {$_ -is [System.Management.Automation.Language.IfStatementAst]})[-1]
$body=$entry.Clauses[0].Item2
$commands=@($body.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst]},$true))
foreach($command in $commands) {if($command.GetCommandName() -cne 'Write-Output'){exit 99}}
& ([scriptblock]::Create(($body.Statements | ForEach-Object {$_.Extent.Text}) -join "`n"))
'''
        r = subprocess.run([str(self.exe), '-NoProfile', '-NonInteractive', '-Command',
            command.replace('__SCRIPT__', str(SCRIPT).replace("'", "''"))],
            env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 20)


def _recusa_preflight(case):
    def test(self):
        result = self.results[case]
        self.assertFalse(result['resultado']['Aprovado'])
        self.assertEqual((result['starts'], result['stops'], result['ops']), (0, 0, 0))
    return test


for _case in ('ocupada','indeterminada','codigo','json','ausente','ipv4','ipv6','listener',
              'amostra_falha','diretorio','cluster','estado','processo_previo','backup','libpq','intent_falha'):
    setattr(CoordenacaoPowerShellManualTests, 'test_recusa_'+_case, _recusa_preflight(_case))


class EntradaC4Tests(unittest.TestCase):
    def executar(self, body):
        exe = Path(os.environ['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        env = {k: v for k, v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP'}}
        codigo = r'''
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if($errors.Count){throw ($errors|Out-String)}
foreach($def in $tree.EndBlock.Statements){if($def -is [System.Management.Automation.Language.FunctionDefinitionAst]){. ([scriptblock]::Create($def.Extent.Text))}}
''' + body
        r = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command',
            codigo.replace('__SCRIPT__', str(SCRIPT).replace("'", "''"))], env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=40)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout)

    def test_alvo_fixo_e_c3_recusada(self):
        r = self.executar(r'''
$alvo=Get-GIC4Target
$recusado=$false
try{Get-GIC4Target 'a63388b04844'|Out-Null}catch{$recusado=$true}
@{run=$alvo.RunId;data=$alvo.Data;banco=$alvo.Banco;teste=$alvo.Teste;recusado=$recusado}|ConvertTo-Json -Compress
''')
        self.assertEqual(r['run'], '781c38dbf7c8')
        self.assertEqual(r['banco'], 'p313_781c38dbf7c8_test')
        self.assertTrue(r['recusado'])
        self.assertIn('test_duas_resolucoes_reconciliam_renovacao_paga_uma_vez', r['teste'])

    def test_alvo_fixture_explicito_sem_alvo_generico(self):
        r=self.executar(r'''
$t=Get-GIC4Target '2b6ec7637706'
$recusado=$false;try{Get-GIC4Target '111111111111'|Out-Null}catch{$recusado=$true}
@{run=$t.RunId;modo=$t.Modo;banco=$t.Banco;teste=$t.Teste;recusado=$recusado}|ConvertTo-Json -Compress
''')
        self.assertEqual(r['run'],'2b6ec7637706')
        self.assertEqual(r['modo'],'FIXTURE')
        self.assertEqual(r['banco'],'p313_2b6ec7637706_test')
        self.assertIsNone(r['teste'])
        self.assertTrue(r['recusado'])

    def test_fixture_reutiliza_ciclo_sem_runner_destrutivo(self):
        r=self.executar(r'''
$script:trace=@()
function Invoke-GIC4Action {param($c,$action)
 $script:trace+=$action
 if($action -eq 'INITDB'){$c.Cluster='8888888888888888888'}
 if($action -eq 'IDENTIFY'){return @{PID=202;Geracao='fixture_sintetica'}}
 if($action -eq 'FINAL'){return $true}
}
$r=Invoke-GIC4Run 'AUTORIZO_FIXTURE_RENOVACAO_2b6ec7637706'
@{resultado=$r;trace=$script:trace}|ConvertTo-Json -Compress -Depth 8
''')
        self.assertTrue(r['resultado']['Aprovado'])
        self.assertTrue(r['resultado']['ProvisionamentoConcluido'])
        self.assertFalse(r['resultado']['TesteExecutadoComSucesso'])
        self.assertNotIn('TEST',r['trace'])
        self.assertEqual(r['trace'],['PREFLIGHT','RESERVE','INITDB','PORT','START','IDENTIFY',
            'ONLINE','ADMIN','SCHEMA_FIXTURE','PROVISION_FIXTURE','IDENTIFY','STOP','FINAL'])

    def test_acoes_de_fixture_e_teste_nao_podem_ser_cruzadas(self):
        r=self.executar(r'''
$recusas=@()
foreach($pair in @(@('2b6ec7637706','TEST'),@('781c38dbf7c8','SCHEMA_FIXTURE'),@('781c38dbf7c8','PROVISION_FIXTURE'))){
 $c=[pscustomobject]@{Target=(Get-GIC4Target $pair[0])}
 $ok=$false;try{Invoke-GIC4Native $c $pair[1]|Out-Null}catch{$ok=$true};$recusas+=$ok
}
$recusas|ConvertTo-Json -Compress
''')
        self.assertTrue(all(r))

    def test_bootstrap_fixture_sem_test_runner_flush_ou_fatos_financeiros_falsos(self):
        import ast
        code=self.executar("(Get-GIC4PythonCode '2b6ec7637706')|ConvertTo-Json -Compress")
        ast.parse(code)
        self.assertNotIn("call_command('test'",code)
        self.assertNotIn('HomologacaoPostgreSQLRunner',code)
        self.assertNotIn("call_command('flush'",code)
        self.assertNotIn('DROP ',code)
        self.assertIn("call_command('migrate'",code)
        self.assertIn("connection.settings_dict['NAME']=TEST_DB",code)
        self.assertIn("estado_pagamento='aguardando'",code)
        self.assertIn("estado_ativacao='pendente'",code)
        self.assertNotIn('registrar_confirmacao_paga',code)
        self.assertNotIn('AssinaturaMinisterio.objects.create',code)
        self.assertNotIn('stripe.Customer',code)
        self.assertNotIn('stripe.Subscription',code)

    def test_fixture_falhas_intermediarias_preservam_sem_repetir_operacao(self):
        r=self.executar(r'''
$script:case='ok';$script:trace=@()
function Invoke-GIC4Action {param($c,$action)
 $script:trace+=$action
 if($action -ceq $script:case){throw 'falha_fixture_simulada'}
 if($action -eq 'INITDB'){$c.Cluster='8888888888888888888'}
 if($action -eq 'IDENTIFY'){return @{PID=202;Geracao='original'}}
 if($action -eq 'FINAL'){return $true}
}
$result=@()
foreach($case in @('PREFLIGHT','ONLINE','SCHEMA_FIXTURE','PROVISION_FIXTURE','STOP')){
 $script:case=$case;$script:trace=@()
 $r=Invoke-GIC4Run 'AUTORIZO_FIXTURE_RENOVACAO_2b6ec7637706'
 $result+=@{case=$case;resultado=$r;trace=$script:trace}
}
$result|ConvertTo-Json -Compress -Depth 8
''')
        for caso in r:
            self.assertFalse(caso['resultado']['Aprovado'])
            self.assertNotIn('TEST',caso['trace'])
            if caso['case']=='PREFLIGHT':
                self.assertNotIn('RESERVE',caso['trace'])
            else:
                self.assertIn('STOP',caso['trace'])
            self.assertLessEqual(caso['trace'].count('PROVISION_FIXTURE'),1)

    def test_ids_da_fixture_somente_aceitos_com_evidencia_completa(self):
        r=self.executar(r'''
$script:frame=@{run_id='2b6ec7637706';banco='p313_2b6ec7637706_test';estado_pagamento='aguardando';
 pessoas_ativas=1;igrejas=1;sem_assinatura=$true;sem_historico_pago=$true;sem_objetos_stripe=$true;
 price_confirmado_remotamente=$false;ministerio_id=7;usuario_id=8;igreja_id=9;pessoa_pk=10;plano_id=11;intencao_id=12}
function Invoke-GIC4Native {param($c,$action) return ('C4_FIXTURE_JSON='+($script:frame|ConvertTo-Json -Compress))}
$c=[pscustomobject]@{Target=(Get-GIC4Target '2b6ec7637706');Fixture=$null}
Invoke-GIC4Action $c 'PROVISION_FIXTURE'
$ok=$c.Fixture.ministerio_id -eq 7
$rejeicoes=@()
foreach($pair in @(@('banco','p313_a63388b04844_test'),@('estado_pagamento','confirmado'),@('usuario_id',0),@('sem_assinatura',$false))){
 $old=$script:frame[$pair[0]];$script:frame[$pair[0]]=$pair[1];$rejeitado=$false
 try{Invoke-GIC4Action $c 'PROVISION_FIXTURE'}catch{$rejeitado=$true}
 $rejeicoes+=$rejeitado;$script:frame[$pair[0]]=$old
}
@{ok=$ok;rejeicoes=$rejeicoes}|ConvertTo-Json -Compress
''')
        self.assertTrue(r['ok'])
        self.assertTrue(all(r['rejeicoes']))

    def test_fluxos_c4_simulados_nunca_executam_binarios(self):
        r = self.executar(r'''
$script:caso='ok';$script:trace=@();$script:obs=0
function Invoke-GIC4Action {param($c,$action)
 $script:trace+=$action
 if($action -eq $script:caso){throw 'falha_sintetica'}
 switch($action){
  'PREFLIGHT' {if($script:caso -in @('ocupada','indeterminada','diretorio')){throw 'preflight_recusado'}}
  'INITDB' {$c.Cluster='9999999999999999999'}
  'IDENTIFY' {$script:obs++;if($script:caso -eq 'pid_mudou' -and $script:obs -gt 1){return @{PID=202;Geracao='nova'}};return @{PID=101;Geracao='original'}}
  'FINAL' {return $true}
 }
}
$result=@()
foreach($caso in @('ok','ocupada','indeterminada','diretorio','INITDB','START','ONLINE','ADMIN','TEST','STOP','FINAL','pid_mudou')){
 $script:caso=$caso;$script:trace=@();$script:obs=0
 $r=Invoke-GIC4Run 'AUTORIZO_TESTE_CONCORRENTE_781c38dbf7c8'
 $result+=@{caso=$caso;resultado=$r;trace=$script:trace}
}
$script:trace=@()
$r=Invoke-GIC4Run 'AUTORIZACAO_ANTIGA'
$result+=@{caso='sem_autorizacao';resultado=$r;trace=$script:trace}
$result|ConvertTo-Json -Compress -Depth 8
''')
        casos = {v['caso']: v for v in r}
        self.assertTrue(casos['ok']['resultado']['Aprovado'])
        self.assertEqual(casos['ok']['trace'].count('TEST'), 1)
        for caso in ('ocupada','indeterminada','diretorio','sem_autorizacao'):
            self.assertFalse(casos[caso]['resultado']['Aprovado'])
            self.assertNotIn('INITDB', casos[caso]['trace'])
        for caso in ('INITDB','START','ONLINE','ADMIN','TEST','STOP','FINAL','pid_mudou'):
            self.assertFalse(casos[caso]['resultado']['Aprovado'])
        self.assertNotIn('STOP', casos['pid_mudou']['trace'])
        self.assertIn('STOP', casos['TEST']['trace'])

    def test_ambiente_minimo_recusa_redirecionamentos(self):
        r=self.executar(r'''
$result=@()
foreach($nome in @('PGHOST','DATABASE_URL','HTTPS_PROXY','PYTHONPATH','GEREIGREJA_P313_RUN_ID')){
 $envTeste=@{SYSTEMROOT='C:\Windows'};$envTeste[$nome]='nao_imprimir'
 $ok=$false;try{New-GIC4Environment $envTeste|Out-Null}catch{$ok=$true};$result+=$ok
}
$filho=New-GIC4Environment @{SYSTEMROOT='C:\Windows';DJANGO_SETTINGS_MODULE='nao_imprimir'}
@{recusas=$result;settings=$filho.ContainsKey('DJANGO_SETTINGS_MODULE');temp=$filho.TEMP}|ConvertTo-Json -Compress
''')
        self.assertTrue(all(r['recusas']))
        self.assertFalse(r['settings'])
        self.assertEqual(r['temp'], r'C:\Users\ju_ju\AppData\Local\Temp')

    def test_bootstrap_python_compila_e_bloqueia_sql_durante_setup(self):
        import ast
        code=self.executar('(Get-GIC4PythonCode)|ConvertTo-Json -Compress')
        ast.parse(code)
        self.assertLess(code.index('impedir_arquivo_env(); impedir_dotenv()'), code.index('import django'))
        self.assertLess(code.index("patch.object(BaseDatabaseWrapper,'ensure_connection'"), code.index('django.setup()'))
        self.assertIn("os.environ['DJANGO_SETTINGS_MODULE']='core.settings_test_postgresql'",code)
        self.assertEqual(code.count('test_duas_resolucoes_reconciliam_renovacao_paga_uma_vez'),1)
        self.assertNotIn('call_command(\'migrate\'',code)
        self.assertIn("patch.object(type(connection),'_nodb_cursor',BaseDatabaseWrapper._nodb_cursor)",code)

    def test_comando_arbitrario_e_diretorio_c3_nao_chegam_a_process_start(self):
        r=self.executar(r'''
$c=[pscustomobject]@{Target=(Get-GIC4Target)}
$recusado=$false;try{Invoke-GIC4Native $c 'COMANDO_ARBITRARIO'|Out-Null}catch{$recusado=$true}
$c.Target.Data='C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data'
$c3=$false;try{Invoke-GIC4Native $c 'START'|Out-Null}catch{$c3=$true}
@{recusado=$recusado;c3=$c3}|ConvertTo-Json -Compress
''')
        self.assertTrue(r['recusado'])
        self.assertTrue(r['c3'])

    def test_preflight_real_com_consultas_simuladas_recusa_sem_criar(self):
        r=self.executar(r'''
$script:caso='ok'
function Test-Path {param($LiteralPath,$ErrorAction) return ($script:caso -eq 'diretorio')}
function Invoke-GIC4Native {param($c,$action)
 switch($action){
  'VERSION_PG' {if($script:caso -eq 'versao'){return 'postgres 99'};return 'postgres (PostgreSQL) 17.6'}
  'VERSION_CTL' {return 'pg_ctl (PostgreSQL) 17.6'}
  'PREFLIGHT_PY' {return '{}'}
  default {throw 'binario_nao_deve_ser_executado'}
 }
}
function Assert-GIC4Port {if($script:caso -in @('ocupada','indeterminada')){throw 'porta_recusada'};return $true}
$result=@()
foreach($caso in @('diretorio','versao','ocupada','indeterminada')){
 $script:caso=$caso;$ok=$false
 $c=[pscustomobject]@{Target=(Get-GIC4Target);Environment=@{}}
 try{Invoke-GIC4Action $c 'PREFLIGHT'|Out-Null}catch{$ok=$true}
 $result+=@{caso=$caso;recusado=$ok}
}
$result|ConvertTo-Json -Compress
''')
        self.assertTrue(all(v['recusado'] for v in r))

    def test_amostras_reais_do_guard_simuladas_sem_sockets(self):
        r=self.executar(r'''
$script:case='livre';$script:chamadas=0
function Get-GIPortSample {
 $script:chamadas++
 $listeners=@();$familias=@(2,23);$ok=$true
 switch($script:case){
  'ocupada' {$listeners=@(@{Endereco='0.0.0.0';PID=444})}
  'falha' {$ok=$false}
  'ipv6_ausente' {$familias=@(2)}
  'pid_outro' {$listeners=@(@{Endereco='127.0.0.1';PID=445})}
  'pid_correto' {$listeners=@(@{Endereco='127.0.0.1';PID=444})}
  'corrida' {if($script:chamadas -eq 2){$listeners=@(@{Endereco='::';PID=444})}}
 }
 return @{Ok=$ok;Listeners=$listeners;Familias=$familias}
}
function Start-Sleep {param($Milliseconds)}
$result=@()
foreach($case in @('livre','ocupada','falha','ipv6_ausente','corrida','pid_outro','pid_correto')){
 $script:case=$case;$script:chamadas=0;$aceito=$false
 try{if($case -like 'pid_*'){Assert-GIC4Port 444|Out-Null}else{Assert-GIC4Port|Out-Null};$aceito=$true}catch{}
 $result+=@{caso=$case;aceito=$aceito;amostras=$script:chamadas}
}
$result|ConvertTo-Json -Compress
''')
        for caso in r:
            self.assertEqual(caso['aceito'], caso['caso'] in ('livre','pid_correto'))
            self.assertEqual(caso['amostras'],2)

    def test_identidade_offline_incorreta_e_c3_recusadas(self):
        r=self.executar(r'''
$script:sid='9999999999999999999'
function Invoke-GIC4Native {param($c,$a) return "Database system identifier: $script:sid`nDatabase cluster state: shut down`n"}
$c=[pscustomobject]@{Cluster='9999999999999999999';Target=(Get-GIC4Target)}
$valido=(Get-GIC4Control $c).Cluster
$results=@()
foreach($sid in @('123','7714408141576184216','8888888888888888888')){
 $script:sid=$sid;$rejeitado=$false;try{Get-GIC4Control $c|Out-Null}catch{$rejeitado=$true};$results+=$rejeitado
}
@{valido=$valido;rejeitados=$results}|ConvertTo-Json -Compress
''')
        self.assertEqual(r['valido'],'9999999999999999999')
        self.assertTrue(all(r['rejeitados']))

    def test_bootstrap_em_python_novo_chega_a_atestacao_sem_conectar(self):
        resultado = self._bootstrap_em_python_novo(r'C:\Gereigreja', True)
        self.assertTrue(resultado['apps_ready'])
        self.assertFalse(resultado['diretorio_recusado'])

    def test_bootstrap_em_python_novo_recusa_diretorio_divergente_sem_conectar(self):
        resultado = self._bootstrap_em_python_novo(r'C:\bootstrap-ficticio-divergente', False)
        self.assertFalse(resultado['apps_ready'])
        self.assertTrue(resultado['diretorio_recusado'])

    def _bootstrap_em_python_novo(self, diretorio_simulado, deve_atestar):
        import sys
        code=self.executar('(Get-GIC4PythonCode)|ConvertTo-Json -Compress')
        prefix=r'''
from core.postgresql_homologacao import impedir_arquivo_env, impedir_dotenv
impedir_arquivo_env(); impedir_dotenv()
import os,sys,json
from pathlib import Path
from unittest.mock import patch
os.environ.update(GEREIGREJA_P313_CONFIRMAR='AUTORIZO_CLUSTER_DESCARTAVEL_P313',
 GEREIGREJA_P313_RUN_ID='781c38dbf7c8',GEREIGREJA_P313_CLUSTER_ID='9999999999999999999')
sys.argv=['bootstrap_descartavel','ONLINE']
cwd_real=os.getcwd()
# Simula somente a observacao do caminho no filho; nao altera seu diretorio real.
with patch('pathlib.Path.cwd',return_value=Path(DIRETORIO_SIMULADO)), \
 patch('socket.socket.connect',side_effect=AssertionError('REDE_PROIBIDA')), \
 patch('psycopg2.connect',side_effect=AssertionError('DRIVER_PROIBIDO')) as driver, \
 patch('django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection',side_effect=AssertionError('ATESTACAO_SEM_CONEXAO')) as atestacao:
 try:
  exec(CODE,{'__name__':'__main__'})
 except AssertionError as error:
  from django.apps import apps
  if DEVE_ATESTAR:
   assert str(error)=='ATESTACAO_SEM_CONEXAO', type(error).__name__
   assert apps.ready
   atestacao.assert_called_once()
  else:
   assert not str(error), type(error).__name__
   assert not apps.ready
   atestacao.assert_not_called()
  driver.assert_not_called()
  assert os.getcwd()==cwd_real
  print(json.dumps({'apps_ready':apps.ready,'conexoes':0,
                   'diretorio_recusado':not DEVE_ATESTAR,'cwd_real_preservado':True}))
 else:
  raise AssertionError('Bootstrap passou sem barreira de banco')
assert os.getcwd()==cwd_real
'''
        prefix=prefix.replace('DIRETORIO_SIMULADO',repr(diretorio_simulado))
        prefix=prefix.replace('DEVE_ATESTAR',repr(deve_atestar))
        prefix=prefix.replace('exec(CODE,', 'exec('+repr(code)+',')
        env={k:v for k,v in os.environ.items() if k.upper() in {
            'SYSTEMROOT','WINDIR','COMSPEC','PATH','USERPROFILE','LOCALAPPDATA'}}
        env.update(TEMP=r'C:\Users\ju_ju\AppData\Local\Temp',TMP=r'C:\Users\ju_ju\AppData\Local\Temp')
        r=subprocess.run([sys.executable,'-B','-c',prefix],cwd=ROOT,env=env,
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=40)
        self.assertEqual(r.returncode,0,r.stderr[-2000:])
        resultado=json.loads(r.stdout)
        self.assertEqual(resultado['conexoes'],0)
        self.assertTrue(resultado['cwd_real_preservado'])
        return resultado

    def test_quoting_windows_preserva_bootstrap_sem_executar_seu_conteudo(self):
        import sys
        body=r'''
$code=Get-GIC4PythonCode
$info=[Diagnostics.ProcessStartInfo]::new()
$info.FileName='__PYTHON__';$info.UseShellExecute=$false;$info.CreateNoWindow=$true
$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
$argsTeste=@('-B','-c','import sys,json; compile(sys.argv[1],"bootstrap","exec"); print(json.dumps({"compilado":True,"tamanho":len(sys.argv[1])}))',$code)
$info.Arguments=($argsTeste|ForEach-Object{ConvertTo-GIC4Argument ([string]$_)}) -join ' '
$p=[Diagnostics.Process]::new();$p.StartInfo=$info
try{
 [void]$p.Start();$out=$p.StandardOutput.ReadToEndAsync();$err=$p.StandardError.ReadToEndAsync()
 if(-not $p.WaitForExit(15000)){throw 'python_descartavel_timeout'}
 if($p.ExitCode -ne 0){throw $err.Result}
 $out.Result
}finally{$p.Dispose()}
'''.replace('__PYTHON__',sys.executable.replace("'","''"))
        self.assertTrue(self.executar(body)['compilado'])

class RetomadaC4Tests(unittest.TestCase):
    executar = EntradaC4Tests.executar

    def test_b2_antecedente_digest_terminal_e_processos(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='gi-b2-offline-') as root:
            path = Path(root)
            prior = dict(RUN_ID='2b6ec7637706', SystemIdentifier='7715242240236219104',
                Aprovado=False, VinculacaoConcluida=False, FalhaEtapa='BIND',
                Motivo='processo_c4_timeout_nao_repetir', EncerramentoConfirmado=True,
                Processo={'PID':3288}, ProcessosFilhosPendentes=[{'PID':30244}])
            (path/'0047-evidencia.json').write_text(json.dumps(prior), encoding='utf-8')
            (path/'retomada-BIND.claim').write_bytes(b'')
            (path/'stripe-recorrente-b1d2ec763706.claim').write_text('antecedente sintético', encoding='utf-8')
            before = {p.name:p.read_bytes() for p in path.iterdir()}
            rows = self.executar(r'''
$script:case='';$script:root='__ROOT__'
function Get-GIC4Target {param($RunId) return @{Root=$script:root;RunId='2b6ec7637706'}}
function Get-FileHash {param($LiteralPath,$Algorithm,$ErrorAction)
 $name=[IO.Path]::GetFileName($LiteralPath)
 $hash=switch($name){
  '0047-evidencia.json' {'FB1E1E61211DAF44DE426630174B023A6A6A2340B98823A17FFBABA982DBE4EA'}
  'retomada-BIND.claim' {'E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855'}
  default {'9438CBCABD3ED6A324CAC2F5C71F40E7BA0BE1CC464C7676CDB1030D0C76DA37'}
 }
 if($script:case -eq 'digest' -and $name -eq '0047-evidencia.json'){$hash='ALTERADO'}
 return @{Hash=$hash}
}
function Get-Process {param($Id,$ErrorAction)
 if($script:case -eq 'processo'){return @{Id=$Id}}
 if($script:case -eq 'permissao'){throw 'Acesso negado simulado'}
 $ex=[Management.Automation.ErrorRecord]::new([ArgumentException]::new('Ausente'),
   'NoProcessFoundForGivenId',[Management.Automation.ErrorCategory]::ObjectNotFound,$Id)
 throw $ex
}
$rows=@()
foreach($case in @('ok','digest','processo','permissao','alvo')){
 $script:case=$case
 $c=[pscustomobject]@{Target=@{Root=$script:root};Cluster='7715242240236219104';Antecedente=$null}
 if($case -eq 'alvo'){$c.Cluster='7714408141576184216'}
 $ok=$true;try{Assert-GIC4B2Antecedents $c}catch{$ok=$false}
 $rows+=@{case=$case;ok=$ok;anterior=$c.Antecedente}
}
$rows|ConvertTo-Json -Compress -Depth 5
'''.replace('__ROOT__', root.replace("'", "''")))
            self.assertTrue(rows[0]['ok'])
            self.assertEqual(rows[0]['anterior']['CodigoTerminal'], 20)
            self.assertEqual(rows[0]['anterior']['Tentativa'], 'b1d2ec763706')
            self.assertTrue(all(not row['ok'] for row in rows[1:]))
            for name, value in before.items(): self.assertEqual((path/name).read_bytes(), value)

    def test_b2_pipe_simulado_sem_segredo_em_argumentos_ambiente_e_evidencias(self):
        r = self.executar(r'''
$script:case='ok';$script:evidence=@();$script:sent=0;$script:secret='sk_test_B2SentinelaNaoLogar'
$script:originalInfo=${function:New-GIC4B2ChildInfo}
function New-GIC4B2ChildInfo {param($c)
 if($script:case -eq 'parametros'){throw $script:secret}
 return & $script:originalInfo $c
}
function Read-Host {param($Prompt,[switch]$AsSecureString)
 if(-not $AsSecureString){throw 'entrada_nao_oculta'}
 if($script:case -eq 'ausente'){return $null}
 if($script:case -eq 'leitura'){throw $script:secret}
 if($script:case -eq 'vazia'){return [Security.SecureString]::new()}
 if($script:case -eq 'formato'){return ConvertTo-SecureString 'ficticia_incompativel' -AsPlainText -Force}
 if($script:case -eq 'conversao'){
  $broken=ConvertTo-SecureString $script:secret -AsPlainText -Force
  $broken|Add-Member ScriptProperty Length {$this.Dispose();return 20} -Force
  return $broken
 }
 return ConvertTo-SecureString $script:secret -AsPlainText -Force
}
function Write-GIC4Evidence {param($c,$Value)
 if($script:case -eq 'evidencia' -and $Value -is [Collections.IDictionary] -and
   $Value['fase'] -eq 'PROCESSO_FILHO_IDENTIFICADO'){throw $script:secret}
 $script:evidence+=($Value|ConvertTo-Json -Compress -Depth 6)
}
function New-Object {param($TypeName)
 if($TypeName -cne 'Diagnostics.Process'){throw 'processo_arbitrario'}
 if($script:case -eq 'criacao'){throw $script:secret}
 $inputFake=[pscustomobject]@{}
 $inputFake|Add-Member ScriptMethod WriteLine {param($value)
  if($script:case -eq 'pipe'){throw $script:secret}
  if($value -ceq $script:secret){$script:sent++}elseif($value -cne 'C4_B2_CONTINUAR'){throw 'valor_inesperado'}
 }
 $inputFake|Add-Member ScriptMethod Flush {}
 $inputFake|Add-Member ScriptMethod Close {}
 $outputFake=[pscustomobject]@{}
 $outputFake|Add-Member ScriptMethod ReadLineAsync {
  $task=[Threading.Tasks.TaskCompletionSource[string]]::new()
  $text='C4_B2_CHAVE_RECEBIDA';if($script:case -eq 'sem_ack'){$text='INVALIDO'}
  $task.SetResult($text);return $task.Task
 }
 $outputFake|Add-Member ScriptMethod ReadToEndAsync {
  $task=[Threading.Tasks.TaskCompletionSource[string]]::new()
  $frame=@{run_id='2b6ec7637706';intencao_id=1;estado_pagamento='aguardando';
   customer='cus_VkGyNAXZ9fw4pK';subscription='sub_1UimuRAnZfni1bcXifrLMMOV';invoice='in_1UimuRAnZfni1bcX1T3CJmuv'}
  $task.SetResult($script:secret+"`nC4_VINCULACAO_JSON="+($frame|ConvertTo-Json -Compress));return $task.Task
 }
 $errorFake=[pscustomobject]@{}
 $errorFake|Add-Member ScriptMethod ReadToEndAsync {
  if($script:case -eq 'preparacao_pipe'){throw $script:secret}
  $task=[Threading.Tasks.TaskCompletionSource[string]]::new();$task.SetResult($script:secret);return $task.Task
 }
 $p=[pscustomobject]@{StartInfo=$null;Id=999;StartTime=[datetime]::UtcNow;HasExited=$false;ExitCode=0;
  StandardInput=$inputFake;StandardOutput=$outputFake;StandardError=$errorFake}
 if($script:case -eq 'metadados'){
  $p.StartTime='metadado_sintetico_incompativel'
 }
 $p|Add-Member ScriptMethod Start {if($script:case -eq 'inicio'){throw $script:secret};return $true}
 $p|Add-Member ScriptMethod WaitForExit {param($timeout)
  if($script:case -eq 'timeout'){return $false}
  $this.HasExited=$true;return $true
 }
 $p|Add-Member ScriptMethod Dispose {}
 return $p
}
function Invoke-GIC4Action {param($c,$action)
 $script:trace+=$action
 switch($action){
  'PREPARE_BIND_B2' {$script:lastContext=$c;Start-GIC4B2Child $c}
  'BIND_B2' {Complete-GIC4B2Child $c}
  'IDENTIFY' {return @{PID=111;Geracao='simulada'}}
  'FINAL' {return $true}
 }
}
$rows=@()
foreach($case in @('ok','vazia','pipe','sem_ack','timeout','ausente','leitura','formato','conversao','parametros','criacao','inicio','metadados','evidencia','preparacao_pipe')){
 $script:case=$case;$script:evidence=@();$script:sent=0;$script:trace=@();$script:lastContext=$null
 $ok=$true;$argsSafe=$true;$envSafe=$true;$reason=''
 $result=Invoke-GIC4Run 'AUTORIZO_VINCULACAO_B2_2b6ec7637706'
 $ok=$result.Aprovado;$reason=[string]$result.Motivo;$c=$script:lastContext
 if($null -ne $c.PreparedChild -and $null -ne $c.PreparedChild.StartInfo){
  $info=$c.PreparedChild.StartInfo
  $argsSafe=-not $info.Arguments.Contains($script:secret)
  $envSafe=-not (($info.EnvironmentVariables.Values -join '')).Contains($script:secret)
 }
 $rows+=@{case=$case;ok=$ok;argsSafe=$argsSafe;envSafe=$envSafe;
  evidenceSafe=(-not (($script:evidence -join '')).Contains($script:secret));sent=$script:sent;reason=$reason;
  postgresIniciado=($script:trace -contains 'START');reasonSafe=(-not $reason.Contains($script:secret));
  diagnostics=@($script:evidence|ForEach-Object{$_|ConvertFrom-Json}|Where-Object{$_.PSObject.Properties['fase'] -and $_.fase -eq 'FALHA_PREPARACAO_B2'})}
}
$rows|ConvertTo-Json -Compress -Depth 6
''')
        self.assertTrue(r[0]['ok'])
        self.assertEqual(r[0]['sent'], 1)
        for row in r[1:]: self.assertFalse(row['ok'], row['case'])
        self.assertTrue(all(row['argsSafe'] and row['envSafe'] and row['evidenceSafe'] for row in r))
        expected = {'ausente':'ENTRADA_AUSENTE','vazia':'ENTRADA_AUSENTE','leitura':'LEITURA_ENTRADA',
            'formato':'FORMATO_ENTRADA','conversao':'CONVERSAO_SECURESTRING','parametros':'PARAMETROS_PROCESSO',
            'criacao':'CRIACAO_FILHO','inicio':'INICIALIZACAO_FILHO','metadados':'METADADOS_FILHO',
            'pipe':'ESCRITA_PIPE','sem_ack':'CONFIRMACAO_RECEBIMENTO',
            'evidencia':'REGISTRO_EVIDENCIA','preparacao_pipe':'PREPARACAO_PIPE'}
        for row in r:
            self.assertTrue(row['reasonSafe'])
            if row['case'] in expected:
                self.assertFalse(row['postgresIniciado'], row['case'])
                self.assertEqual(row['reason'], 'b2_preparacao_' + expected[row['case']].lower())
                self.assertEqual(len(row['diagnostics']), 1)
                self.assertEqual(row['diagnostics'][0]['etapa'], expected[row['case']])

    def test_b2_claim_nova_exclusiva_sem_alterar_b1(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='gi-b2-claim-') as root:
            path = Path(root)
            (path/'data').mkdir()
            for name, data in {'retomada-BIND.claim':b'',
                    'stripe-recorrente-b1d2ec763706.claim':b'antecedente',
                    '0047-evidencia.json':b'{"preservar":true}'}.items():
                (path/name).write_bytes(data)
            before = {p.name:p.read_bytes() for p in path.iterdir() if p.is_file()}
            result = self.executar(r'''
function Test-Path {param($LiteralPath,$PathType) return (-not $LiteralPath.EndsWith('postmaster.pid'))}
function Invoke-GIC4Native {param($c,$action)
 if($action -eq 'VERSION_PG'){return 'postgres (PostgreSQL) 17.6'}
 if($action -eq 'VERSION_CTL'){return 'pg_ctl (PostgreSQL) 17.6'}
 throw 'binario_proibido'
}
function Get-GIC4Control {return @{Estado='shut down';Cluster='7715242240236219104'}}
function Assert-GIC4Port {return $true}
function Assert-GIC4B2Antecedents {param($c) $c.Antecedente=@{Tentativa='b1d2ec763706';CodigoTerminal=20}}
$t=Get-GIC4Target '2b6ec7637706';$t.Root='__ROOT__';$t.Data=Join-Path $t.Root 'data'
$duplicates=@()
foreach($n in @(1,2)){
 $c=[pscustomobject]@{Target=$t;Cluster='7715242240236219104';Environment=@{};RootOwned=$false;
  Ordinal=0;Operation='BIND';ResumeLock=$null;B2=$true;Antecedente=$null}
 $refused=$false
 try{Invoke-GIC4Action $c 'PREFLIGHT_RESUME'}catch{$refused=$true}
 finally{if($null -ne $c.ResumeLock){$c.ResumeLock.Dispose()}}
 $duplicates+=$refused
}
@{duplicates=$duplicates}|ConvertTo-Json -Compress
'''.replace('__ROOT__', root.replace("'", "''")))
            self.assertEqual(result['duplicates'], [False, True])
            for name, data in before.items(): self.assertEqual((path/name).read_bytes(), data)
            self.assertTrue((path/'retomada-BIND-b2d2ec763706.claim').exists())
            self.assertTrue((path/'0048-evidencia.json').exists())

    def test_b2_timeout_nao_e_ampliado_e_filho_usa_somente_pipe(self):
        source = SCRIPT.read_text(encoding='utf-8-sig')
        complete = source.split('function Complete-GIC4B2Child {',1)[1].split('function Close-GIC4B2Child {',1)[0]
        self.assertIn('180000-[int]$c.BindWatch.ElapsedMilliseconds', complete)
        self.assertNotIn('Read-Host', complete)
        info = source.split('function New-GIC4B2ChildInfo {',1)[1].split('function Start-GIC4B2Child {',1)[0]
        self.assertIn('RedirectStandardInput=$true', info)
        self.assertIn('UseShellExecute=$false', info)
        self.assertIn('--chave-pipe-b2', info)
        self.assertNotIn('$plain', info)

    def test_b2_falha_pipe_impede_start_sem_bootstrap(self):
        rows = self.executar(r'''
$script:trace=@();$script:failure=''
function Invoke-GIC4Action {param($c,$action)
 $script:trace+=$action
 if($action -ceq $script:failure){throw 'falha_sintetica'}
 if($action -eq 'IDENTIFY'){return @{PID=101;Geracao='original'}}
 if($action -eq 'FINAL'){return $true}
}
$rows=@()
foreach($failure in @('','PREPARE_BIND_B2','PREFLIGHT_RESUME','CONFIRM_BIND_B2','BIND_B2')){
 $script:failure=$failure;$script:trace=@()
 $r=Invoke-GIC4Run 'AUTORIZO_VINCULACAO_B2_2b6ec7637706'
 $rows+=@{failure=$failure;result=$r;trace=$script:trace}
}
$rows|ConvertTo-Json -Compress -Depth 8
''')
        for row in rows:
            self.assertEqual(row['result']['Aprovado'], row['failure'] == '')
            self.assertNotIn('INITDB', row['trace'])
            if row['failure'] in ('PREPARE_BIND_B2','PREFLIGHT_RESUME','CONFIRM_BIND_B2'):
                self.assertNotIn('START', row['trace'])
            else:
                self.assertLess(row['trace'].index('PREPARE_BIND_B2'), row['trace'].index('START'))
                self.assertIn('STOP', row['trace'])

    def test_retomada_reutiliza_ciclo_sem_bootstrap_destrutivo(self):
        source = SCRIPT.read_text(encoding='utf-8-sig')
        self.assertIn('RetomarVinculacaoC4', source)
        self.assertIn('ReceberInvoiceInicialC4', source)
        self.assertIn('7715242240236219104', source)
        self.assertIn('PREFLIGHT_RESUME', source)

    def test_fluxo_retomada_simulado_sem_initdb_schema_ou_test(self):
        rows = self.executar(r'''
$script:trace=@();$script:failure=''
function Invoke-GIC4Action {param($c,$action)
 $script:trace+=$action
 if($action -ceq $script:failure){throw 'falha_sintetica'}
 if($action -eq 'IDENTIFY'){return @{PID=101;Geracao='original'}}
 if($action -eq 'FINAL'){return $true}
}
$rows=@()
foreach($failure in @('','PREFLIGHT_RESUME','ONLINE','BIND','STOP','FINAL')){
 $script:failure=$failure;$script:trace=@()
 $result=Invoke-GIC4Run 'AUTORIZO_VINCULACAO_2b6ec7637706'
 $rows+=@{failure=$failure;result=$result;trace=$script:trace}
}
$rows|ConvertTo-Json -Depth 8 -Compress
''')
        for row in rows:
            self.assertEqual(row['result']['Aprovado'], not bool(row['failure']))
            self.assertEqual(row['result']['SystemIdentifier'], '7715242240236219104')
            for forbidden in ('INITDB','RESERVE','ADMIN','TEST','SCHEMA_FIXTURE','PROVISION_FIXTURE','RECEIVE'):
                self.assertNotIn(forbidden, row['trace'])
            if row['failure'] == 'PREFLIGHT_RESUME': self.assertNotIn('START', row['trace'])
            if row['failure'] == 'BIND': self.assertIn('STOP', row['trace'])

    def test_retomada_recusa_estado_identidade_e_porta_sem_start(self):
        import tempfile
        body = r'''
$script:case=''
function Test-Path {param($LiteralPath,$PathType) return (-not $LiteralPath.EndsWith('postmaster.pid'))}
function Invoke-GIC4Native {param($c,$action)
 switch($action){
  'VERSION_PG' {return 'postgres (PostgreSQL) 17.6'}
  'VERSION_CTL' {return 'pg_ctl (PostgreSQL) 17.6'}
  'CONTROL' {
   $sid='7715242240236219104';$state='shut down'
   if($script:case -eq 'identidade'){$sid='7714408141576184216'}
   if($script:case -eq 'ativa'){$state='in production'}
   if($script:case -eq 'incerta'){$state='unknown'}
   return "Database system identifier: $sid`nDatabase cluster state: $state`n"
  }
  default {throw 'binario_proibido'}
 }
}
function Assert-GIC4Port {throw 'porta_indeterminada'}
$rows=@()
foreach($case in @('identidade','ativa','incerta','porta')){
 $script:case=$case
$t=Get-GIC4Target '2b6ec7637706';$t.Root='__ROOT__';$t.Data=Join-Path $t.Root 'data'
$c=[pscustomobject]@{Target=$t;Cluster='7715242240236219104';Environment=@{};ResumeLock=$null}
$reason='';try{Invoke-GIC4Action $c 'PREFLIGHT_RESUME'}catch{$reason=$_.Exception.Message}
if($null -ne $c.ResumeLock){$c.ResumeLock.Dispose()}
$rows+=@{case=$case;reason=$reason}
}
$rows|ConvertTo-Json -Compress
'''
        with tempfile.TemporaryDirectory(prefix='gi-c4-offline-') as root:
            (Path(root)/'data').mkdir()
            rows = self.executar(body.replace('__ROOT__', root.replace("'", "''")))
        self.assertEqual({row['case']: row['reason'] for row in rows}, {
            'identidade': 'system_identifier_divergente', 'ativa': 'fixture_nao_encerrada',
            'incerta': 'fixture_nao_encerrada', 'porta': 'porta_indeterminada'})

    def test_novas_entradas_exigem_tokens_exatos_sem_operacoes(self):
        exe = Path(os.environ['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        for flag in ('-RetomarVinculacaoC4', '-ReceberInvoiceInicialC4'):
            # Avalia o contrato de argumentos em memória, sem alterar ExecutionPolicy.
            code = "& ([scriptblock]::Create([IO.File]::ReadAllText('" + str(SCRIPT) + "'))) " + flag + " INVALIDO"
            result = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command', code],
                                    capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 20)

    def test_diretorio_ausente_pid_presente_e_alvo_divergente_recusados(self):
        rows = self.executar(r'''
$script:case=''
function Test-Path {param($LiteralPath,$PathType) return ($script:case -eq 'pid_presente')}
function Invoke-GIC4Native {throw 'nao_deve_chegar_ao_binario'}
$rows=@()
foreach($case in @('diretorio_ausente','pid_presente','alvo_divergente')){
 $script:case=$case;$t=Get-GIC4Target '2b6ec7637706'
 if($case -eq 'alvo_divergente'){$t.RunId='a63388b04844'}
 $c=[pscustomobject]@{Target=$t;Cluster='7715242240236219104'}
 $reason='';try{Invoke-GIC4Action $c 'PREFLIGHT_RESUME'}catch{$reason=$_.Exception.Message}
 $rows+=@{case=$case;reason=$reason}
}
$rows|ConvertTo-Json -Compress
''')
        self.assertTrue(all(row['reason'] == 'fixture_retomada_incompativel' for row in rows))

    def test_retomada_preserva_arquivos_anteriores_e_claim_exclusiva(self):
        import tempfile
        with tempfile.TemporaryDirectory(prefix='gi-c4-offline-') as root:
            path = Path(root)
            (path/'0028-evidencia.json').write_text('{"preservar":true}', encoding='utf-8')
            (path/'c4.claim').write_text('anterior', encoding='ascii')
            (path/'data').mkdir()
            before = {p.name: p.read_bytes() for p in path.iterdir() if p.is_file()}
            result = self.executar(r'''
function Test-Path {param($LiteralPath,$PathType) return (-not $LiteralPath.EndsWith('postmaster.pid'))}
function Invoke-GIC4Native {param($c,$action)
 if($action -eq 'VERSION_PG'){return 'postgres (PostgreSQL) 17.6'}
 if($action -eq 'VERSION_CTL'){return 'pg_ctl (PostgreSQL) 17.6'}
 throw 'binario_proibido'
}
function Get-GIC4Control {return @{Estado='shut down';Cluster='7715242240236219104'}}
function Assert-GIC4Port {return $true}
$t=Get-GIC4Target '2b6ec7637706';$t.Root='__ROOT__';$t.Data=Join-Path $t.Root 'data'
$c=[pscustomobject]@{Target=$t;Cluster='7715242240236219104';Environment=@{};RootOwned=$false;Ordinal=0;Operation='BIND';ResumeLock=$null}
Invoke-GIC4Action $c 'PREFLIGHT_RESUME'
$duplicate=$false;try{Invoke-GIC4Action $c 'PREFLIGHT_RESUME'}catch{$duplicate=$true}
$c2=[pscustomobject]@{Target=$t;Cluster='7715242240236219104';Environment=@{};RootOwned=$false;Ordinal=0;Operation='RECEIVE';ResumeLock=$null}
$concurrent=$false;try{Invoke-GIC4Action $c2 'PREFLIGHT_RESUME'}catch{$concurrent=$true}
$ordinal=$c.Ordinal;$c.ResumeLock.Dispose()
@{duplicate=$duplicate;ordinal=$ordinal;concurrent=$concurrent}|ConvertTo-Json -Compress
'''.replace('__ROOT__', str(path).replace("'", "''")))
            self.assertTrue(result['duplicate'])
            self.assertTrue(result['concurrent'])
            self.assertFalse((path/'retomada-RECEIVE.claim').exists())
            self.assertEqual(result['ordinal'], 29)
            for name, content in before.items(): self.assertEqual((path/name).read_bytes(), content)
            self.assertTrue((path/'0029-evidencia.json').exists())


for _case in ('antigo','processo_diferente','runspace_diferente','consumido','serializado'):
    def _make(case):
        def test(self): self.assertTrue(self.results[case]['rejeitado'])
        return test
    setattr(CoordenacaoPowerShellManualTests, 'test_recibo_'+_case, _make(_case))
