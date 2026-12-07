#Requires -Version 5.1
<#
8AC: lancador MANUAL do preflight de leitura. Sem escolha de comando ou alvo.
Somente o filho recebe ambiente novo; nenhum valor herdado e registrado.
Nao inicia o coordenador, worker, servico ou operacao persistente.
#>
Set-StrictMode -Version Latest

function New-GIReadOnlyChildInfo {
    param([Collections.IDictionary]$ParentEnvironment)
    if ($null -eq $ParentEnvironment) {throw 'ambiente_ausente'}
    $removed=$false
    foreach($key in $ParentEnvironment.Keys) {
        if ([string]$key -ieq 'DJANGO_SETTINGS_MODULE') {$removed=$true;continue}
        if ([string]$key -match '^(PG|STRIPE_|GEREIGREJA_)|^(DATABASE_URL|HTTP_PROXY|HTTPS_PROXY|ALL_PROXY|NO_PROXY|REQUESTS_CA_BUNDLE|CURL_CA_BUNDLE|SSL_CERT_FILE|SSL_CERT_DIR|PYTHONPATH|PYTHONHOME)$') {
            throw 'ambiente_herdado_incompativel_valores_omitidos'
        }
    }
    $info=[Diagnostics.ProcessStartInfo]::new()
    $info.FileName=[IO.Path]::Combine([Environment]::GetFolderPath('System'),'WindowsPowerShell\v1.0\powershell.exe')
    $info.Arguments='-NoProfile -NonInteractive -File "C:\Gereigreja\scripts\homologacao\Preflight-LeituraPostgresql.ps1"'
    $info.WorkingDirectory='C:\Gereigreja'
    $info.UseShellExecute=$false;$info.CreateNoWindow=$true
    $info.RedirectStandardOutput=$true;$info.RedirectStandardError=$true
    $info.EnvironmentVariables.Clear()
    $allowed=@('SYSTEMROOT','WINDIR','COMSPEC','PATH','PATHEXT','TEMP','TMP',
        'USERPROFILE','LOCALAPPDATA','APPDATA','PROGRAMDATA','PROGRAMFILES',
        'PROGRAMFILES(X86)','COMMONPROGRAMFILES','COMMONPROGRAMFILES(X86)','OS')
    foreach($key in $ParentEnvironment.Keys) {
        if ([string]$key -ieq 'DJANGO_SETTINGS_MODULE') {continue}
        if ([string]$key -in $allowed) {$info.EnvironmentVariables[[string]$key]=[string]$ParentEnvironment[$key]}
    }
    $info.EnvironmentVariables['LC_ALL']='C'
    return [pscustomobject]@{Info=$info;Decisao=[pscustomobject]@{
        Tipo='isolamento';Destino='preflight_somente_leitura';SettingsHerdadoOmitido=$removed;
        AmbientePaiAlterado=$false;DjangoInicializado=$false;AutorizaStart=$false
    }}
}

function New-GIReadOnlyIncompleteResult {
    return [pscustomobject]@{RUN_ID='a63388b04844';Estado='INDETERMINADO';CodigoSaida=20;
        Motivo='resultado_preflight_ausente_invalido_ou_incoerente';AutorizaStart=$false}
}

function New-GIReadOnlyChildProcessObject {
    param($Info)
    $child=[Diagnostics.Process]::new();$child.StartInfo=$Info
    return $child
}

function Resolve-GIReadOnlyChildResult {
    param($ExitCode,[string]$Stdout,[string]$Stderr)
    try {
        if ($ExitCode -isnot [int] -or $ExitCode -notin @(0,10,20) -or
            [string]::IsNullOrWhiteSpace($Stdout) -or $Stdout.Length -gt 65536 -or
            -not [string]::IsNullOrWhiteSpace($Stderr)) {throw 'transcript_invalido'}
        # Um unico objeto integral, nao a ultima linha ou JSON de arquivo externo.
        $r=ConvertFrom-Json -InputObject $Stdout -ErrorAction Stop
        if ($null -eq $r -or $r -is [array] -or $r.RUN_ID -cne 'a63388b04844' -or
            $r.CodigoSaida -isnot [int] -or $r.CodigoSaida -ne $ExitCode -or
            $r.AutorizaStart -isnot [bool] -or $r.AutorizaStart) {throw 'contrato_invalido'}
        $states=@{0='APROVADO PARA ANALISE';10='BLOQUEADO';20='INDETERMINADO'}
        if ($r.Estado -cne $states[$ExitCode]) {throw 'codigo_estado_divergentes'}
        if ($null -ne $r.Contexto) {
            $contextNames=@($r.Contexto.PSObject.Properties|ForEach-Object{$_.Name})
            if ($contextNames.Count -ne 3) {throw 'contexto_inesperado'}
            foreach($name in $contextNames){if($name -cnotin @('Windows','PowerShell','Administrador')){throw 'campo_contexto_inesperado'}}
            if ($r.Contexto.PowerShell -isnot [string] -or $r.Contexto.PowerShell -cnotmatch '^[0-9]+(?:\.[0-9]+){1,3}$') {throw 'versao_shell_invalida'}
        }
        if ($ExitCode -eq 0) {
            $allowed=@('RUN_ID','Estado','CodigoSaida','AutorizaStart','Contexto','Cluster','Versao',
                'EstadoOffline','Porta','BackupArquivos','DiretoriosCanonicos','PostmasterPidAusente',
                'VersoesExecutaveis','BancoEsperado','RoleEsperada','AtestacaoOnline','Amostras','Limites')
            if ($r.Cluster -cne '7714408141576184216' -or $r.Versao -cne '17.6' -or
                $r.EstadoOffline -cne 'shut down' -or $r.Porta -isnot [int] -or $r.Porta -ne 55439 -or
                $r.BackupArquivos -isnot [int] -or $r.BackupArquivos -le 0 -or
                $r.DiretoriosCanonicos -isnot [bool] -or -not $r.DiretoriosCanonicos -or
                $r.PostmasterPidAusente -isnot [bool] -or -not $r.PostmasterPidAusente -or
                $r.AtestacaoOnline -isnot [bool] -or $r.AtestacaoOnline -or
                $r.BancoEsperado -cne 'p313_a63388b04844_test' -or $r.RoleEsperada -cne 'p313_test') {throw 'preflight_incompleto'}
            if ($r.Contexto.Windows -isnot [bool] -or -not $r.Contexto.Windows -or
                $r.Contexto.Administrador -isnot [bool] -or $r.Contexto.Administrador -or
                $r.Contexto.PowerShell -isnot [string] -or [string]::IsNullOrWhiteSpace($r.Contexto.PowerShell)) {throw 'contexto_invalido'}
            $names=@('postgres','pg_ctl','pg_controldata')
            $actualNames=@($r.VersoesExecutaveis.PSObject.Properties|ForEach-Object{$_.Name})
            if ($actualNames.Count -ne 3) {throw 'versoes_incompletas'}
            foreach($name in $names) {if($r.VersoesExecutaveis.$name -cne '17.6'){throw 'versao_divergente'}}
            if ($r.Amostras -isnot [array] -or $r.Amostras.Count -ne 2) {throw 'amostras_incompletas'}
            foreach($sample in $r.Amostras) {
                $sampleNames=@($sample.PSObject.Properties|ForEach-Object{$_.Name})
                if ($sampleNames.Count -ne 7) {throw 'campos_amostra_incompletos'}
                foreach($name in $sampleNames){if($name -cnotin @('UTC','Ok','Motivo','CodigoErro','TotalTCP','Listeners','Familias')){throw 'campo_amostra_inesperado'}}
                if ($sample.Ok -isnot [bool] -or -not $sample.Ok -or
                    $sample.Listeners -isnot [array] -or $sample.Listeners.Count -ne 0 -or
                    $sample.Familias -isnot [array] -or $sample.Familias.Count -ne 2 -or
                    (($sample.Familias|Sort-Object) -join ',') -cne '2,23' -or
                    $sample.TotalTCP -isnot [int] -or $sample.TotalTCP -le 0 -or
                    $sample.UTC -isnot [string] -or [string]::IsNullOrWhiteSpace($sample.UTC)) {throw 'amostra_nao_comprovada'}
                foreach($family in $sample.Familias){if($family -isnot [int]){throw 'familia_invalida'}}
                $instant=[datetimeoffset]::MinValue
                if (-not [datetimeoffset]::TryParse($sample.UTC,[ref]$instant) -or
                    $sample.Motivo -cne 'consulta_confirmada' -or $null -ne $sample.CodigoErro) {throw 'amostra_malformada'}
            }
        } else {
            $allowed=@('RUN_ID','Estado','CodigoSaida','AutorizaStart','Contexto','Motivo','CodigoErro','Limites')
            if ($r.Motivo -isnot [string] -or $r.Motivo -cnotmatch '^[a-z0-9_]{1,128}$') {throw 'motivo_invalido'}
        }
        $properties=@($r.PSObject.Properties|ForEach-Object{$_.Name})
        if ($properties.Count -ne $allowed.Count) {throw 'campos_incompletos_ou_extras'}
        foreach($name in $properties){if($name -cnotin $allowed){throw 'campo_inesperado'}}
        if ($r.Limites -isnot [string] -or [string]::IsNullOrWhiteSpace($r.Limites)) {throw 'limites_ausentes'}
        return $r
    } catch {
        # Nunca reproduzir payload parcial, stderr, mensagens ou valores sensiveis.
        return New-GIReadOnlyIncompleteResult
    }
}

function Invoke-GIReadOnlyChildProcess {
    param($Child)
    try {
        if (-not $Child.Start()) {throw 'filho_nao_iniciado'}
        # Drenar as duas saidas simultaneamente antes da espera pelo encerramento.
        $stdout=$Child.StandardOutput.ReadToEndAsync()
        $stderr=$Child.StandardError.ReadToEndAsync()
        $Child.WaitForExit()
        return Resolve-GIReadOnlyChildResult $Child.ExitCode $stdout.Result $stderr.Result
    } catch {
        return New-GIReadOnlyIncompleteResult
    } finally {$Child.Dispose()}
}

if ($MyInvocation.InvocationName -ne '.') {
    try {
        $prepared=New-GIReadOnlyChildInfo ([Environment]::GetEnvironmentVariables())
        Write-Output ($prepared.Decisao|ConvertTo-Json -Compress)
        $child=New-GIReadOnlyChildProcessObject $prepared.Info
        $report=Invoke-GIReadOnlyChildProcess $child
        Write-Output ($report|ConvertTo-Json -Depth 9)
        exit $report.CodigoSaida
    } catch {
        Write-Output '{"Estado":"INDETERMINADO","CodigoSaida":20,"Motivo":"isolamento_ou_lancamento_recusado","AutorizaStart":false}'
        exit 20
    }
}
