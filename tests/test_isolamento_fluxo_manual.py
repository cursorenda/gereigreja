"""8AC: isolamento no limite de criação do filho, sem preflight operacional."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from core.worker_8t_preparado import ambiente_filho_worker

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'scripts/homologacao/Iniciar-PreflightIsolado.ps1'


class AmbienteWorkerTests(unittest.TestCase):
    def test_settings_herdado_removido_so_no_mapping_filho(self):
        parent={'SystemRoot':os.environ['SYSTEMROOT'],'DJANGO_SETTINGS_MODULE':'core.test_settings'}
        original=dict(parent);child=ambiente_filho_worker(parent)
        self.assertEqual(parent,original)
        self.assertNotIn('DJANGO_SETTINGS_MODULE',child)
        self.assertNotIn('core.test_settings',child.values())

    def test_ausencia_de_settings_nao_inventa_fallback(self):
        self.assertNotIn('DJANGO_SETTINGS_MODULE',ambiente_filho_worker({}))

    def test_libpq_e_outros_overrides_nao_sao_descartados_silenciosamente(self):
        for key in ('PGHOST','PGSERVICE','DATABASE_URL','HTTPS_PROXY','GEREIGREJA_AUTORIZAR'):
            parent={key:'sintetico','DJANGO_SETTINGS_MODULE':'core.test_settings'}
            with self.subTest(key=key),self.assertRaises(ValueError):ambiente_filho_worker(parent)
            self.assertIn(key,parent)

    def test_worker_filho_seleciona_protegido_apos_guardas_em_processo_novo(self):
        parent={k:v for k,v in os.environ.items() if k.upper() in
                {'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','COMSPEC','LOCALAPPDATA','USERPROFILE'}}
        parent['DJANGO_SETTINGS_MODULE']='core.test_settings';snapshot=dict(parent)
        code=r'''
import sys,json
from core.postgresql_homologacao import impedir_arquivo_env,impedir_dotenv
impedir_arquivo_env();impedir_dotenv()
assert 'django' not in sys.modules
from core.worker_8t_preparado import Worker8TPreparado
r=Worker8TPreparado().validar_descartavel('Descartavel!8AC_az9','Descartavel!8AC_az9')
from django.conf import settings
assert settings.SETTINGS_MODULE=='core.settings_test_postgresql'
assert settings.DATABASES['default']['NAME']=='p313_a63388b04844_test'
assert r['inicializacao']['bloqueios']==[]
assert r['inicializacao']['setup_calls']==1
try:open('arquivo-inexistente-8ac/.env')
except PermissionError:pass
else:raise AssertionError('Guarda dotenv ausente.')
print(json.dumps({'protegido':True,'setup_unico':True,'sem_conexao':True}))
'''
        r=subprocess.run([sys.executable,'-B','-c',code],env=ambiente_filho_worker(parent),
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=40)
        self.assertEqual(r.returncode,0,'Worker isolado recusado; saída omitida.')
        self.assertEqual(parent,snapshot)
        self.assertNotIn('Descartavel!8AC_az9',r.stdout+r.stderr)
        receipt=json.loads([x for x in r.stdout.splitlines() if x.startswith('{')][-1])
        self.assertTrue(receipt['protegido'])

    def test_worker_sem_isolamento_recusa_core_test_settings_antes_django(self):
        env={k:v for k,v in os.environ.items() if k.upper() in
             {'SYSTEMROOT','WINDIR','PATH','TEMP','TMP','COMSPEC'}}
        env['DJANGO_SETTINGS_MODULE']='core.test_settings'
        code=r'''
from core.postgresql_homologacao import impedir_arquivo_env,impedir_dotenv
impedir_arquivo_env();impedir_dotenv()
import sys
from core.worker_8t_preparado import Worker8TPreparado
from core.preflight_senha_homologacao import PreflightRecusado
try:Worker8TPreparado().validar_descartavel('Descartavel!8AC_az9','Descartavel!8AC_az9')
except PreflightRecusado:pass
else:raise AssertionError('Settings herdado aceito.')
assert 'django' not in sys.modules
'''
        r=subprocess.run([sys.executable,'-B','-c',code],env=env,capture_output=True,timeout=20)
        self.assertEqual(r.returncode,0,'Rota sem isolamento deixou de recusar.')


class AmbientePowerShellFilhoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        code=r'''
$ErrorActionPreference='Stop';Set-StrictMode -Version Latest
$tokens=$null;$errors=$null
$tree=[System.Management.Automation.Language.Parser]::ParseFile('__SCRIPT__',[ref]$tokens,[ref]$errors)
if($errors.Count -ne 0){throw 'Lançador ausente ou inválido'}
foreach($d in $tree.EndBlock.Statements){if($d -is [System.Management.Automation.Language.FunctionDefinitionAst]){. ([scriptblock]::Create($d.Extent.Text))}}
$parent=@{SystemRoot='C:\Windows';DJANGO_SETTINGS_MODULE='core.test_settings'}
$result=New-GIReadOnlyChildInfo $parent
$empty=New-GIReadOnlyChildInfo @{SystemRoot='C:\Windows'}
$actualBefore=[Environment]::GetEnvironmentVariable('DJANGO_SETTINGS_MODULE','Process')
$actualChild=New-GIReadOnlyChildInfo ([Environment]::GetEnvironmentVariables())
$actualAfter=[Environment]::GetEnvironmentVariable('DJANGO_SETTINGS_MODULE','Process')
$refused=@()
foreach($key in @('PGHOST','PGSERVICE','DATABASE_URL','HTTPS_PROXY','GEREIGREJA_AUTORIZAR')) {
 $bad=@{SystemRoot='C:\Windows';DJANGO_SETTINGS_MODULE='core.test_settings'};$bad[$key]='sintetico'
 $blocked=$false;try{New-GIReadOnlyChildInfo $bad|Out-Null}catch{$blocked=$true}
 $refused+=$blocked
}
@{pai_preservado=($parent.DJANGO_SETTINGS_MODULE -ceq 'core.test_settings');
  filho_sem_settings=(-not $result.Info.EnvironmentVariables.ContainsKey('DJANGO_SETTINGS_MODULE'));
  sem_settings_ausente=(-not $empty.Info.EnvironmentVariables.ContainsKey('DJANGO_SETTINGS_MODULE'));
  pai_real_preservado=($actualBefore -ceq $actualAfter -and $actualAfter -ceq 'core.test_settings');
  filho_real_sem_settings=(-not $actualChild.Info.EnvironmentVariables.ContainsKey('DJANGO_SETTINGS_MODULE'));
  decisao=$result.Decisao;argumentos=$result.Info.Arguments;shell=$result.Info.UseShellExecute;
  stdout_capturado=$result.Info.RedirectStandardOutput;stderr_capturado=$result.Info.RedirectStandardError;
  comandos=@($tree.FindAll({param($n) $n -is [System.Management.Automation.Language.CommandAst]},$true)|ForEach-Object{$_.GetCommandName()}|Sort-Object -Unique);
  sem_elevacao=([string]::IsNullOrEmpty($result.Info.Verb));recusados=$refused}|ConvertTo-Json -Compress -Depth 5
'''
        code=code.replace('__SCRIPT__',str(SCRIPT).replace("'","''"))
        exe=Path(os.environ['SYSTEMROOT'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        env={k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','COMSPEC','TEMP','TMP'}}
        env['DJANGO_SETTINGS_MODULE']='core.test_settings'
        r=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-Command',code],env=env,
            capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=25)
        if r.returncode or r.stderr.strip():raise AssertionError('Harness de ambiente recusado: '+r.stderr[-1000:])
        cls.result=json.loads(r.stdout)

    def test_pai_preservado_e_filho_sem_settings_herdado(self):
        self.assertTrue(self.result['pai_preservado'])
        self.assertTrue(self.result['filho_sem_settings'])
        self.assertTrue(self.result['sem_settings_ausente'])
        self.assertTrue(self.result['pai_real_preservado'])
        self.assertTrue(self.result['filho_real_sem_settings'])

    def test_outros_overrides_sao_recusados(self):self.assertTrue(all(self.result['recusados']))

    def test_destino_fixo_somente_preflight_sem_elevacao(self):
        self.assertIn('Preflight-LeituraPostgresql.ps1',self.result['argumentos'])
        self.assertNotIn('-Command',self.result['argumentos'])
        self.assertFalse(self.result['shell'])
        self.assertTrue(self.result['sem_elevacao'])
        self.assertTrue(self.result['stdout_capturado'])
        self.assertTrue(self.result['stderr_capturado'])

    def test_decisao_sanitizada_sem_valor_herdado(self):
        encoded=json.dumps(self.result['decisao'])
        self.assertNotIn('core.test_settings',encoded)
        self.assertTrue(self.result['decisao']['SettingsHerdadoOmitido'])

    def test_arquivo_nao_contem_rotas_operacionais(self):
        text=SCRIPT.read_text(encoding='utf-8').lower()
        # Nome de binario como campo do relatorio nao e um comando executado.
        self.assertNotIn('pg_ctl',[str(x).lower() for x in self.result['comandos']])
        for forbidden in ('get-credential','read-host','set-content','out-file',
                          'setenvironmentvariable','executionpolicy','runas','start-process'):
            self.assertNotIn(forbidden,text)
