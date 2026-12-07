#Requires -Version 5.1
<#
8AB: somente leitura, execucao MANUAL futura no PowerShell comum do proprietario.
0=APROVADO PARA ANALISE; 10=BLOQUEADO; 20=INDETERMINADO.
Nenhum resultado autoriza start. Nao reserva porta e nao comprova identidade online.
Sem SQL, worker, senha, journal de start ou encerramento de processos.
#>
Set-StrictMode -Version Latest

function New-GIReadOnlyBlocked {
    param([string]$Reason)
    $errorObject=[InvalidOperationException]::new('Divergencia de preflight.')
    $errorObject.Data['GIReadOnlyBlocked']=$Reason
    return $errorObject
}

function Get-GIReadOnlyReference {
    $r=Get-GICoordTarget
    if ($r.RunId -cne 'a63388b04844' -or $r.Cluster -cne '7714408141576184216' -or
        $r.Data -cne 'C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data' -or
        $r.Root -cne 'C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844' -or
        $r.Host -cne '127.0.0.1' -or $r.Porta -ne 55439 -or
        $r.Banco -cne 'p313_a63388b04844_test' -or $r.Role -cne 'p313_test' -or $r.Versao -cne '17.6') {
        throw (New-GIReadOnlyBlocked 'referencia_divergente')
    }
    $r|Add-Member Backup 'C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p315d8k-backup-a63388b04844-20261202T164607Z'
    $r|Add-Member ManifestSHA 'ab675cbece8c70d37ed397158e84fc99bc4fa7d5f9b99eea94478fcac9b5e375'
    return $r
}

function Assert-GIReadOnlyEnvironment {
    foreach($key in [Environment]::GetEnvironmentVariables().Keys) {
        if ([string]$key -match '^(PG|STRIPE_)|^(DATABASE_URL|DJANGO_SETTINGS_MODULE|HTTP_PROXY|HTTPS_PROXY|ALL_PROXY|PYTHONPATH|PYTHONHOME)$') {
            throw (New-GIReadOnlyBlocked 'variavel_herdada_incompativel')
        }
    }
}

function Assert-GIReadOnlyPaths {
    param($reference)
    $bin='C:\Program Files\PostgreSQL\17\bin'
    if ($reference.Executavel -cne ($bin+'\postgres.exe')) {throw (New-GIReadOnlyBlocked 'executavel_divergente')}
    foreach($path in @($reference.Root,$reference.Data,$bin,$reference.Backup,($reference.Backup+'\data'))) {
        if ([IO.Path]::GetFullPath($path) -ine $path) {throw (New-GIReadOnlyBlocked 'diretorio_nao_canonico')}
        $directory=Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if (-not $directory.PSIsContainer) {throw (New-GIReadOnlyBlocked 'diretorio_invalido')}
        while($null -ne $directory) {
            if (($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {throw (New-GIReadOnlyBlocked 'redirecionamento_recusado')}
            $directory=$directory.Parent
        }
    }
}

function Get-GIReadOnlyCommand {
    param([string]$Mode)
    $bin='C:\Program Files\PostgreSQL\17\bin'
    switch -CaseSensitive ($Mode) {
        'POSTGRES_VERSION' {return [pscustomobject]@{Exe=($bin+'\postgres.exe');Args='--version';Hash='54e7e05939e61f3462e3fd295bc12292623ad3cf010c02ae9cc3295a64b0770f'}}
        'PGCTL_VERSION' {return [pscustomobject]@{Exe=($bin+'\pg_ctl.exe');Args='--version';Hash='4343536036689feb178461c559cc71c1003d11d9a7b9191ddd13e1fb835481f4'}}
        'CONTROL_VERSION' {return [pscustomobject]@{Exe=($bin+'\pg_controldata.exe');Args='--version';Hash='89726a7f9bf9a359ad49bec3b8e1fa94effa9b04edbcf1c493afcfcdaa178036'}}
        'CONTROL_ID' {return [pscustomobject]@{Exe=($bin+'\pg_controldata.exe');Args='"C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data"';Hash='89726a7f9bf9a359ad49bec3b8e1fa94effa9b04edbcf1c493afcfcdaa178036'}}
        default {throw (New-GIReadOnlyBlocked 'comando_nao_permitido')}
    }
}

function Invoke-GIReadOnlyBinary {
    param([string]$Mode)
    # Lista positiva de executavel/argumentos, sem shell ou comando arbitrario.
    $command=Get-GIReadOnlyCommand $Mode
    $item=Get-Item -LiteralPath $command.Exe -Force -ErrorAction Stop
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {throw (New-GIReadOnlyBlocked 'binario_redirecionado')}
    if ((Get-FileHash -LiteralPath $command.Exe -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() -cne $command.Hash) {
        throw (New-GIReadOnlyBlocked 'hash_binario_divergente')
    }
    $info=[Diagnostics.ProcessStartInfo]::new()
    $info.FileName=$command.Exe;$info.Arguments=$command.Args
    $info.WorkingDirectory='C:\Program Files\PostgreSQL\17\bin'
    $info.UseShellExecute=$false;$info.CreateNoWindow=$true
    $info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
    $info.EnvironmentVariables.Clear()
    foreach($key in @('SystemRoot','WINDIR','COMSPEC','TEMP','TMP')) {
        $value=[Environment]::GetEnvironmentVariable($key,'Process')
        if ($null -ne $value) {$info.EnvironmentVariables[$key]=$value}
    }
    $info.EnvironmentVariables['LC_ALL']='C'
    $process=[Diagnostics.Process]::new();$process.StartInfo=$info
    try {
        if (-not $process.Start()) {throw 'comando_nao_iniciado'}
        $stdout=$process.StandardOutput.ReadToEndAsync();$stderr=$process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit(10000)) {throw 'timeout_comando_leitura'}
        if ($process.ExitCode -ne 0 -or -not [string]::IsNullOrWhiteSpace($stderr.Result) -or $stdout.Result.Length -gt 65536) {throw 'comando_leitura_indeterminado'}
        return $stdout.Result.Trim()
    } finally {$process.Dispose()}
}

function Test-GIReadOnlyPidFile {
    $path='C:\Users\ju_ju\AppData\Local\Temp\gereigreja-p313-a63388b04844\data'
    # Enumerar o diretorio com ErrorAction Stop, sem confundir erro com ausencia.
    return @((Get-ChildItem -LiteralPath $path -Force -ErrorAction Stop)|Where-Object {$_.Name -ieq 'postmaster.pid'}).Count -ne 0
}

function Get-GISafeBackupPath {
    param([string]$Base,[string]$Relative)
    if ([string]::IsNullOrWhiteSpace($Relative) -or [IO.Path]::IsPathRooted($Relative) -or
        $Relative -match '[:\x00]|(^|[\\/])\.\.([\\/]|$)') {throw (New-GIReadOnlyBlocked 'manifesto_caminho_invalido')}
    foreach($part in ($Relative -split '[\\/]')) {
        if ($part -match '^\.env(?:\.|$)|^pgpass(?:\.|$)') {throw (New-GIReadOnlyBlocked 'arquivo_sensivel_recusado')}
    }
    $root=[IO.Path]::GetFullPath($Base).TrimEnd('\')+'\'
    $full=[IO.Path]::GetFullPath([IO.Path]::Combine($Base,$Relative))
    if (-not $full.StartsWith($root,[StringComparison]::OrdinalIgnoreCase)) {throw (New-GIReadOnlyBlocked 'manifesto_fora_do_backup')}
    return $full
}

function Test-GIReadOnlyBackup {
    param($reference)
    $manifest=[IO.Path]::Combine($reference.Backup,'inventario.json')
    $item=Get-Item -LiteralPath $manifest -Force -ErrorAction Stop
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {throw (New-GIReadOnlyBlocked 'manifesto_redirecionado')}
    if ((Get-FileHash -LiteralPath $manifest -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() -cne $reference.ManifestSHA) {throw (New-GIReadOnlyBlocked 'manifesto_divergente')}
    $inventory=Get-Content -Raw -LiteralPath $manifest -ErrorAction Stop|ConvertFrom-Json -ErrorAction Stop
    if ($inventory.system_identifier -cne $reference.Cluster -or $inventory.inventario -isnot [array] -or $inventory.inventario.Count -eq 0) {throw (New-GIReadOnlyBlocked 'manifesto_invalido')}
    $data=[IO.Path]::Combine($reference.Backup,'data')
    $stack=[Collections.Generic.Stack[string]]::new();$stack.Push($data)
    $files=[Collections.Generic.List[string]]::new()
    while($stack.Count -gt 0) {
        $current=$stack.Pop()
        foreach($child in @(Get-ChildItem -LiteralPath $current -Force -ErrorAction Stop)) {
            if (($child.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {throw (New-GIReadOnlyBlocked 'backup_redirecionado')}
            if ($child.PSIsContainer) {$stack.Push($child.FullName)} else {$files.Add($child.FullName.ToLowerInvariant())}
        }
    }
    $expected=[Collections.Generic.List[string]]::new()
    foreach($row in $inventory.inventario) {
        if ($row.path -isnot [string] -or $row.sha256 -isnot [string] -or $row.sha256 -cnotmatch '^[a-f0-9]{64}$') {throw (New-GIReadOnlyBlocked 'linha_manifesto_invalida')}
        $path=Get-GISafeBackupPath $data $row.path
        if ($expected.Contains($path.ToLowerInvariant())) {throw (New-GIReadOnlyBlocked 'manifesto_duplicado')}
        $expected.Add($path.ToLowerInvariant())
        if (-not $files.Contains($path.ToLowerInvariant())) {throw (New-GIReadOnlyBlocked 'backup_incompleto')}
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant() -cne $row.sha256) {throw (New-GIReadOnlyBlocked 'backup_divergente')}
    }
    if ($files.Count -ne $expected.Count) {throw (New-GIReadOnlyBlocked 'backup_arquivos_extras')}
    return [pscustomobject]@{Integro=$true;Arquivos=$expected.Count}
}

function Invoke-GIPreflightLeitura {
    $phase='contexto';$metadata=$null
    try {
        $metadata=Get-GIPortMetadata
        if ($metadata.Windows -isnot [bool] -or -not $metadata.Windows) {throw (New-GIReadOnlyBlocked 'windows_obrigatorio')}
        if ($metadata.Administrador -isnot [bool]) {throw 'elevacao_indeterminada'}
        if ($metadata.Administrador) {throw (New-GIReadOnlyBlocked 'contexto_elevado_recusado')}
        Assert-GIReadOnlyEnvironment
        $reference=Get-GIReadOnlyReference
        $phase='diretorios';Assert-GIReadOnlyPaths $reference
        $phase='versoes';$versions=@{}
        foreach($pair in @(@('POSTGRES_VERSION','postgres'),@('PGCTL_VERSION','pg_ctl'),@('CONTROL_VERSION','pg_controldata'))) {
            $version=Invoke-GIReadOnlyBinary $pair[0]
            if ($version -cne ($pair[1]+' (PostgreSQL) 17.6')) {throw (New-GIReadOnlyBlocked 'versao_divergente')}
            $versions[$pair[1]]='17.6'
        }
        $phase='identidade_offline';$control=Invoke-GIReadOnlyBinary 'CONTROL_ID'
        $ids=@([regex]::Matches($control,'(?m)^Database system identifier:\s*([0-9]+)\s*$'))
        $states=@([regex]::Matches($control,'(?m)^Database cluster state:\s*([^\r\n]+)'))
        if ($ids.Count -ne 1 -or $states.Count -ne 1) {throw 'controldata_incompleto'}
        if ($ids[0].Groups[1].Value -cne $reference.Cluster) {throw (New-GIReadOnlyBlocked 'cluster_divergente')}
        if ($states[0].Groups[1].Value.Trim() -cne 'shut down') {throw (New-GIReadOnlyBlocked 'estado_divergente')}
        if (Test-GIReadOnlyPidFile) {throw (New-GIReadOnlyBlocked 'postmaster_pid_presente')}
        $phase='backup';$backup=Test-GIReadOnlyBackup $reference
        if ($backup.Integro -isnot [bool] -or -not $backup.Integro) {throw 'backup_nao_comprovado'}
        $phase='porta';$context=New-GICoordContext;$receipt=Get-GICoordReceipt $context
        if ($null -ne $receipt.Value -and $receipt.Value -isnot [string] -and $receipt.Value.Estado -ceq 'OCUPADA') {throw (New-GIReadOnlyBlocked 'porta_ocupada')}
        Assert-GICoordReceipt $context $receipt
        return [pscustomobject]@{RUN_ID=$reference.RunId;Estado='APROVADO PARA ANALISE';CodigoSaida=0;
            AutorizaStart=$false;Contexto=$metadata;Cluster=$reference.Cluster;Versao='17.6';
            EstadoOffline='shut down';Porta=55439;BackupArquivos=$backup.Arquivos;
            DiretoriosCanonicos=$true;PostmasterPidAusente=$true;VersoesExecutaveis=$versions;
            BancoEsperado=$reference.Banco;RoleEsperada=$reference.Role;AtestacaoOnline=$false;
            Amostras=$receipt.Value.Amostras;Limites='Nao reserva porta, nao atesta identidade online, nao autoriza start.'}
    } catch {
        $state='INDETERMINADO';$code=20;$reason=$phase
        if ($_.Exception.Data.Contains('GIReadOnlyBlocked')) {$state='BLOQUEADO';$code=10;$reason=$_.Exception.Data['GIReadOnlyBlocked']}
        return [pscustomobject]@{RUN_ID='a63388b04844';Estado=$state;CodigoSaida=$code;AutorizaStart=$false;
            Contexto=$metadata;Motivo=$reason;CodigoErro=$_.Exception.HResult;
            Limites='Somente diagnostico: nenhum erro permite start, stop ou operacao no banco.'}
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    . (Join-Path $PSScriptRoot 'Verificar-PortaPostgresql.ps1')
    . (Join-Path $PSScriptRoot 'Preparar-CoordenacaoPostgresql.ps1')
    $report=Invoke-GIPreflightLeitura
    Write-Output ($report|ConvertTo-Json -Depth 9)
    exit $report.CodigoSaida
}
