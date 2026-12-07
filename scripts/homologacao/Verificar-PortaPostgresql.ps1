#Requires -Version 5.1
<#
Diagnostico manual pontual P3.15D.8Y. Nao autoriza inicializacao de servicos.
Saidas: 0=LIVRE; 10=OCUPADA; 20=INDETERMINADA.
Sem listener observado NAO significa porta reservada nem identidade comprovada.
Duas amostras nao eliminam corridas posteriores. Atestacao apos start permanece
obrigatoria. Nao encerra processos, nao grava arquivos e nao solicita elevacao.
Dot-source apenas define funcoes, para testes com providers simulados.
#>
Set-StrictMode -Version Latest

function Get-GIPortMetadata {
    $windows = [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
    $admin = $null
    if ($windows) {
        $identity = $null
        try {
            $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
            $principal = [Security.Principal.WindowsPrincipal]::new($identity)
            $admin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        } finally {
            if ($null -ne $identity) { $identity.Dispose() }
        }
    }
    return [pscustomobject]@{ Windows=$windows; PowerShell=[string]$PSVersionTable.PSVersion; Administrador=$admin }
}

function Get-GIPortSample {
    $time = [datetime]::UtcNow.ToString('o')
    $listeners = @()
    $families = @()
    $total = 0
    $phase = 'consulta_tcp'
    try {
        # Consulta local completa; nao inferir sucesso de um filtro vazio.
        $all = @(Get-NetTCPConnection -ErrorAction Stop)
        $total = $all.Count
        if ($total -eq 0) { throw 'provider_vazio_nao_comprovado' }
        foreach ($row in $all) {
            $phase = 'formato_tcp'
            foreach ($field in @('LocalAddress','LocalPort','State','OwningProcess')) {
                if ($null -eq $row -or $null -eq $row.PSObject.Properties[$field]) { throw 'formato_invalido' }
            }
            $address = $null
            if (-not [Net.IPAddress]::TryParse([string]$row.LocalAddress, [ref]$address)) { throw 'endereco_invalido' }
            $family = [int]$address.AddressFamily
            if ($family -notin @(2,23)) { throw 'familia_invalida' }
            $families += $family
            $localPort = 0
            if (-not [int]::TryParse([string]$row.LocalPort, [ref]$localPort) -or $localPort -lt 1 -or $localPort -gt 65535) { throw 'porta_invalida' }
            $state = [string]$row.State
            if ($state -notin @('Closed','Listen','SynSent','SynReceived','Established','FinWait1','FinWait2','CloseWait','Closing','LastAck','TimeWait','DeleteTcb','Bound')) { throw 'estado_invalido' }
            if ($localPort -ne 55439 -or $state -ne 'Listen') { continue }
            $entry = [pscustomobject]@{
                Endereco=$address.ToString(); Porta=55439; PID=$null
                Identidade='INDETERMINADA'; Processo=$null; CriadoUTC=$null
            }
            $listeners += $entry
            $owner = 0
            if (-not [int]::TryParse([string]$row.OwningProcess, [ref]$owner) -or $owner -le 0) { throw 'pid_indeterminado' }
            $entry.PID = $owner
            $phase = 'consulta_processo_cim'
            $processes = @(Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $owner" -Property ProcessId,Name,CreationDate -ErrorAction Stop)
            if ($processes.Count -ne 1) { throw 'processo_indeterminado' }
            $process = $processes[0]
            foreach ($field in @('ProcessId','Name','CreationDate')) {
                if ($null -eq $process.PSObject.Properties[$field]) { throw 'identidade_incompleta' }
            }
            $confirmed = 0
            if (-not [int]::TryParse([string]$process.ProcessId, [ref]$confirmed) -or $confirmed -ne $owner) { throw 'pid_divergente' }
            if ([string]$process.Name -notmatch '^[a-zA-Z0-9_. -]{1,128}$' -or $process.CreationDate -isnot [datetime]) { throw 'identidade_invalida' }
            $entry.Processo = [string]$process.Name
            $entry.CriadoUTC = $process.CreationDate.ToUniversalTime().ToString('o')
            $entry.Identidade = 'PID_E_PROCESSO_CONFIRMADOS'
        }
        $phase = 'cobertura_ipv4_ipv6'
        # Sem evidencia de ambas as familias, nao alegar cobertura completa.
        if (2 -notin $families -or 23 -notin $families) { throw 'familia_nao_comprovada' }
        return [pscustomobject]@{ UTC=$time; Ok=$true; Motivo='consulta_confirmada'; CodigoErro=$null; TotalTCP=$total; Listeners=@($listeners); Familias=@(2,23) }
    } catch {
        # Nao imprimir mensagem bruta, caminhos ou propriedades pessoais.
        return [pscustomobject]@{ UTC=$time; Ok=$false; Motivo=$phase; CodigoErro=$_.Exception.HResult; TotalTCP=$total; Listeners=@($listeners); Familias=@($families | Sort-Object -Unique) }
    }
}

function Resolve-GIPortSamples {
    param($First, $Second)
    $state = 'INDETERMINADA'
    $code = 20
    $reason = 'consulta_falhou_ou_incompleta'
    if ($First.Ok -and $Second.Ok) {
        $keysA = @($First.Listeners | ForEach-Object { '{0}|{1}|{2}|{3}|{4}' -f $_.Endereco,$_.Porta,$_.PID,$_.Processo,$_.CriadoUTC } | Sort-Object -Unique)
        $keysB = @($Second.Listeners | ForEach-Object { '{0}|{1}|{2}|{3}|{4}' -f $_.Endereco,$_.Porta,$_.PID,$_.Processo,$_.CriadoUTC } | Sort-Object -Unique)
        if (($keysA -join "`n") -cne ($keysB -join "`n")) {
            $reason = 'amostras_divergentes'
        } elseif ($keysA.Count -eq 0) {
            $state = 'LIVRE'; $code = 0; $reason = 'sem_listener_observado_em_duas_amostras'
        } else {
            $state = 'OCUPADA'; $code = 10; $reason = 'listeners_concordantes'
        }
    }
    return [pscustomobject]@{
        RUN_ID='a63388b04844'; Porta=55439; Metodo='Get-NetTCPConnection e CIM local'
        Estado=$state; CodigoSaida=$code; Motivo=$reason; IntervaloMS=200
        Amostras=@($First,$Second)
        Limites='Diagnostico pontual: nao reserva porta, nao comprova identidade do servidor, nao elimina corridas e nao autoriza start.'
    }
}

function Invoke-GIPortCheck {
    try {
        $metadata = Get-GIPortMetadata
        if (-not $metadata.Windows) { throw 'plataforma_incompativel' }
        $first = Get-GIPortSample
        Start-Sleep -Milliseconds 200
        $second = Get-GIPortSample
        $result = Resolve-GIPortSamples $first $second
        $result | Add-Member -NotePropertyName Contexto -NotePropertyValue $metadata
        return $result
    } catch {
        return [pscustomobject]@{
            RUN_ID='a63388b04844'; Porta=55439; Metodo='Get-NetTCPConnection e CIM local'
            Estado='INDETERMINADA'; CodigoSaida=20; Motivo='contexto_ou_execucao_indeterminado'
            CodigoErro=$_.Exception.HResult
            Limites='Nao reserva porta, nao comprova identidade do servidor e nao autoriza start.'
        }
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    $result = Invoke-GIPortCheck
    Write-Output ('RUN_ID: {0} | Porta: {1} | Estado: {2} | Codigo: {3}' -f $result.RUN_ID,$result.Porta,$result.Estado,$result.CodigoSaida)
    Write-Output ($result | ConvertTo-Json -Depth 8)
    exit $result.CodigoSaida
}
