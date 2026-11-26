<#
.SYNOPSIS
    Restart the Asset Server when GET /health stops answering, and register the
    scheduled task that asks.

.DESCRIPTION
    Production went NOT RESPONDING and a restart of the IIS site did not bring
    it back. That is expected: stopping a site closes its binding and nothing
    else. The worker process and the python.exe HttpPlatformHandler launched
    under it (ADR-0001) keep running, and the next request after Start-Website
    is handed to the same stuck process. What brings it back is the app pool -
    which is what the console's own banner names - plus a kill of any serve
    process that outlived the pool, the case update.ps1's Remove-LibDir already
    meets.

    So a run here:
      1. asks /health twice, 15 seconds apart, and stops if either answers;
      2. writes what the serve process looked like to watchdog.log, because a
         restart hides the hang and the next person to read this wants to know
         whether it was spinning, leaking or waiting;
      3. under IIS (iis.json beside the install): stops the pool, kills any
         "serve" process left from the install, starts the pool and the site;
         without IIS: stops the AssetManagerServer service, kills it after 30
         seconds if it will not stop, and starts it;
      4. asks /health again for up to 90 seconds and exits 0 if it answered.

    A pin refusal does not restart anything: the server answered, with a
    certificate other than ssl_cert.pem, and a restart cannot change that.
    It logs what was presented instead - which LocalMachine\My certificate
    that is, and every http.sys binding on the port with the application that
    registered it - because a reboot re-applies IIS's bindings and wipes the
    evidence of whatever took the port over.

    The probe goes through Invoke-PinnedRequest and is held to
    <InstallDir>\ssl_cert.pem, the file every client pins - see that function
    for why this is not rule 1 turned off.

.PARAMETER InstallDir
    The server install. Defaults to deploy.json's installDir, then to the
    install this script sits in (package.ps1 ships it to <InstallDir>\tools\).

.PARAMETER ConfigPath
    deploy.json to read installDir from; see tools/deploy.example.json.

.PARAMETER Register
    Register (or replace) the "AssetManager Watchdog" scheduled task, running
    this script as SYSTEM every -EveryMinutes, instead of checking now.

.PARAMETER EveryMinutes
    How often the registered task runs. Default 5.

.EXAMPLE
    # once, on the server, elevated:
    C:\AssetManager\tools\watchdog.ps1 -Register

.EXAMPLE
    # one check now, by hand:
    C:\AssetManager\tools\watchdog.ps1
#>
param(
    [string] $InstallDir,
    [string] $ConfigPath,
    [switch] $Register,
    [int]    $EveryMinutes = 5
)

$ErrorActionPreference = "Stop"

$TaskName    = "AssetManager Watchdog"
$ServiceName = "AssetManagerServer"
$script:LogPath = $null

# Every line goes to the console and, once the install is known, to
# watchdog.log - a scheduled task has no console anyone reads.
function Log ($m) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $m
    Write-Host "  $m"
    if ($script:LogPath) {
        if ((Test-Path $script:LogPath) -and (Get-Item $script:LogPath).Length -gt 1MB) {
            Move-Item $script:LogPath "$($script:LogPath).1" -Force
        }
        Add-Content -Path $script:LogPath -Value $line -Encoding ASCII
    }
}
function Info ($m) { Log $m }
function Fail ($m) { Log "FAILED: $m"; exit 1 }

$admin = ([Security.Principal.WindowsPrincipal] `
    [Security.Principal.WindowsIdentity]::GetCurrent()
).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Fail "run this elevated: it stops and starts the server" }

. (Join-Path $PSScriptRoot "_deploy.ps1")
Initialize-DeploySettings $ConfigPath $PSBoundParameters $PSScriptRoot

$InstallDir = Resolve-Setting "InstallDir" $InstallDir $null
if (-not $InstallDir) {
    $InstallDir = Resolve-InstallFromTools $PSScriptRoot @("iis.json", "server_config.json")
}
if (-not $InstallDir -or -not (Test-Path $InstallDir)) {
    Fail "no install directory: pass -InstallDir, or set installDir in deploy.json"
}
$InstallDir = (Resolve-Path $InstallDir).Path
$script:LogPath = Join-Path $InstallDir "watchdog.log"

# -- Register ------------------------------------------------------------
if ($Register) {
    $argList = "-NoProfile -NonInteractive -ExecutionPolicy Bypass " +
               "-File `"$PSCommandPath`" -InstallDir `"$InstallDir`""
    $action    = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argList
    $trigger   = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
                     -RepetitionInterval (New-TimeSpan -Minutes $EveryMinutes)
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    # IgnoreNew: a run still waiting on a pool that will not stop must not have
    # a second one start beside it and stop the pool from under its own start.
    $settings  = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable `
                     -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
        -Principal $principal -Settings $settings -Force | Out-Null
    Log "registered '$TaskName': every $EveryMinutes minute(s) as SYSTEM, $PSCommandPath"
    exit 0
}

# -- What is serving this install ----------------------------------------
$iis = Read-JsonFile (Join-Path $InstallDir "iis.json")
if ($iis) {
    $port = [int] $iis.port
} else {
    $srvCfg = Read-JsonFile (Join-Path $InstallDir "server_config.json")
    $port = 8081
    if ($srvCfg -and $srvCfg.port) { $port = [int] $srvCfg.port }
}
$pemPath = Join-Path $InstallDir "ssl_cert.pem"
$scheme  = if (Test-Path $pemPath) { "https" } else { "http" }
$url     = "{0}://{1}:{2}/health" -f $scheme, $env:COMPUTERNAME, $port

function Get-ServeProcesses {
    # The headless entry point, started from this install: `serve` is the
    # argument web.config passes (install-iis.ps1). The console a person has
    # open runs from the same directory without it, and is left alone.
    @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe' OR Name='AssetServer.exe'" |
        Where-Object { $_.CommandLine -and
                       $_.CommandLine -like "*$InstallDir*" -and
                       $_.CommandLine -match '\bserve\b' })
}

# -- Check ---------------------------------------------------------------
$last = Invoke-PinnedRequest -Url $url -PinPath $pemPath -TimeoutSec 15
if ($last.StatusCode -ne 200) {
    Start-Sleep -Seconds 15
    $last = Invoke-PinnedRequest -Url $url -PinPath $pemPath -TimeoutSec 15
}
if ($last.StatusCode -eq 200) { exit 0 }

if ($last.Pinned -and $last.Presented -and $last.Presented -ne $last.Pinned) {
    Log "$url answered with a certificate other than ssl_cert.pem - not restarting"
    Log "  presented   : $($last.Presented)"
    Log "  ssl_cert.pem: $($last.Pinned)"
    # Which certificate that is, if this machine holds it: the fingerprint is
    # SHA-256, the store and netsh speak SHA-1 thumbprints.
    foreach ($c in Get-ChildItem Cert:\LocalMachine\My) {
        if ((Get-CertFingerprint -Der $c.RawData) -eq $last.Presented) {
            Log ("  presented is LocalMachine\My {0}, {1}, expires {2:yyyy-MM-dd}" -f
                 $c.Thumbprint, $c.Subject, $c.NotAfter)
        }
    }
    # The live http.sys table, not IIS's config: a binding another program
    # registered on this port - ip:port or hostname:port, either of which wins
    # over IIS's 0.0.0.0 - shows here with its own Application ID. IIS's is
    # {4dc3e181-e14b-4a21-b022-59fc669b0914}.
    $block = @()
    foreach ($line in @(netsh http show sslcert) + "") {
        if ($line.Trim()) { $block += $line.Trim(); continue }
        if ($block -and $block[0] -match ":$port\b") {
            foreach ($b in $block) {
                if ($b -match '^(IP:port|Hostname:port|Certificate Hash|Application ID|Certificate Store Name)') {
                    Log "  http.sys    : $b"
                }
            }
        }
        $block = @()
    }
    exit 2
}

Log "$url did not answer twice: $($last.Error)"
foreach ($p in Get-ServeProcesses) {
    $gp = Get-Process -Id $p.ProcessId -ErrorAction SilentlyContinue
    if ($gp) {
        Log ("serve pid {0}: started {1}, cpu {2:N0}s, threads {3}, handles {4}, memory {5:N0} MB" -f
             $gp.Id, $gp.StartTime, $gp.TotalProcessorTime.TotalSeconds,
             $gp.Threads.Count, $gp.HandleCount, ($gp.WorkingSet64 / 1MB))
    }
}

# -- Restart -------------------------------------------------------------
if ($iis) {
    Import-Module WebAdministration
    $pool = $iis.app_pool
    $site = $iis.site
    Log "restarting app pool $pool and site $site"

    # Asked before each call: Stop-WebAppPool on a stopped pool and
    # Start-WebAppPool on a started one throw (see update.ps1's Stop-HostPool).
    $st = (Get-WebAppPoolState -Name $pool).Value
    if ($st -eq "Started" -or $st -eq "Starting") { Stop-WebAppPool -Name $pool }
    foreach ($i in 1..30) {
        if ((Get-WebAppPoolState -Name $pool).Value -eq "Stopped") { break }
        Start-Sleep -Seconds 1
    }
    foreach ($p in Get-ServeProcesses) {
        Log "killing serve pid $($p.ProcessId), which outlived the pool"
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }
    Start-WebAppPool -Name $pool
    if ((Get-WebsiteState -Name $site).Value -ne "Started") { Start-Website -Name $site }
} else {
    $svc = Get-CimInstance Win32_Service -Filter "Name='$ServiceName'"
    if (-not $svc) { Fail "no iis.json in $InstallDir and no $ServiceName service: nothing to restart" }
    Log "restarting service $ServiceName"
    if ($svc.State -ne "Stopped") {
        & sc.exe stop $ServiceName | Out-Null
        foreach ($i in 1..30) {
            if ((Get-Service $ServiceName).Status -eq "Stopped") { break }
            Start-Sleep -Seconds 1
        }
        if ((Get-Service $ServiceName).Status -ne "Stopped" -and $svc.ProcessId) {
            Log "killing service pid $($svc.ProcessId), which would not stop"
            Stop-Process -Id $svc.ProcessId -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 2
        }
    }
    Start-Service $ServiceName
}

# -- Verify --------------------------------------------------------------
# The first request is what makes HttpPlatformHandler launch the process, so
# this loop is also what starts the server under IIS.
foreach ($i in 1..18) {
    $last = Invoke-PinnedRequest -Url $url -PinPath $pemPath -TimeoutSec 10
    if ($last.StatusCode -eq 200) {
        Log "restarted: $url answers"
        exit 0
    }
    Start-Sleep -Seconds 5
}
Fail "$url still not answering 90 seconds after the restart: $($last.Error)"
