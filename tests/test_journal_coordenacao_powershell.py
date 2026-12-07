"""Journal 8AA: somente diretórios efêmeros fora do repositório, preservados."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import uuid
from tests.test_coordenacao_powershell_manual import HARNESS, SCRIPT

EXTENSION = r'''
$script:Case='ok';$script:Starts=0;$script:Stops=0;$script:Ops=0;$script:Queries=0
$script:SyncStages=@()
$journal=New-GICoordTestJournal '__GOOD__' {param($stage) $script:SyncStages+=$stage}
$startOriginal=$adapters.Start;$stopOriginal=$adapters.Stop
$adapters.Start={
 $last=Get-ChildItem -LiteralPath '__GOOD__' -Filter '*.json' | Sort-Object Name | Select-Object -Last 1
 $script:StateBeforeStart=(Get-Content -Raw -LiteralPath $last.FullName | ConvertFrom-Json).Estado
 & $startOriginal
}
$adapters.Stop={param($process,$mode)
 $last=Get-ChildItem -LiteralPath '__GOOD__' -Filter '*.json' | Sort-Object Name | Select-Object -Last 1
 $script:StateBeforeStop=(Get-Content -Raw -LiteralPath $last.FullName | ConvertFrom-Json).Estado
 & $stopOriginal $process $mode
}
$result=Invoke-GICoordSimulation $adapters $journal
$adapters.Start=$startOriginal;$adapters.Stop=$stopOriginal
$records=@(Get-ChildItem -LiteralPath '__GOOD__' -Filter '*.json' | Sort-Object Name | ForEach-Object {Get-Content -Raw -LiteralPath $_.FullName|ConvertFrom-Json})
$reopen=$false
try{New-GICoordTestJournal '__GOOD__'|Out-Null}catch{$reopen=$true}
$reuse=Invoke-GICoordSimulation $adapters $journal
$ctx=New-GICoordContext;$invalid=$false
try{Move-GICoordState $ctx 'OPERACAO_AUTORIZADA' $null}catch{$invalid=$true}
$ctx=New-GICoordContext
foreach($state in @('PREFLIGHT_APROVADO','PORTA_ATESTADA','START_INTENCIONADO')){Move-GICoordState $ctx $state $null}
$second=$false
try{Move-GICoordState $ctx 'START_INTENCIONADO' $null}catch{$second=$true}
$bad=New-GICoordTestJournal '__BAD__' {param($stage) if($stage -eq 'antes_flush'){throw 'Falha sintetica de persistencia'}}
$script:Starts=0;$script:Stops=0;$failure=Invoke-GICoordSimulation $adapters $bad
$badFiles=@(Get-ChildItem -LiteralPath '__BAD__' -Filter '*.pending')
$startsAfterFailure=$script:Starts
$incompleteRejected=$false
try{New-GICoordTestJournal '__BAD__'|Out-Null}catch{$incompleteRejected=$true}
$interrupt=New-GICoordTestJournal '__INTERRUPT__'
$interruptedAdapters=$adapters.PSObject.Copy()
$interruptedAdapters.Stop={param($process,$mode) $script:Stops++;throw [OperationCanceledException]::new()}
$script:Starts=0;$script:Stops=0
$interruptedResult=Invoke-GICoordSimulation $interruptedAdapters $interrupt
$interruptedStates=@(Get-ChildItem -LiteralPath '__INTERRUPT__' -Filter '*.json'|Sort-Object Name|ForEach-Object{(Get-Content -Raw -LiteralPath $_.FullName|ConvertFrom-Json).Estado})
$collision=New-GICoordTestJournal '__COLLISION__' {param($stage)
 if($stage -eq 'antes_publicar'){[IO.File]::WriteAllText([IO.Path]::Combine('__COLLISION__','000001.json'),'historico-sintetico')}
}
$script:Starts=0
$collisionResult=Invoke-GICoordSimulation $adapters $collision
$collisionUnchanged=[IO.File]::ReadAllText([IO.Path]::Combine('__COLLISION__','000001.json')) -ceq 'historico-sintetico'
$script:Commits=0
$publishedIntent=New-GICoordTestJournal '__PUBLISHED__' {param($stage)
 if($stage -eq 'apos_flush_publicado'){$script:Commits++;if($script:Commits -eq 3){throw 'Falha apos intencao publicada'}}
}
$script:Starts=0
$publishedResult=Invoke-GICoordSimulation $adapters $publishedIntent
$publishedStates=@(Get-ChildItem -LiteralPath '__PUBLISHED__' -Filter '*.json'|Sort-Object Name|ForEach-Object{(Get-Content -Raw -LiteralPath $_.FullName|ConvertFrom-Json).Estado})
@{resultado=$result;estados=@($records|ForEach-Object{$_.Estado});registros=$records;
  sincronizacoes=$script:SyncStages;reabertura_recusada=$reopen;reutilizacao=$reuse;
  transicao_invalida_recusada=$invalid;segundo_start_recusado=$second;
  falha_escrita=$failure;starts_apos_falha=$startsAfterFailure;pending_preservado=($badFiles.Count -gt 0);
  estado_antes_start=$script:StateBeforeStart;estado_antes_stop=$script:StateBeforeStop;
  incompleto_recusado=$incompleteRejected;interrupcao_stop=$interruptedResult;estados_interrupcao=$interruptedStates;
  colisao=$collisionResult;historico_preservado=$collisionUnchanged;intencao_publicada=$publishedResult;estados_publicados=$publishedStates;
  texto_registros=($records|ConvertTo-Json -Depth 8 -Compress)} | ConvertTo-Json -Depth 12 -Compress
'''


class JournalCoordenacaoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = Path(tempfile.gettempdir()) / ('gereigreja-8aa-test-' + uuid.uuid4().hex)
        cls.bad = Path(tempfile.gettempdir()) / ('gereigreja-8aa-test-' + uuid.uuid4().hex)
        cls.interrupt = Path(tempfile.gettempdir()) / ('gereigreja-8aa-test-' + uuid.uuid4().hex)
        cls.collision = Path(tempfile.gettempdir()) / ('gereigreja-8aa-test-' + uuid.uuid4().hex)
        cls.published = Path(tempfile.gettempdir()) / ('gereigreja-8aa-test-' + uuid.uuid4().hex)
        for path in (cls.good,cls.bad,cls.interrupt,cls.collision,cls.published):path.mkdir()
        code = HARNESS.replace('$results|ConvertTo-Json -Compress -Depth 10', EXTENSION)
        code = (code.replace('__SCRIPT__', str(SCRIPT).replace("'", "''"))
                    .replace('__GOOD__', str(cls.good)).replace('__BAD__', str(cls.bad))
                    .replace('__INTERRUPT__', str(cls.interrupt))
                    .replace('__COLLISION__', str(cls.collision)).replace('__PUBLISHED__', str(cls.published)))
        exe = Path(os.environ['SYSTEMROOT']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {'SYSTEMROOT','WINDIR','TEMP','TMP','COMSPEC'}}
        r = subprocess.run([str(exe), '-NoProfile', '-NonInteractive', '-Command', code],
            env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45)
        if r.returncode or r.stderr.strip():
            raise AssertionError('Journal offline recusado: ' + r.stderr[-1500:])
        cls.result = json.loads(r.stdout)

    def test_todos_estados_e_transicoes_explicitas(self):
        self.assertEqual(self.result['estados'], ['PREFLIGHT_APROVADO','PORTA_ATESTADA',
            'START_INTENCIONADO','START_EXECUTADO','IDENTIDADE_CONFIRMADA','OPERACAO_AUTORIZADA',
            'STOP_INTENCIONADO','STOP_EXECUTADO','ENCERRADO'])

    def test_intencoes_duraveis_antes_das_acoes_criticas(self):
        self.assertTrue(self.result['resultado']['Aprovado'])
        stages = self.result['sincronizacoes']
        self.assertEqual(stages.count('apos_flush_publicado'), len(self.result['registros']))
        self.assertEqual(stages.count('antes_publicar'), len(self.result['registros']))
        self.assertEqual(self.result['estado_antes_start'], 'START_INTENCIONADO')
        self.assertEqual(self.result['estado_antes_stop'], 'STOP_INTENCIONADO')
        self.assertEqual(self.result['registros'][-1]['CodigoStop'], 0)

    def test_transicao_direta_para_operacao_recusada(self):
        self.assertTrue(self.result['transicao_invalida_recusada'])

    def test_segundo_start_recusado(self):
        self.assertTrue(self.result['segundo_start_recusado'])

    def test_journal_antigo_nao_e_autorizacao(self):
        self.assertTrue(self.result['reabertura_recusada'])
        self.assertFalse(self.result['reutilizacao']['Aprovado'])
        self.assertEqual(self.result['reutilizacao']['TentativasStart'], 0)

    def test_falha_de_flush_impede_start_e_preserva_incompleto(self):
        self.assertEqual(self.result['starts_apos_falha'], 0)
        self.assertFalse(self.result['falha_escrita']['Aprovado'])
        self.assertTrue(self.result['pending_preservado'])

    def test_journal_sem_credenciais_e_com_identidade(self):
        text = self.result['texto_registros'].lower()
        for word in ('password','senha','cookie','secret','token','hash','credential'):
            self.assertNotIn(word, text)
        self.assertIn('7714408141576184216', text)
        self.assertIn('a63388b04844', text)

    def test_publicacao_em_arquivos_exclusivos_sem_cleanup(self):
        self.assertTrue((self.good / 'journal.claim').is_file())
        self.assertEqual(len(list(self.good.glob('*.json'))), len(self.result['registros']))
        self.assertFalse(list(self.good.glob('*.pending')))
        self.assertTrue(self.bad.exists())

    def test_journal_incompleto_nao_reabre(self):
        self.assertTrue(self.result['incompleto_recusado'])

    def test_interrupcao_stop_preserva_estado_e_nao_repete(self):
        result = self.result['interrupcao_stop']
        self.assertFalse(result['Aprovado'])
        self.assertEqual(result['TentativasStop'], 1)
        self.assertEqual(result['EstadoFinal'], 'FALHA_BLOQUEADA')
        states = self.result['estados_interrupcao']
        self.assertEqual(states[-2:], ['STOP_INTENCIONADO', 'FALHA_BLOQUEADA'])
        self.assertNotIn('STOP_EXECUTADO', states)

    def test_publicacao_nao_sobrescreve_registro_anterior(self):
        self.assertTrue(self.result['historico_preservado'])
        self.assertFalse(self.result['colisao']['Aprovado'])
        self.assertEqual(self.result['colisao']['TentativasStart'], 0)

    def test_intencao_publicada_nao_significa_start_confirmado(self):
        self.assertEqual(self.result['intencao_publicada']['TentativasStart'], 0)
        self.assertFalse(self.result['intencao_publicada']['Aprovado'])
        self.assertEqual(self.result['estados_publicados'][-1], 'START_INTENCIONADO')
        self.assertNotIn('START_EXECUTADO', self.result['estados_publicados'])
