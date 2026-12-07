#Requires -Version 5.1
param([switch]$Plano, [string]$ExecutarC4='', [string]$ProvisionarRenovacaoC4='',
    [string]$RetomarVinculacaoC4='', [string]$ReceberInvoiceInicialC4='', [string]$RetomarVinculacaoB2C4='')
<#
8AA/C3: preparacao fechada, SEM adaptadores operacionais habilitados.
Entrada C4 independente, alvo fixo, somente com opt-in operacional especifico.
O supervisor 8T consumido nao e substituido ou chamado por este arquivo.
Invocacao sem opt-in C4 mostra o plano e termina com codigo 20.
#>
Set-StrictMode -Version Latest

function New-GICoordTestJournal {
    param([string]$Directory, [scriptblock]$Fault=$null)
    # Esta fabrica existe SOMENTE para testes descartaveis. Nao ha fabrica operacional.
    $path=[IO.Path]::GetFullPath($Directory)
    $parent=[IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
    if ([IO.Path]::GetDirectoryName($path) -ine $parent -or
        [IO.Path]::GetFileName($path) -notmatch '^gereigreja-8aa-test-[a-f0-9]{32}$' -or
        -not [IO.Directory]::Exists($path)) { throw 'journal_fora_de_diretorio_descartavel' }
    $cursor=[IO.DirectoryInfo]::new($path)
    while ($null -ne $cursor) {
        if (($cursor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'journal_reparse_recusado' }
        $cursor=$cursor.Parent
    }
    if ([IO.Directory]::GetFileSystemEntries($path).Count -ne 0) { throw 'journal_anterior_nao_reutilizavel' }
    $claim=[IO.FileStream]::new([IO.Path]::Combine($path,'journal.claim'),[IO.FileMode]::CreateNew,
        [IO.FileAccess]::Write,[IO.FileShare]::None,4096,[IO.FileOptions]::WriteThrough)
    try {
        $bytes=[Text.UTF8Encoding]::new($false).GetBytes('8AA-TEST-ONLY|a63388b04844|NAO_INICIADO')
        $claim.Write($bytes,0,$bytes.Length);$claim.Flush($true)
    } finally {$claim.Dispose()}
    return [pscustomobject]@{Path=$path;Ordinal=0;Failed=$false;Fault=$Fault;
        ContextNonce=$null;ProcessId=$PID;Runspace=[runspace]::DefaultRunspace.InstanceId}
}

function Write-GICoordJournal {
    param($Journal,$Context,[string]$State)
    if ($Journal.Failed -or $Journal.ProcessId -ne $PID -or
        $Journal.Runspace -ne [runspace]::DefaultRunspace.InstanceId -or
        ($null -ne $Journal.ContextNonce -and $Journal.ContextNonce -ne $Context.Nonce)) {
        throw 'journal_fechado_ou_contexto_divergente'
    }
    if ($State -notin @('PREFLIGHT_APROVADO','PORTA_ATESTADA','START_INTENCIONADO','START_EXECUTADO',
        'IDENTIDADE_CONFIRMADA','OPERACAO_AUTORIZADA','STOP_INTENCIONADO','STOP_EXECUTADO','ENCERRADO','FALHA_BLOQUEADA')) {throw 'estado_journal_invalido'}
    if ($null -ne $Context.PostmasterGeneration -and
        $Context.PostmasterGeneration -notmatch '^(?:[0-9]{1,20}|instancia-sintetica-[0-9]+)$') {throw 'geracao_fora_do_contrato'}
    $Journal.ContextNonce=$Context.Nonce
    $next=$Journal.Ordinal+1
    $pending=[IO.Path]::Combine($Journal.Path,('{0:D6}.pending' -f $next))
    $published=[IO.Path]::Combine($Journal.Path,('{0:D6}.json' -f $next))
    try {
        $entry=[pscustomobject]@{RUN_ID='a63388b04844';Esperado=(Get-GICoordTarget);
            Sequencia=$next;Anterior=$Context.State;Estado=$State;Contexto=[string]$Context.Nonce;
            PID=$Context.PostmasterPid;Geracao=$Context.PostmasterGeneration;
            CodigoStart=$Context.StartExit;CodigoStop=$Context.StopExit;UTC=[datetime]::UtcNow.ToString('o')}
        $bytes=[Text.UTF8Encoding]::new($false).GetBytes(($entry|ConvertTo-Json -Depth 5 -Compress))
        $stream=[IO.FileStream]::new($pending,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,
            [IO.FileShare]::None,4096,[IO.FileOptions]::WriteThrough)
        try {
            $stream.Write($bytes,0,$bytes.Length)
            if ($null -ne $Journal.Fault) {& ($Journal.Fault) 'antes_flush'}
            $stream.Flush($true)
            if ($null -ne $Journal.Fault) {& ($Journal.Fault) 'apos_flush'}
        } finally {$stream.Dispose()}
        if ($null -ne $Journal.Fault) {& ($Journal.Fault) 'antes_publicar'}
        # Rename no mesmo diretorio, sem sobrescrita; pending nunca autoriza acao.
        [IO.File]::Move($pending,$published)
        $committed=[IO.FileStream]::new($published,[IO.FileMode]::Open,[IO.FileAccess]::ReadWrite,
            [IO.FileShare]::Read,4096,[IO.FileOptions]::WriteThrough)
        try {$committed.Flush($true)} finally {$committed.Dispose()}
        if ($null -ne $Journal.Fault) {& ($Journal.Fault) 'apos_flush_publicado'}
        $Journal.Ordinal=$next
    } catch {
        $Journal.Failed=$true
        throw
    }
}

function Move-GICoordState {
    param($Context,[string]$Next,$Journal)
    $allowed=@{
        NAO_INICIADO=@('PREFLIGHT_APROVADO');PREFLIGHT_APROVADO=@('PORTA_ATESTADA')
        PORTA_ATESTADA=@('START_INTENCIONADO');START_INTENCIONADO=@('START_EXECUTADO')
        START_EXECUTADO=@('IDENTIDADE_CONFIRMADA');IDENTIDADE_CONFIRMADA=@('OPERACAO_AUTORIZADA')
        OPERACAO_AUTORIZADA=@('STOP_INTENCIONADO');STOP_INTENCIONADO=@('STOP_EXECUTADO')
        STOP_EXECUTADO=@('ENCERRADO');FALHA_BLOQUEADA=@('STOP_INTENCIONADO');ENCERRADO=@()
    }
    if (-not $allowed.ContainsKey($Context.State)) {throw 'estado_desconhecido'}
    if ($Next -eq 'FALHA_BLOQUEADA') {
        if ($Context.State -in @('ENCERRADO','FALHA_BLOQUEADA')) {throw 'estado_terminal'}
    } elseif ($Next -notin $allowed[$Context.State]) {throw 'transicao_proibida'}
    if ($Context.Blocked -and $Next -notin @('STOP_INTENCIONADO','STOP_EXECUTADO','ENCERRADO','FALHA_BLOQUEADA')) {throw 'novas_operacoes_bloqueadas'}
    if ($Next -eq 'START_INTENCIONADO') {
        if ($Context.StartClaimed) {throw 'segundo_start_proibido'}
        $Context.StartClaimed=$true
    }
    if ($Next -eq 'STOP_INTENCIONADO' -and ($null -eq $Context.PostmasterPid -or $null -eq $Context.PostmasterGeneration)) {throw 'sem_instancia_propria'}
    try {
        if ($null -ne $Journal) {Write-GICoordJournal $Journal $Context $Next}
        $Context.State=$Next
        if ($Next -eq 'FALHA_BLOQUEADA') {$Context.Blocked=$true}
    } catch {$Context.Blocked=$true;throw}
}

function Get-GICoordTarget {
    return [pscustomobject]@{
        RunId='a63388b04844'; Cluster='7714408141576184216'; Versao='17.6'
        Root='C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844'
        Data='C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data'
        Executavel='C:\Program Files\PostgreSQL\17\bin\postgres.exe'
        Host='127.0.0.1'; Porta=55439; Banco='p313_a63388b04844_test'; Role='p313_test'
    }
}

function Assert-GICoordIdentity {
    param($Value)
    if ($null -eq $Value -or $Value -is [string]) { throw 'identidade_ausente' }
    $expected = Get-GICoordTarget
    foreach ($field in $expected.PSObject.Properties) {
        if ($Value.($field.Name) -cne $field.Value) { throw 'identidade_divergente' }
    }
}

function Assert-GICoordOffline {
    param($Value)
    Assert-GICoordIdentity $Value
    if ($Value.Estado -cne 'shut down') { throw 'cluster_nao_encerrado' }
    foreach ($field in @('DiretorioCanonico','SemReparse','SemPID','SemProcesso','BackupIntegro','SemLibpq','Scram')) {
        if ($Value.$field -isnot [bool] -or $Value.$field -ne $true) { throw 'preflight_incompleto' }
    }
}

function Assert-GICoordProcess {
    param($Value)
    Assert-GICoordIdentity $Value
    if ($Value.PID -isnot [int] -or $Value.PID -le 0 -or $Value.Geracao -isnot [string] -or [string]::IsNullOrWhiteSpace($Value.Geracao)) {
        throw 'processo_nao_atestado'
    }
}

function New-GICoordContext {
    return [pscustomobject]@{
        RunId='a63388b04844'; Nonce=[guid]::NewGuid(); ProcessId=$PID
        Runspace=[runspace]::DefaultRunspace.InstanceId; Receipt=$null; Consumed=$false
        State='NAO_INICIADO';StartClaimed=$false;Blocked=$false
        PostmasterPid=$null;PostmasterGeneration=$null
        StartExit=$null;StopExit=$null
    }
}

function Get-GICoordReceipt {
    param($Context)
    if ($Context.ProcessId -ne $PID -or $Context.Runspace -ne [runspace]::DefaultRunspace.InstanceId -or $null -ne $Context.Receipt -or $Context.Consumed) {
        throw 'contexto_ja_usado_ou_divergente'
    }
    # Chamada direta no mesmo processo/runspace; nao recebe arquivo ou JSON.
    # Em teste, apenas esta funcao de consulta e substituida por respostas sinteticas.
    $value = Invoke-GIPortCheck
    $receipt = [pscustomobject]@{
        Context=$Context; Nonce=$Context.Nonce; ProcessId=$PID
        Runspace=[runspace]::DefaultRunspace.InstanceId; Value=$value
    }
    $Context.Receipt = $receipt
    return $receipt
}

function Assert-GICoordReceipt {
    param($Context,$Receipt)
    if (-not [object]::ReferenceEquals($Context.Receipt,$Receipt) -or
        -not [object]::ReferenceEquals($Receipt.Context,$Context) -or
        $Context.Consumed -or $Context.RunId -cne 'a63388b04844' -or
        $Receipt.Nonce -ne $Context.Nonce -or $Receipt.ProcessId -ne $PID -or
        $Receipt.Runspace -ne [runspace]::DefaultRunspace.InstanceId) { throw 'recibo_externo_antigo_ou_consumido' }
    $value = $Receipt.Value
    if ($null -eq $value -or $value -is [string] -or $value -is [array]) { throw 'resposta_malformada' }
    if ($value.RUN_ID -cne 'a63388b04844' -or $value.Porta -isnot [int] -or $value.Porta -ne 55439 -or
        $value.Estado -cne 'LIVRE' -or $value.CodigoSaida -isnot [int] -or $value.CodigoSaida -ne 0 -or
        $value.Contexto.Windows -isnot [bool] -or -not $value.Contexto.Windows -or
        $value.Amostras -isnot [array] -or $value.Amostras.Count -ne 2) { throw 'porta_nao_livre_ou_contrato_invalido' }
    foreach ($sample in $value.Amostras) {
        if ($sample.Ok -isnot [bool] -or -not $sample.Ok -or $sample.Listeners -isnot [array] -or
            $sample.Listeners.Count -ne 0 -or $sample.Familias -isnot [array] -or
            $sample.Familias.Count -ne 2 -or (($sample.Familias | Sort-Object) -join ',') -cne '2,23') {
            throw 'amostra_incompleta_ou_listener'
        }
        foreach ($family in $sample.Familias) { if ($family -isnot [int]) { throw 'familia_invalida' } }
    }
    $Context.Consumed = $true
}

function Invoke-GICoordSimulation {
    param($Adapters,$Journal=$null)
    # Nao ha adaptadores reais neste arquivo. Esta maquina de estados permite
    # testar o contrato antes de ligar qualquer processo, banco ou operacao 8T.
    $context = New-GICoordContext
    $phase = 'offline'; $failure = $null; $shutdown = $false
    $owned = $null; $starts = 0; $stops = 0; $operation = $false
    try {
        $offline = & ($Adapters.Offline)
        Assert-GICoordOffline $offline
        Move-GICoordState $context 'PREFLIGHT_APROVADO' $Journal
        $phase = 'intencao_duravel'
        $intent = & ($Adapters.Intent) $context
        if ($intent.Duravel -isnot [bool] -or -not $intent.Duravel -or $intent.Nonce -ne $context.Nonce -or $intent.RunId -cne $context.RunId) { throw 'intencao_nao_comprovada' }
        $phase = 'porta_imediatamente_antes_start'
        $receipt = Get-GICoordReceipt $context
        Assert-GICoordReceipt $context $receipt
        Move-GICoordState $context 'PORTA_ATESTADA' $Journal
        # Somente as escritas duraveis necessarias; sem input ou consulta extra.
        Move-GICoordState $context 'START_INTENCIONADO' $Journal
        $phase = 'start'; $starts++
        $started = & ($Adapters.Start)
        if ($started.Codigo -is [int]) {$context.StartExit=$started.Codigo}
        if ($started.Proprio -isnot [bool] -or -not $started.Proprio) { throw 'origem_do_processo_indeterminada' }
        Assert-GICoordProcess $started.Processo
        # Congelar os valores, nao manter alias mutavel fornecido pelo adaptador.
        $owned = Get-GICoordTarget
        $owned | Add-Member PID $started.Processo.PID
        $owned | Add-Member Geracao $started.Processo.Geracao
        $context.PostmasterPid=$owned.PID;$context.PostmasterGeneration=$owned.Geracao
        if ($started.Codigo -isnot [int] -or $started.Codigo -ne 0) { throw 'start_recusado' }
        Move-GICoordState $context 'START_EXECUTADO' $Journal
        $identified = & ($Adapters.Identify)
        Assert-GICoordProcess $identified
        if ($identified.PID -ne $owned.PID -or $identified.Geracao -cne $owned.Geracao) { throw 'processo_pos_start_divergente' }
        $phase = 'online'
        $online = & ($Adapters.Online)
        Assert-GICoordIdentity $online
        Move-GICoordState $context 'IDENTIDADE_CONFIRMADA' $Journal
        $phase = 'operacao_futuramente_autorizada'
        Move-GICoordState $context 'OPERACAO_AUTORIZADA' $Journal
        & ($Adapters.Operation)
        $operation = $true
    } catch {
        $failure = $phase
        try {Move-GICoordState $context 'FALHA_BLOQUEADA' $Journal}
        catch {$context.State='FALHA_BLOQUEADA';$context.Blocked=$true}
    } finally {
        if ($null -ne $owned) {
            try {
                $current = & ($Adapters.Identify)
                Assert-GICoordProcess $current
                if ($current.PID -ne $owned.PID -or $current.Geracao -cne $owned.Geracao) { throw 'instancia_divergente_nao_sinalizar' }
                Move-GICoordState $context 'STOP_INTENCIONADO' $Journal
                $stops++
                $code = & ($Adapters.Stop) $owned 'fast'
                if ($code -is [int]) {$context.StopExit=$code}
                if ($code -isnot [int] -or $code -ne 0) { throw 'stop_nao_confirmado' }
                Move-GICoordState $context 'STOP_EXECUTADO' $Journal
                $final = & ($Adapters.Final)
                Assert-GICoordOffline $final
                $finalContext = New-GICoordContext
                $finalReceipt = Get-GICoordReceipt $finalContext
                Assert-GICoordReceipt $finalContext $finalReceipt
                Move-GICoordState $context 'ENCERRADO' $Journal
                $shutdown = $true
            } catch {
                if ($null -eq $failure) { $failure = 'encerramento_indeterminado' }
                try {Move-GICoordState $context 'FALHA_BLOQUEADA' $Journal}
                catch {$context.State='FALHA_BLOQUEADA';$context.Blocked=$true}
            }
        }
    }
    return [pscustomobject]@{
        Aprovado=($null -eq $failure -and $operation -and $shutdown)
        FalhaEtapa=$failure; TentativasStart=$starts; TentativasStop=$stops
        EncerramentoConfirmado=$shutdown; Simulacao=$true
        EstadoFinal=$context.State;JournalDeTeste=($null -ne $Journal)
    }
}

function Get-GIC4Target {
    param([string]$RunId='781c38dbf7c8')
    if($RunId -cnotin @('781c38dbf7c8','2b6ec7637706')){throw 'alvo_c4_nao_autorizado'}
    $root='C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-'+$RunId
    $modo='TESTE';$teste='tests.test_postgresql_comercial.ComercialPostgreSQLTests.test_duas_resolucoes_reconciliam_renovacao_paga_uma_vez'
    if($RunId -ceq '2b6ec7637706'){$modo='FIXTURE';$teste=$null}
    return [pscustomobject]@{
        RunId=$RunId;Root=$root;Data=($root+'\data');Modo=$modo
        Bin='C:\Program Files\PostgreSQL\17\bin';Python='C:\Gereigreja\.venv\Scripts\python.exe'
        Repo='C:\Gereigreja';Host='127.0.0.1';Porta=55439;Role='p313_test'
        Admin=('p313_'+$RunId+'_admin');Banco=('p313_'+$RunId+'_test');Teste=$teste
    }
}

function New-GIC4Environment {
    param($ParentEnvironment)
    $e=@{}
    foreach($key in $ParentEnvironment.Keys){
        $name=([string]$key).ToUpperInvariant()
        if($name -match '^(PG|GEREIGREJA_)' -or $name -in @('DATABASE_URL','HTTP_PROXY','HTTPS_PROXY',
            'ALL_PROXY','NO_PROXY','PYTHONPATH','PYTHONHOME','REQUESTS_CA_BUNDLE','CURL_CA_BUNDLE',
            'SSL_CERT_FILE','SSL_CERT_DIR')){throw 'ambiente_herdado_c4_recusado'}
        # Omissao deliberada de settings no filho, sem alterar o ambiente pai.
        if($name -in @('SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','USERPROFILE','LOCALAPPDATA',
            'APPDATA','PROGRAMDATA','PROGRAMFILES','PROGRAMFILES(X86)','COMMONPROGRAMFILES','OS')){
            $e[$name]=[string]$ParentEnvironment[$key]
        }
    }
    $e.TEMP='C:\Users\ju_ju\AppData\Local\Temp';$e.TMP=$e.TEMP;$e.LC_ALL='C'
    return $e
}

function Write-GIC4Evidence {
    param($c,$Value)
    if(-not $c.RootOwned){return}
    $c.Ordinal++
    $path=Join-Path $c.Target.Root ('{0:D4}-evidencia.json' -f $c.Ordinal)
    $stream=[IO.FileStream]::new($path,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::Read)
    try{
        $bytes=[Text.UTF8Encoding]::new($false).GetBytes(($Value|ConvertTo-Json -Compress -Depth 8))
        $stream.Write($bytes,0,$bytes.Length);$stream.Flush($true)
    }finally{$stream.Dispose()}
}

function Get-GIC4PythonCode {
    param([string]$RunId='781c38dbf7c8')
    $target=Get-GIC4Target $RunId
    # Codigo efemero do bootstrap no processo filho; nao cria outro auxiliar.
    $worker=@'
        from django.core.management import call_command
        call_command('test','tests.test_postgresql_comercial.ComercialPostgreSQLTests.test_duas_resolucoes_reconciliam_renovacao_paga_uma_vez',parallel=1,interactive=False,verbosity=2)
'@
    $actions="('PREFLIGHT_PY','ONLINE','ADMIN','TEST')"
    if($target.Modo -ceq 'FIXTURE'){
        $actions="('PREFLIGHT_PY','ONLINE','ADMIN','SCHEMA_FIXTURE','PROVISION_FIXTURE')"
        $worker=@'
        TEST_DB='p313_2b6ec7637706_test'
        assert RUN=='2b6ec7637706'
        if action=='SCHEMA_FIXTURE':
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1 FROM pg_database WHERE datname = %s',[TEST_DB])
                assert cursor.fetchone() is None, 'Banco da fixture ja existe'
                cursor.execute('CREATE DATABASE "p313_2b6ec7637706_test"')
        connection.close()
        connection.settings_dict['NAME']=TEST_DB
        with connection.cursor() as cursor:
            cursor.execute('SELECT current_database()')
            assert cursor.fetchone()[0]==TEST_DB
        if action=='SCHEMA_FIXTURE':
            from django.core.management import call_command
            assert settings.MIGRATION_MODULES=={}
            call_command('migrate',database='default',interactive=False,verbosity=1)
        elif action=='PROVISION_FIXTURE':
            import secrets, hashlib
            from django.db import transaction
            from django.contrib.auth.models import User, Group
            from django.contrib.auth.password_validation import validate_password
            from contas.constants import ADMIN_MINISTERIO
            from contas.contexto_atuacao import resolver_contextos_atuacao
            from configuracao.models import Ministerio, PerfilUsuario, Plano, AlteracaoAssinaturaPaga, AssinaturaMinisterio, HistoricoAssinatura
            from configuracao.services_assinatura import contar_pessoas_ativas, usuario_pode_usar_modulo
            from core.stripe_ensaio import catalogo_sintetico, EscopoEnsaio
            from secretaria.models import Pessoa, StatusPessoa, TipoPessoa
            def snapshot_catalogo(ids):
                valores=list(Plano.objects.filter(pk__in=ids).order_by('pk').values())
                return hashlib.sha256(json.dumps(valores,sort_keys=True,default=str).encode()).hexdigest()
            username='c4_renovacao_2b6ec7637706'
            price='price_1UhxGQAnZfni1bcXJM9d92jm'
            with transaction.atomic():
                assert not Ministerio.objects.exists(), 'Banco nao esta vazio de Ministerios'
                assert not User.objects.filter(username=username).exists()
                assert not Plano.objects.filter(codigo_plano='p315d_'+RUN).exists()
                anteriores=list(Plano.objects.values_list('pk',flat=True))
                catalogo_antes=snapshot_catalogo(anteriores)
                password=secrets.token_urlsafe(32)
                validate_password(password,User(username=username))
                usuario=User.objects.create_user(username=username,password=password)
                usuario.groups.add(Group.objects.get_or_create(name=ADMIN_MINISTERIO)[0])
                ministerio=Ministerio.objects.create(nome_fantasia='P315D '+RUN+' \u2014 Renova\u00e7\u00e3o C4',
                    administrador_principal=usuario,ativo=True)
                perfil,_=PerfilUsuario.objects.get_or_create(user=usuario,defaults={'ministerio':ministerio})
                assert perfil.ministerio_id==ministerio.pk
                igreja=ministerio.igrejas.get()  # Signal canonico; nao criar segunda Igreja.
                plano=Plano.objects.create(**catalogo_sintetico(RUN,price),stripe_product_id='prod_VjQ6sokKU5OCkR')
                pessoa=Pessoa.objects.create(nome='Pessoa sintetica C4',igreja=igreja,
                    status_pessoa=StatusPessoa.objects.get_or_create(nome='Ativo')[0],
                    tipo_pessoa=TipoPessoa.objects.get_or_create(nome='Congregado')[0])
                intent=AlteracaoAssinaturaPaga.objects.create(ministerio=ministerio,plano_solicitado=plano,
                    ciclo_pagamento='mensal',estado_pagamento='aguardando',estado_ativacao='pendente',
                    estado_sincronizacao='pendente',requisicao_checkout={'price':price,'session_params':{}})
                escopo=EscopoEnsaio(RUN,'acct_1RgbCBAnZfni1bcX',ministerio.pk,plano.pk,price,recorrente=True)
                intent.requisicao_checkout['ensaio']=escopo._marca(intent.pk)
                intent.save(update_fields=['requisicao_checkout'])
                assert not usuario.is_superuser and not usuario.is_staff
                assert usuario.groups.filter(name=ADMIN_MINISTERIO).exists()
                assert resolver_contextos_atuacao(usuario)==()
                assert not usuario_pode_usar_modulo(usuario,'secretaria')
                assert ministerio.igrejas.count()==1 and contar_pessoas_ativas(ministerio)==1
                assert not ministerio.stripe_customer_id
                assert not AssinaturaMinisterio.objects.filter(ministerio=ministerio).exists()
                assert not HistoricoAssinatura.objects.filter(ministerio=ministerio).exists()
                assert not intent.stripe_customer_id and not intent.stripe_subscription_id
                assert not intent.stripe_invoice_id and not intent.stripe_checkout_id
                assert intent.valor_minor is None and intent.periodo_inicio is None and intent.periodo_fim is None
                assert snapshot_catalogo(anteriores)==catalogo_antes
                # Pasta privada herdada do coordenador. Nunca imprimir senha/hash.
                with (ROOT/'senha-usuario-sintetico.txt').open('x',encoding='ascii') as f:
                    f.write(password+'\n');f.flush();os.fsync(f.fileno())
                password=None
                evidencia={'run_id':RUN,'banco':TEST_DB,'ministerio_id':ministerio.pk,
                    'usuario_id':usuario.pk,'username':username,'igreja_id':igreja.pk,
                    'pessoa_pk':pessoa.pk,'plano_id':plano.pk,'intencao_id':intent.pk,
                    'pessoas_ativas':1,'igrejas':1,'estado_pagamento':'aguardando',
                    'sem_assinatura':True,'sem_historico_pago':True,'sem_objetos_stripe':True,
                    'catalogo_anterior_sha256':catalogo_antes,'price_id_planejado':price,
                    'price_confirmado_remotamente':False,'credencial_em_arquivo_privado':True}
            print('C4_FIXTURE_JSON='+json.dumps(evidencia))
        else:
            raise RuntimeError('Operacao de fixture nao autorizada')
'@
    }
    $template=@'
import os, sys
from core.postgresql_homologacao import impedir_arquivo_env, impedir_dotenv
impedir_arquivo_env(); impedir_dotenv()
import json, tempfile
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
RUN='__RUN__'
ROOT=Path(r'C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-__RUN__')
assert Path.cwd().resolve()==Path(r'C:\Gereigreja').resolve()
assert Path(tempfile.gettempdir()).resolve()==ROOT.parent.resolve()
assert not any(k.upper().startswith('PG') or k.upper() in ('DATABASE_URL','DJANGO_SETTINGS_MODULE') for k in os.environ)
action=sys.argv[1]
assert action in __ACTIONS__
if action=='PREFLIGHT_PY':
    assert not ROOT.exists()
    print(json.dumps({'temp':str(ROOT.parent),'django':False,'banco':False}))
    sys.exit(0)
def negar(*a,**k): raise RuntimeError('HTTP externo proibido no teste C4')
with ExitStack() as stack:
    for item in ('socket.socket.connect','socket.create_connection','requests.sessions.Session.request'):
        stack.enter_context(patch(item,side_effect=negar))
    os.environ['DJANGO_SETTINGS_MODULE']='core.settings_test_postgresql'
    import django
    from django.db.backends.base.base import BaseDatabaseWrapper
    with patch.object(BaseDatabaseWrapper,'ensure_connection',side_effect=RuntimeError('SQL durante setup proibido')):
        django.setup()
    from django.conf import settings
    from django.db import connections
    connection=connections['default']
    # Evita o fallback PostgreSQL padrao de _nodb_cursor. A conexao continua
    # usando a subclasse protegida, com atestacao obrigatoria em get_new_connection.
    stack.enter_context(patch.object(type(connection),'_nodb_cursor',BaseDatabaseWrapper._nodb_cursor))
    assert settings.P313_ALVO['run']==RUN
    assert settings.P313_ALVO['root'].resolve()==ROOT.resolve()
    assert settings.P313_ALVO['cluster']!='7714408141576184216'
    if RUN=='2b6ec7637706':
        assert settings.P313_ALVO['cluster']!='7715176205836245560'
    assert settings.DATABASES['default']['ENGINE']=='core.postgresql_homologacao_backend'
    assert settings.DATABASES['default']['NAME']=='p313_'+RUN+'_admin'
    if action in ('ONLINE','ADMIN'):
        with connection._nodb_cursor() as cursor:
            cursor.execute("SELECT current_database(),current_user,host(inet_server_addr()),inet_server_port(),current_setting('data_directory'),system_identifier::text FROM pg_control_system()")
            row=cursor.fetchone()
            assert row[0]=='postgres' and row[1]=='p313_test' and row[2]=='127.0.0.1' and row[3]==55439
            assert Path(row[4]).resolve()==(ROOT/'data').resolve() and row[5]==settings.P313_ALVO['cluster']
            print(json.dumps({'fase':action,'banco':row[0],'role':row[1],'host':row[2],'porta':row[3],'data':row[4],'system_identifier':row[5]}))
            if action=='ADMIN':
                admin='p313_'+RUN+'_admin'
                cursor.execute('SELECT 1 FROM pg_database WHERE datname = %s',[admin])
                assert cursor.fetchone() is None
                cursor.execute('CREATE DATABASE '+connection.ops.quote_name(admin))
    else:
__WORKER__
'@
    return $template.Replace('__RUN__',$target.RunId).Replace('__ACTIONS__',$actions).Replace('__WORKER__',$worker)
}

function ConvertTo-GIC4Argument {
    param([string]$Value)
    # Quoting Windows argv, sem shell e sem concatenar comandos executaveis.
    $s=[Text.StringBuilder]::new();[void]$s.Append('"');$slashes=0
    foreach($ch in $Value.ToCharArray()){
        if($ch -eq '\'){$slashes++;continue}
        if($ch -eq '"'){[void]$s.Append(('\' * (2*$slashes+1)));[void]$s.Append('"')}
        else{[void]$s.Append(('\' * $slashes));[void]$s.Append($ch)}
        $slashes=0
    }
    [void]$s.Append(('\' * (2*$slashes)));[void]$s.Append('"');return $s.ToString()
}

function Assert-GIC4B2Antecedents {
    param($c)
    $t=Get-GIC4Target '2b6ec7637706'
    if($c.Target.Root -cne $t.Root -or $c.Cluster -cne '7715242240236219104'){
        throw 'antecedente_b2_alvo_divergente'
    }
    $expected=@{
        '0047-evidencia.json'='FB1E1E61211DAF44DE426630174B023A6A6A2340B98823A17FFBABA982DBE4EA'
        'retomada-BIND.claim'='E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855'
        'stripe-recorrente-b1d2ec763706.claim'='9438CBCABD3ED6A324CAC2F5C71F40E7BA0BE1CC464C7676CDB1030D0C76DA37'
    }
    foreach($name in $expected.Keys){
        $path=Join-Path $t.Root $name
        if(-not (Test-Path -LiteralPath $path -PathType Leaf) -or
            (((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) -or
            (Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction Stop).Hash -cne $expected[$name]){
            throw 'antecedente_b2_digest_divergente'
        }
    }
    $prior=Get-Content -LiteralPath (Join-Path $t.Root '0047-evidencia.json') -Raw -ErrorAction Stop|ConvertFrom-Json
    if($prior.RUN_ID -cne $t.RunId -or $prior.SystemIdentifier -cne $c.Cluster -or
        $prior.Aprovado -ne $false -or $prior.VinculacaoConcluida -ne $false -or
        $prior.FalhaEtapa -cne 'BIND' -or $prior.Motivo -cne 'processo_c4_timeout_nao_repetir' -or
        $prior.EncerramentoConfirmado -ne $true -or $prior.Processo.PID -ne 3288 -or
        @($prior.ProcessosFilhosPendentes).Count -ne 1 -or $prior.ProcessosFilhosPendentes[0].PID -ne 30244){
        throw 'antecedente_b2_terminal_incompativel'
    }
    foreach($previousPid in @(3288,30244)){
        try{$null=Get-Process -Id $previousPid -ErrorAction Stop;throw 'processo_anterior_b2_presente'}
        catch{
            if($_.FullyQualifiedErrorId -notlike 'NoProcessFoundForGivenId*'){throw 'processo_anterior_b2_indeterminado_ou_presente'}
        }
    }
    $c.Antecedente=@{Tentativa='b1d2ec763706';CodigoTerminal=20;Evidencia='0047-evidencia.json';SHA256=$expected['0047-evidencia.json']}
}

function New-GIC4B2ChildInfo {
    param($c)
    $t=Get-GIC4Target '2b6ec7637706'
    if(-not $c.B2 -or $c.Target.Root -cne $t.Root -or $c.Cluster -cne '7715242240236219104'){
        throw 'filho_b2_fora_do_alvo'
    }
    $info=[Diagnostics.ProcessStartInfo]::new();$info.FileName=$t.Python
    $argv=@('-B',(Join-Path $t.Repo 'homologar_stripe.py'),'--modo','recorrente',
        '--conta','acct_1RgbCBAnZfni1bcX','--ministerio-id','1','--plano-id','2',
        '--price-id','price_1UhxGQAnZfni1bcXJM9d92jm','--autorizar-rede','CONECTAR_SOMENTE_STRIPE_TEST_MODE',
        '--execucao','b2d2ec763706','--autorizar-recorrencia','EXECUTAR_RECORRENCIA_2b6ec7637706_b2d2ec763706',
        '--vincular-inicial','--chave-pipe-b2')
    $info.Arguments=($argv|ForEach-Object{ConvertTo-GIC4Argument ([string]$_)}) -join ' '
    $info.WorkingDirectory=$t.Repo;$info.UseShellExecute=$false;$info.CreateNoWindow=$true
    $info.RedirectStandardInput=$true;$info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
    $info.EnvironmentVariables.Clear()
    foreach($key in $c.Environment.Keys){$info.EnvironmentVariables[$key]=$c.Environment[$key]}
    $info.EnvironmentVariables['GEREIGREJA_P313_CONFIRMAR']='AUTORIZO_CLUSTER_DESCARTAVEL_P313'
    $info.EnvironmentVariables['GEREIGREJA_P313_RUN_ID']=$t.RunId
    $info.EnvironmentVariables['GEREIGREJA_P313_CLUSTER_ID']=$c.Cluster
    $info.EnvironmentVariables['GEREIGREJA_STRIPE_HOMOLOGACAO']='SOMENTE_TEST_MODE'
    return $info
}

function Start-GIC4B2Child {
    param($c)
    # Nenhuma credencial em argumentos/ambiente/arquivo. O filho confirma a chave
    # e espera liberação; ainda não inicializou Django nem acessou rede ou banco.
    $secure=$null;$plain=$null;$stage='LEITURA_ENTRADA'
    $diagnostics=@{
        LEITURA_ENTRADA='b2_preparacao_leitura_entrada'
        ENTRADA_AUSENTE='b2_preparacao_entrada_ausente'
        CONVERSAO_SECURESTRING='b2_preparacao_conversao_securestring'
        FORMATO_ENTRADA='b2_preparacao_formato_entrada'
        CRIACAO_FILHO='b2_preparacao_criacao_filho'
        PARAMETROS_PROCESSO='b2_preparacao_parametros_processo'
        INICIALIZACAO_FILHO='b2_preparacao_inicializacao_filho'
        METADADOS_FILHO='b2_preparacao_metadados_filho'
        PREPARACAO_PIPE='b2_preparacao_preparacao_pipe'
        ESCRITA_PIPE='b2_preparacao_escrita_pipe'
        CONFIRMACAO_RECEBIMENTO='b2_preparacao_confirmacao_recebimento'
        REGISTRO_EVIDENCIA='b2_preparacao_registro_evidencia'
        OUTRA_FALHA='b2_preparacao_outra_falha'
    }
    try{
        $secure=Read-Host 'Chave secreta exclusiva de teste (B2)' -AsSecureString
        if($null -eq $secure -or $secure.Length -eq 0){$stage='ENTRADA_AUSENTE';throw 'chave_b2_ausente'}
        $stage='CONVERSAO_SECURESTRING'
        $plain=[Net.NetworkCredential]::new('',$secure).Password
        $stage='FORMATO_ENTRADA'
        if($plain -cnotmatch '^sk_test_[A-Za-z0-9]+$' -or $plain.Length -gt 4094){throw 'chave_b2_invalida'}
        $stage='CRIACAO_FILHO';$p=New-Object Diagnostics.Process
        $stage='PARAMETROS_PROCESSO';$p.StartInfo=New-GIC4B2ChildInfo $c
        $c.PreparedChild=$p;$c.BindWatch=[Diagnostics.Stopwatch]::StartNew()
        $stage='INICIALIZACAO_FILHO'
        [void]$p.Start()
        $stage='METADADOS_FILHO'
        $child=@{PID=$p.Id;Geracao=$p.StartTime.ToUniversalTime().ToString('o');Acao='BIND_B2';Executavel=$p.StartInfo.FileName}
        $c.Children+=@($child)
        $stage='REGISTRO_EVIDENCIA'
        Write-GIC4Evidence $c @{fase='PROCESSO_FILHO_IDENTIFICADO';processo=$child;tentativa='b2d2ec763706'}
        $stage='PREPARACAO_PIPE'
        $c.BindError=$p.StandardError.ReadToEndAsync()
        $ready=$p.StandardOutput.ReadLineAsync()
        $stage='ESCRITA_PIPE'
        $p.StandardInput.WriteLine($plain);$p.StandardInput.Flush()
        $plain=$null
        $stage='CONFIRMACAO_RECEBIMENTO'
        if(-not $ready.Wait(30000) -or $ready.Result -cne 'C4_B2_CHAVE_RECEBIDA' -or $p.HasExited){
            throw 'pipe_b2_sem_confirmacao'
        }
        $stage='REGISTRO_EVIDENCIA'
        Write-GIC4Evidence $c @{fase='CHAVE_B2_RECEBIDA_SEM_START';tentativa='b2d2ec763706'}
    }catch{
        # Somente códigos fechados: nunca serializar $_, mensagens, contexto,
        # argumentos, entrada, ambiente ou traceback. Falha do diagnóstico não
        # substitui o código da falha primária nem libera o fluxo operacional.
        if(-not $diagnostics.ContainsKey($stage)){$stage='OUTRA_FALHA'}
        $safeCode=$diagnostics[$stage]
        try{Write-GIC4Evidence $c @{fase='FALHA_PREPARACAO_B2';etapa=$stage;codigo=$safeCode;tentativa='b2d2ec763706'}}catch{}
        throw $safeCode
    }
    finally{$plain=$null;if($null -ne $secure){$secure.Dispose()}}
}

function Complete-GIC4B2Child {
    param($c)
    $p=$c.PreparedChild
    if($null -eq $p -or $null -eq $c.Owned -or $p.HasExited){throw 'filho_b2_indisponivel'}
    $remaining=180000-[int]$c.BindWatch.ElapsedMilliseconds
    if($remaining -le 0){throw 'processo_c4_timeout_nao_repetir'}
    $out=$p.StandardOutput.ReadToEndAsync()
    try{$p.StandardInput.WriteLine('C4_B2_CONTINUAR');$p.StandardInput.Close()}
    catch{throw 'liberacao_pipe_b2_falhou'}
    if(-not $p.WaitForExit($remaining)){throw 'processo_c4_timeout_nao_repetir'}
    if(-not $out.Wait(5000) -or -not $c.BindError.Wait(5000)){throw 'saida_b2_indeterminada'}
    # Nunca registrar stdout/stderr brutos do filho que recebeu uma chave.
    if($p.ExitCode -ne 0){throw 'vinculacao_b2_recusada'}
    $frames=@($out.Result -split "`r?`n"|Where-Object{$_ -clike 'C4_VINCULACAO_JSON=*'})
    if($frames.Count -ne 1){throw 'vinculacao_b2_sem_evidencia'}
    try{$frame=$frames[0].Substring('C4_VINCULACAO_JSON='.Length)|ConvertFrom-Json -ErrorAction Stop}
    catch{throw 'vinculacao_b2_evidencia_invalida'}
    if($frame.run_id -cne '2b6ec7637706' -or $frame.intencao_id -ne 1 -or
        $frame.estado_pagamento -cne 'aguardando' -or $frame.customer -cne 'cus_VkGyNAXZ9fw4pK' -or
        $frame.subscription -cne 'sub_1UimuRAnZfni1bcXifrLMMOV' -or $frame.invoice -cne 'in_1UimuRAnZfni1bcX1T3CJmuv'){
        throw 'vinculacao_b2_evidencia_divergente'
    }
    Write-GIC4Evidence $c @{fase='BIND_B2';codigo=0;tentativa='b2d2ec763706';intencao=1;estado_pagamento='aguardando'}
}

function Close-GIC4B2Child {
    param($c)
    if($null -eq $c.PreparedChild){return}
    try{
        # EOF recusa a liberação se houve falha anterior ao START. Não sinaliza
        # PID arbitrário; processo ainda vivo será reportado como pendente.
        if(-not $c.PreparedChild.HasExited){$c.PreparedChild.StandardInput.Close();[void]$c.PreparedChild.WaitForExit(2000)}
    }catch{}
    finally{$c.PreparedChild.Dispose()}
}

function Invoke-GIC4Native {
    param($c,[string]$Action)
    $t=Get-GIC4Target $c.Target.RunId
    if($c.Target.Root -cne $t.Root -or $c.Target.Data -cne $t.Data){throw 'alvo_nativo_divergente'}
    $capture=$true;$timeout=30000
    switch($Action){
        {$_ -in @('BIND','RECEIVE')} {
            if($t.RunId -cne '2b6ec7637706' -or $c.Cluster -cne '7715242240236219104' -or
                -not $c.Resume -or $null -eq $c.Owned){throw 'integracao_sem_identidade'}
            $exe=$t.Python;$capture=$false;$timeout=600000
            $execution='e1d2ec763706';if($Action -ceq 'BIND'){$execution='b1d2ec763706';$timeout=180000}
            $argv=@('-B',(Join-Path $t.Repo 'homologar_stripe.py'),'--modo','recorrente',
                '--conta','acct_1RgbCBAnZfni1bcX','--ministerio-id','1','--plano-id','2',
                '--price-id','price_1UhxGQAnZfni1bcXJM9d92jm','--autorizar-rede','CONECTAR_SOMENTE_STRIPE_TEST_MODE',
                '--execucao',$execution,'--autorizar-recorrencia',('EXECUTAR_RECORRENCIA_2b6ec7637706_'+$execution))
            if($Action -ceq 'BIND'){$argv+=@('--vincular-inicial')}
            else{$argv+=@('--receber-inicial')}
        }
        'VERSION_PG' {$exe=Join-Path $t.Bin 'postgres.exe';$argv=@('--version')}
        'VERSION_CTL' {$exe=Join-Path $t.Bin 'pg_ctl.exe';$argv=@('--version')}
        'CONTROL' {$exe=Join-Path $t.Bin 'pg_controldata.exe';$argv=@($t.Data)}
        'INITDB' {
            if(-not $c.RootOwned -or -not $c.Credentials){throw 'initdb_sem_precondicoes'}
            $exe=Join-Path $t.Bin 'initdb.exe';$timeout=120000
            $argv=@('-D',$t.Data,'-U',$t.Role,'--encoding=UTF8','--auth=scram-sha-256','--pwfile',(Join-Path $t.Root 'bootstrap-password.txt'))
        }
        'START' {
            if(-not $c.StartRequested -or -not $c.Cluster){throw 'start_sem_identidade'}
            $exe=Join-Path $t.Bin 'pg_ctl.exe';$capture=$false;$timeout=45000
            $argv=@('start','-D',$t.Data,'-l',(Join-Path $t.Root 'postgresql.log'),'-o','-h 127.0.0.1 -p 55439 -c log_lock_waits=on -c deadlock_timeout=100ms','-w','-t','30')
        }
        'STOP' {
            if($null -eq $c.Owned){throw 'stop_sem_instancia_propria'}
            $exe=Join-Path $t.Bin 'pg_ctl.exe';$capture=$false;$timeout=45000
            $argv=@('stop','-D',$t.Data,'-m','fast','-w','-t','30')
        }
        {$_ -in @('PREFLIGHT_PY','ONLINE','ADMIN','TEST','SCHEMA_FIXTURE','PROVISION_FIXTURE')} {
            if(($Action -eq 'TEST' -and $t.Modo -ne 'TESTE') -or
                ($Action -in @('SCHEMA_FIXTURE','PROVISION_FIXTURE') -and $t.Modo -ne 'FIXTURE')){throw 'acao_incompativel_com_modo'}
            if($Action -ne 'PREFLIGHT_PY' -and -not $c.Cluster){throw 'python_sem_identidade'}
            $exe=$t.Python;$argv=@('-B','-c',(Get-GIC4PythonCode $t.RunId),$Action)
            if($Action -in @('TEST','SCHEMA_FIXTURE')){$timeout=300000}
        }
        default {throw 'acao_nativa_nao_autorizada'}
    }
    $info=[Diagnostics.ProcessStartInfo]::new();$info.FileName=$exe
    $info.Arguments=($argv|ForEach-Object{ConvertTo-GIC4Argument ([string]$_)}) -join ' '
    $info.WorkingDirectory=$t.Repo;$info.UseShellExecute=$false;$info.CreateNoWindow=$true
    # getpass/TTY usa o console existente do proprietário; nunca redirecionar segredos.
    if($Action -in @('BIND','RECEIVE')){$info.CreateNoWindow=$false}
    $info.EnvironmentVariables.Clear()
    foreach($key in $c.Environment.Keys){$info.EnvironmentVariables[$key]=$c.Environment[$key]}
    if($exe -ceq $t.Python -and $Action -ne 'PREFLIGHT_PY'){
        $info.EnvironmentVariables['GEREIGREJA_P313_CONFIRMAR']='AUTORIZO_CLUSTER_DESCARTAVEL_P313'
        $info.EnvironmentVariables['GEREIGREJA_P313_RUN_ID']=$t.RunId
        $info.EnvironmentVariables['GEREIGREJA_P313_CLUSTER_ID']=$c.Cluster
        if($Action -in @('BIND','RECEIVE')){$info.EnvironmentVariables['GEREIGREJA_STRIPE_HOMOLOGACAO']='SOMENTE_TEST_MODE'}
    }
    $info.RedirectStandardOutput=$capture;$info.RedirectStandardError=$capture
    $p=[Diagnostics.Process]::new();$p.StartInfo=$info
    try{
        [void]$p.Start()
        $child=@{PID=$p.Id;Geracao=$p.StartTime.ToUniversalTime().ToString('o');Acao=$Action;Executavel=$exe}
        $c.Children+=@($child)
        Write-GIC4Evidence $c @{fase='PROCESSO_FILHO_IDENTIFICADO';processo=$child}
        if($capture){$stdout=$p.StandardOutput.ReadToEndAsync();$stderr=$p.StandardError.ReadToEndAsync()}
        if(-not $p.WaitForExit($timeout)){throw 'processo_c4_timeout_nao_repetir'}
        $out='';$err=''
        if($capture){
            if(-not $stdout.Wait(5000) -or -not $stderr.Wait(5000)){throw 'saida_c4_indeterminada'}
            $out=$stdout.Result;$err=$stderr.Result
        }
        Write-GIC4Evidence $c @{fase=$Action;codigo=$p.ExitCode;stdout=$out;stderr=$err;UTC=[datetime]::UtcNow.ToString('o')}
        if($p.ExitCode -ne 0){throw ('comando_c4_falhou_'+$Action)}
        return $out
    }finally{$p.Dispose()}
}

function Assert-GIC4Port {
    param($Expected=$null)
    # O mesmo processo/runspace que decide o start consulta as duas amostras.
    $a=Get-GIPortSample;Start-Sleep -Milliseconds 200;$b=Get-GIPortSample
    if(-not $a.Ok -or -not $b.Ok){throw 'porta_c4_indeterminada'}
    foreach($s in @($a,$b)){
        if((($s.Familias|Sort-Object) -join ',') -cne '2,23'){throw 'familias_c4_incompletas'}
        if($null -eq $Expected){if(@($s.Listeners).Count -ne 0){throw 'porta_c4_ocupada'}}
        else{
            if(@($s.Listeners).Count -ne 1 -or $s.Listeners[0].Endereco -cne '127.0.0.1' -or
                $s.Listeners[0].PID -ne $Expected){throw 'listener_c4_divergente'}
        }
    }
    return $true
}

function Get-GIC4Control {
    param($c)
    $text=Invoke-GIC4Native $c 'CONTROL'
    if($text -notmatch '(?m)^Database system identifier:\s*(\d{10,30})\s*$'){throw 'system_identifier_ausente'}
    $sid=$Matches[1]
    if($sid -ceq '7714408141576184216' -or
        ($c.Target.RunId -ceq '2b6ec7637706' -and $sid -ceq '7715176205836245560') -or
        ($c.Cluster -and $sid -cne $c.Cluster)){throw 'system_identifier_divergente'}
    if($text -notmatch '(?m)^Database cluster state:\s*([^\r\n]+)'){throw 'estado_control_ausente'}
    return @{Cluster=$sid;Estado=$Matches[1].Trim()}
}

function Get-GIC4Instance {
    param($c)
    $control=Get-GIC4Control $c
    if($control.Estado -cne 'in production'){throw 'cluster_c4_nao_ativo'}
    $lines=[IO.File]::ReadAllLines((Join-Path $c.Target.Data 'postmaster.pid'))
    if($lines.Count -lt 6 -or $lines[0] -notmatch '^\d+$' -or $lines[2] -notmatch '^\d+$' -or
        [IO.Path]::GetFullPath($lines[1]) -ine $c.Target.Data -or $lines[3] -cne '55439' -or $lines[5] -cne '127.0.0.1'){throw 'pidfile_c4_divergente'}
    $ownerPid=[int]$lines[0]
    $rows=@(Get-CimInstance Win32_Process -Filter "ProcessId = $ownerPid" -ErrorAction Stop)
    if($rows.Count -ne 1 -or $rows[0].ProcessId -ne $ownerPid -or $rows[0].CreationDate -isnot [datetime] -or
        $rows[0].ExecutablePath -ine (Join-Path $c.Target.Bin 'postgres.exe')){throw 'processo_c4_divergente'}
    if([string]$rows[0].CommandLine -notmatch '(?:^|\s)-D\s+(?:"([^"]+)"|(\S+))'){throw 'diretorio_do_processo_ausente'}
    $commandData=$Matches[1];if(-not $commandData){$commandData=$Matches[2]}
    if([IO.Path]::GetFullPath($commandData) -ine $c.Target.Data){throw 'diretorio_do_processo_divergente'}
    $created=$rows[0].CreationDate.ToUniversalTime()
    if($created -lt $c.StartUTC.AddSeconds(-2) -or
        [Math]::Abs(([datetimeoffset]$created).ToUnixTimeSeconds()-[long]$lines[2]) -gt 15){throw 'geracao_c4_divergente'}
    [void](Assert-GIC4Port $ownerPid)
    return @{PID=$ownerPid;Geracao=$created.ToString('o')}
}

function Invoke-GIC4Action {
    param($c,[string]$Action)
    $t=$c.Target
    switch($Action){
        'PREFLIGHT_RESUME' {
            if([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
                $t.RunId -cne '2b6ec7637706' -or $c.Cluster -cne '7715242240236219104' -or
                -not (Test-Path -LiteralPath $t.Data -PathType Container) -or
                -not (Test-Path -LiteralPath (Join-Path $t.Root 'c4.claim') -PathType Leaf) -or
                -not (Test-Path -LiteralPath (Join-Path $t.Root 'pgpass.conf') -PathType Leaf) -or
                (Test-Path -LiteralPath (Join-Path $t.Data 'postmaster.pid'))){throw 'fixture_retomada_incompativel'}
            $cursor=[IO.DirectoryInfo]::new($t.Data)
            while($null -ne $cursor){if(($cursor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'reparse_c4_recusado'};$cursor=$cursor.Parent}
            $c.Environment=New-GIC4Environment ([Environment]::GetEnvironmentVariables())
            if((Invoke-GIC4Native $c 'VERSION_PG').Trim() -cne 'postgres (PostgreSQL) 17.6' -or
                (Invoke-GIC4Native $c 'VERSION_CTL').Trim() -cne 'pg_ctl (PostgreSQL) 17.6'){throw 'versao_c4_divergente'}
            if($null -ne $c.ResumeLock){throw 'retomada_ja_reservada'}
            # Um único dono do ciclo, inclusive entre BIND e RECEIVE. O arquivo fica;
            # somente o handle exclusivo é liberado ao terminar, sem apagar claims.
            $c.ResumeLock=[IO.FileStream]::new((Join-Path $t.Root 'retomada.lock'),[IO.FileMode]::OpenOrCreate,
                [IO.FileAccess]::ReadWrite,[IO.FileShare]::None)
            $b2=$c.PSObject.Properties['B2'] -and $c.B2
            if($b2){Assert-GIC4B2Antecedents $c}
            $ctl=Get-GIC4Control $c
            if($ctl.Estado -cne 'shut down'){throw 'fixture_nao_encerrada'}
            [void](Assert-GIC4Port)
            # Não ler credenciais, remover claims ou sobrescrever evidências anteriores.
            $prior=@(Get-ChildItem -LiteralPath $t.Root -Filter '*-evidencia.json' -File -ErrorAction Stop)
            $max=0
            foreach($file in $prior){
                if($file.Name -notmatch '^(\d+)-evidencia\.json$'){throw 'evidencia_anterior_indeterminada'}
                $max=[Math]::Max($max,[int]$Matches[1])
            }
            $claimName='retomada-'+$c.Operation+'.claim'
            if($b2){$claimName='retomada-BIND-b2d2ec763706.claim'}
            $claim=[IO.FileStream]::new((Join-Path $t.Root $claimName),[IO.FileMode]::CreateNew)
            $claim.Flush($true);$claim.Dispose()
            $c.Ordinal=$max;$c.RootOwned=$true
            Write-GIC4Evidence $c @{fase='RETOMADA_OFFLINE';cluster=$c.Cluster;estado=$ctl.Estado;operacao=$c.Operation}
            if($b2){Write-GIC4Evidence $c @{fase='ANTECEDENTE_B2_VALIDADO';tentativa='b2d2ec763706';anterior=$c.Antecedente}}
        }
        'PREFLIGHT' {
            if([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT){throw 'c4_exige_windows'}
            if(Test-Path -LiteralPath $t.Root -ErrorAction Stop){throw 'diretorio_c4_preexistente'}
            $cursor=[IO.DirectoryInfo]::new([IO.Path]::GetDirectoryName($t.Root))
            while($null -ne $cursor){if(($cursor.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'reparse_c4_recusado'};$cursor=$cursor.Parent}
            $c.Environment=New-GIC4Environment ([Environment]::GetEnvironmentVariables())
            if((Invoke-GIC4Native $c 'VERSION_PG').Trim() -cne 'postgres (PostgreSQL) 17.6' -or
                (Invoke-GIC4Native $c 'VERSION_CTL').Trim() -cne 'pg_ctl (PostgreSQL) 17.6'){throw 'versao_c4_divergente'}
            [void](Invoke-GIC4Native $c 'PREFLIGHT_PY');[void](Assert-GIC4Port)
        }
        'RESERVE' {
            if(Test-Path -LiteralPath $t.Root -ErrorAction Stop){throw 'diretorio_c4_preexistente'}
            New-Item -ItemType Directory -Path $t.Root -ErrorAction Stop|Out-Null
            $c.RootOwned=$true
            $acl=[Security.AccessControl.DirectorySecurity]::new();$acl.SetAccessRuleProtection($true,$false)
            $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
            $rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
            $acl.AddAccessRule($rule);[IO.Directory]::SetAccessControl($t.Root,$acl)
            $claim=[IO.FileStream]::new((Join-Path $t.Root 'c4.claim'),[IO.FileMode]::CreateNew)
            $claim.Flush($true);$claim.Dispose()
            $rng=[Security.Cryptography.RandomNumberGenerator]::Create();$bytes=New-Object byte[] 32
            try{
                $rng.GetBytes($bytes);$password=([BitConverter]::ToString($bytes)).Replace('-','')
                $pass=@('postgres',$t.Admin,$t.Banco)|ForEach-Object{'127.0.0.1:55439:'+$_+':p313_test:'+$password}
                foreach($entry in @(@('bootstrap-password.txt',$password),@('pgpass.conf',($pass -join "`n")))){
                    $f=[IO.FileStream]::new((Join-Path $t.Root $entry[0]),[IO.FileMode]::CreateNew)
                    try{$buffer=[Text.Encoding]::ASCII.GetBytes($entry[1]+"`n");$f.Write($buffer,0,$buffer.Length);$f.Flush($true)}finally{$f.Dispose()}
                }
                $c.Credentials=$true
            }finally{[Array]::Clear($bytes,0,$bytes.Length);$password=$null;$pass=$null;$rng.Dispose()}
        }
        'INITDB' {
            [void](Invoke-GIC4Native $c 'INITDB');$ctl=Get-GIC4Control $c
            if($ctl.Estado -cne 'shut down'){throw 'initdb_c4_nao_confirmado'}
            $c.Cluster=$ctl.Cluster
            Write-GIC4Evidence $c @{fase='IDENTIDADE_OFFLINE';cluster=$c.Cluster;data=$t.Data;estado=$ctl.Estado}
            # Unico segredo de bootstrap removido, somente apos initdb confirmado.
            [IO.File]::Delete((Join-Path $t.Root 'bootstrap-password.txt'))
        }
        'PORT' {[void](Assert-GIC4Port)}
        'PREPARE_BIND_B2' {Start-GIC4B2Child $c}
        'CONFIRM_BIND_B2' {
            if($null -eq $c.PreparedChild -or $c.PreparedChild.HasExited -or
                $c.BindWatch.ElapsedMilliseconds -ge 180000){throw 'filho_b2_indisponivel_antes_start'}
        }
        'BIND_B2' {Complete-GIC4B2Child $c}
        'START' {Write-GIC4Evidence $c @{fase='START_INTENCIONADO';UTC=$c.StartUTC.ToString('o')};[void](Invoke-GIC4Native $c 'START')}
        'IDENTIFY' {return Get-GIC4Instance $c}
        {$_ -in @('ONLINE','ADMIN','TEST','SCHEMA_FIXTURE','BIND','RECEIVE')} {[void](Invoke-GIC4Native $c $Action)}
        'PROVISION_FIXTURE' {
            $text=Invoke-GIC4Native $c $Action
            $frames=@($text -split "`r?`n"|Where-Object{$_ -clike 'C4_FIXTURE_JSON=*'})
            if($frames.Count -ne 1){throw 'evidencia_fixture_ausente'}
            $fixture=$frames[0].Substring('C4_FIXTURE_JSON='.Length)|ConvertFrom-Json -ErrorAction Stop
            if($fixture.run_id -cne $t.RunId -or $fixture.banco -cne $t.Banco -or
                $fixture.estado_pagamento -cne 'aguardando' -or $fixture.pessoas_ativas -ne 1 -or
                $fixture.igrejas -ne 1 -or $fixture.sem_assinatura -ne $true -or
                $fixture.sem_historico_pago -ne $true -or $fixture.sem_objetos_stripe -ne $true -or
                $fixture.price_confirmado_remotamente -ne $false){throw 'evidencia_fixture_divergente'}
            foreach($field in @('ministerio_id','usuario_id','igreja_id','pessoa_pk','plano_id','intencao_id')){
                if($fixture.$field -isnot [int] -or $fixture.$field -le 0){throw 'id_fixture_nao_comprovado'}
            }
            $c.Fixture=$fixture
        }
        'STOP' {
            $now=Get-GIC4Instance $c
            if($now.PID -ne $c.Owned.PID -or $now.Geracao -cne $c.Owned.Geracao){throw 'nao_sinalizar_instancia_divergente'}
            Write-GIC4Evidence $c @{fase='STOP_INTENCIONADO';processo=$now}
            [void](Invoke-GIC4Native $c 'STOP')
        }
        'FINAL' {
            $ctl=Get-GIC4Control $c
            if($ctl.Estado -cne 'shut down' -or (Test-Path -LiteralPath (Join-Path $t.Data 'postmaster.pid'))){throw 'encerramento_c4_nao_confirmado'}
            [void](Assert-GIC4Port)
            $process=Get-Process -Id $c.Owned.PID -ErrorAction SilentlyContinue
            if($null -ne $process){throw 'pid_c4_ainda_presente_ou_reutilizado'}
            return $true
        }
        default {throw 'acao_c4_desconhecida'}
    }
}

function Invoke-GIC4Run {
    param([string]$Authorization)
    $ErrorActionPreference='Stop'
    $run='781c38dbf7c8'
    $b2=$Authorization -ceq 'AUTORIZO_VINCULACAO_B2_2b6ec7637706'
    $resume=$b2 -or $Authorization -cin @('AUTORIZO_VINCULACAO_2b6ec7637706','AUTORIZO_RECEPCAO_INICIAL_2b6ec7637706')
    if($Authorization -ceq 'AUTORIZO_FIXTURE_RENOVACAO_2b6ec7637706' -or $resume){$run='2b6ec7637706'}
    $operation='BIND';if($Authorization -ceq 'AUTORIZO_RECEPCAO_INICIAL_2b6ec7637706'){$operation='RECEIVE'}
    $c=[pscustomobject]@{Target=(Get-GIC4Target $run);Environment=@{};Cluster=$null;RootOwned=$false;
        Credentials=$false;Ordinal=0;StartRequested=$false;StartUTC=$null;Owned=$null;Children=@();Fixture=$null;
        Resume=$resume;Operation=$operation;ResumeLock=$null;B2=$b2;Antecedente=$null;
        PreparedChild=$null;BindWatch=$null;BindError=$null}
    if($resume){$c.Cluster='7715242240236219104'}
    $phase='autorizacao';$failure=$null;$reason=$null;$closed=$false;$tested=$false;$provisioned=$false
    try{
        if($Authorization -cnotin @('AUTORIZO_TESTE_CONCORRENTE_781c38dbf7c8',
            'AUTORIZO_FIXTURE_RENOVACAO_2b6ec7637706','AUTORIZO_VINCULACAO_2b6ec7637706',
            'AUTORIZO_RECEPCAO_INICIAL_2b6ec7637706','AUTORIZO_VINCULACAO_B2_2b6ec7637706')){throw 'autorizacao_c4_ausente'}
        $pre=@('PREFLIGHT','RESERVE','INITDB','PORT');if($resume){$pre=@('PREFLIGHT_RESUME','PORT')}
        foreach($phase in $pre){Invoke-GIC4Action $c $phase|Out-Null}
        if($b2){
            $phase='PREPARE_BIND_B2';Invoke-GIC4Action $c $phase|Out-Null
            $phase='PORT';Invoke-GIC4Action $c $phase|Out-Null
            $phase='CONFIRM_BIND_B2';Invoke-GIC4Action $c $phase|Out-Null
        }
        $phase='START';$c.StartUTC=[datetime]::UtcNow;$c.StartRequested=$true
        Invoke-GIC4Action $c 'START'|Out-Null
        $phase='IDENTIFY';$identity=Invoke-GIC4Action $c 'IDENTIFY'
        if($null -eq $identity -or $identity.PID -isnot [int] -or $identity.PID -le 0 -or
            [string]::IsNullOrWhiteSpace($identity.Geracao)){throw 'identidade_c4_incompleta'}
        $c.Owned=@{PID=$identity.PID;Geracao=[string]$identity.Geracao}
        $operations=@('ONLINE','ADMIN','TEST')
        if($c.Target.Modo -ceq 'FIXTURE'){$operations=@('ONLINE','ADMIN','SCHEMA_FIXTURE','PROVISION_FIXTURE')}
        if($resume){$operations=@('ONLINE',$operation)}
        if($b2){$operations=@('ONLINE','BIND_B2')}
        foreach($phase in $operations){Invoke-GIC4Action $c $phase|Out-Null}
        $tested=-not $resume -and $c.Target.Modo -ceq 'TESTE';$provisioned=-not $resume -and $c.Target.Modo -ceq 'FIXTURE'
    }catch{
        $failure=$phase;$reason=$_.Exception.GetType().Name
        if($_.Exception.Message -match '^[a-zA-Z0-9_]+$'){$reason=$_.Exception.Message}
    }
    finally{
        if($b2){Close-GIC4B2Child $c}
        if($c.StartRequested){
            try{
                $current=Invoke-GIC4Action $c 'IDENTIFY'
                if($null -eq $current -or $current.PID -isnot [int] -or $current.PID -le 0 -or
                    [string]::IsNullOrWhiteSpace($current.Geracao)){throw 'instancia_indeterminada'}
                if($null -eq $c.Owned){$c.Owned=@{PID=$current.PID;Geracao=[string]$current.Geracao}}
                if($current.PID -ne $c.Owned.PID -or $current.Geracao -cne $c.Owned.Geracao){throw 'instancia_divergente'}
                Invoke-GIC4Action $c 'STOP'|Out-Null
                $closed=(Invoke-GIC4Action $c 'FINAL') -eq $true
                if(-not $closed){throw 'estado_final_indeterminado'}
            }catch{
                if($null -eq $failure){$failure='encerramento_indeterminado';$reason=$_.Exception.GetType().Name
                    if($_.Exception.Message -match '^[a-zA-Z0-9_]+$'){$reason=$_.Exception.Message}}
            }
        }
    }
    $pending=@()
    foreach($child in $c.Children){
        try{
            $process=Get-Process -Id $child.PID -ErrorAction SilentlyContinue
            if($null -ne $process -and $process.StartTime.ToUniversalTime().ToString('o') -ceq $child.Geracao){$pending+=@($child)}
        }catch{$pending+=@($child)}
    }
    if($pending.Count -gt 0 -and $null -eq $failure){$failure='processo_filho_pendente';$reason='nao_encerrar_processo_arbitrario'}
    $result=[pscustomobject]@{RUN_ID=$c.Target.RunId;Modo=$c.Target.Modo;Aprovado=($null -eq $failure -and ($tested -or $provisioned -or $resume) -and $closed);
        OperacaoRetomada=$(if($resume){$operation}else{$null});AceiteFinanceiroComprovado=$false;
        Tentativa=$(if($b2){'b2d2ec763706'}else{$null});Antecedente=$c.Antecedente;
        VinculacaoConcluida=($resume -and $operation -ceq 'BIND' -and $null -eq $failure -and $closed);
        FalhaEtapa=$failure;Motivo=$reason;SystemIdentifier=$c.Cluster;TesteExecutadoComSucesso=$tested;
        ProvisionamentoConcluido=$provisioned;Fixture=$c.Fixture;
        EncerramentoConfirmado=$closed;Processo=$c.Owned;ProcessosFilhosPendentes=$pending;Diretorio=$c.Target.Root}
    try{Write-GIC4Evidence $c $result}catch{$result.Aprovado=$false;$result.FalhaEtapa='evidencia_final_nao_preservada'}
    if($null -ne $c.ResumeLock){$c.ResumeLock.Dispose()}
    return $result
}

if($MyInvocation.InvocationName -ne '.' -and ($ExecutarC4 -or $ProvisionarRenovacaoC4 -or $RetomarVinculacaoC4 -or $ReceberInvoiceInicialC4 -or $RetomarVinculacaoB2C4)){
    if($Plano -or @(@($ExecutarC4,$ProvisionarRenovacaoC4,$RetomarVinculacaoC4,$ReceberInvoiceInicialC4,$RetomarVinculacaoB2C4)|Where-Object{$_}).Count -ne 1){
        Write-Output 'Flags incompativeis; nenhuma operacao autorizada.';exit 20
    }
    if(($ExecutarC4 -and $ExecutarC4 -cne 'AUTORIZO_TESTE_CONCORRENTE_781c38dbf7c8') -or
        ($ProvisionarRenovacaoC4 -and $ProvisionarRenovacaoC4 -cne 'AUTORIZO_FIXTURE_RENOVACAO_2b6ec7637706') -or
        ($RetomarVinculacaoC4 -and $RetomarVinculacaoC4 -cne 'AUTORIZO_VINCULACAO_2b6ec7637706') -or
        ($ReceberInvoiceInicialC4 -and $ReceberInvoiceInicialC4 -cne 'AUTORIZO_RECEPCAO_INICIAL_2b6ec7637706') -or
        ($RetomarVinculacaoB2C4 -and $RetomarVinculacaoB2C4 -cne 'AUTORIZO_VINCULACAO_B2_2b6ec7637706')){
        Write-Output 'Autorizacao incompativel com a entrada.';exit 20
    }
    if($PSScriptRoot -ine 'C:\Gereigreja\scripts\homologacao'){Write-Output 'Local do coordenador divergente.';exit 20}
    . (Join-Path $PSScriptRoot 'Verificar-PortaPostgresql.ps1')
    $authorization=$ExecutarC4;if($ProvisionarRenovacaoC4){$authorization=$ProvisionarRenovacaoC4}
    if($RetomarVinculacaoC4){$authorization=$RetomarVinculacaoC4}
    if($ReceberInvoiceInicialC4){$authorization=$ReceberInvoiceInicialC4}
    if($RetomarVinculacaoB2C4){$authorization=$RetomarVinculacaoB2C4}
    $c4Result=Invoke-GIC4Run $authorization
    Write-Output ($c4Result|ConvertTo-Json -Compress -Depth 6)
    if($c4Result.Aprovado){exit 0}else{exit 20}
}

if ($MyInvocation.InvocationName -ne '.') {
    Write-Output '8AA: PREPARACAO APENAS. Execucao operacional bloqueada; codigo 20.'
    Write-Output 'Futuro: operador manual, preflight, intencao duravel, porta atual, start unico, identidades, operacao autorizada, stop fast e estado final.'
    Write-Output 'Faltam adaptadores reais revisados e integracao 8T sem duplicar o dono do start/stop. Nenhum servico sera iniciado.'
    exit 20
}
