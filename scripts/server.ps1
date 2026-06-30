param(
    [Parameter(Position = 0)]
    [ValidateSet("start", "restart", "stop", "status")]
    [string]$Action = "restart",
    [Alias("h")]
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent $PSScriptRoot
$PythonDir = Join-Path $RepoDir "agent-server-py"
$PidFile = Join-Path $RepoDir ".agent-demo.pid"
$LogDir = Join-Path $RepoDir "logs"
$LogFile = Join-Path $LogDir "server.log"
$ErrLogFile = Join-Path $LogDir "server.err.log"
$VenvPython = Join-Path $RepoDir ".venv\Scripts\python.exe"
$EnvFile = Join-Path $RepoDir ".env"

function Show-Usage {
    Write-Host @"
Usage: $(Split-Path -Leaf $PSCommandPath) {start|restart|stop|status}

  start    Start server if not already running
  restart  Stop then start server (reload code via pip install -e .)
  stop     Stop server on configured PORT
  status   Show running status
"@
}

function Get-EnvValue {
    param(
        [string]$Key,
        [string]$Default
    )

    if (-not (Test-Path $EnvFile)) {
        return $Default
    }

    $line = Get-Content $EnvFile |
        Where-Object { $_ -match "^\s*$([regex]::Escape($Key))=" } |
        Select-Object -Last 1

    if (-not $line) {
        return $Default
    }

    $value = ($line -split "=", 2)[1].Trim().Trim('"').Trim("'")
    if ($value) {
        return $value
    }

    return $Default
}

function Get-ListeningProcessIds {
    param([int]$Port)

    $pids = New-Object System.Collections.Generic.HashSet[int]
    $pattern = ":\s*$Port\s"

    try {
        $connections = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop
        foreach ($connection in $connections) {
            if ($connection.OwningProcess -gt 0) {
                [void]$pids.Add([int]$connection.OwningProcess)
            }
        }
        return @($pids)
    } catch {
        $netstat = netstat -ano | Select-String "LISTENING" | Select-String $pattern
        foreach ($line in $netstat) {
            $parts = ($line.ToString().Trim() -split "\s+") | Where-Object { $_ }
            if ($parts.Count -ge 1 -and $parts[-1] -match "^\d+$") {
                [void]$pids.Add([int]$parts[-1])
            }
        }
        return @($pids)
    }
}

function Test-ServerRunning {
    param([int]$Port)
    return (Get-ListeningProcessIds -Port $Port).Count -gt 0
}

function Stop-Server {
    param([int]$Port)

    $pids = Get-ListeningProcessIds -Port $Port
    if ($pids.Count -gt 0) {
        Write-Host "Stopping agent-demo on port ${Port}..."
        foreach ($procId in $pids) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
        Start-Sleep -Seconds 1
    }

    if (Test-Path $PidFile) {
        Remove-Item $PidFile -Force
    }
}

function Ensure-VirtualEnvironment {
    if (-not (Test-Path $VenvPython)) {
        Write-Error ".venv not found. Create it with: .\scripts\install.ps1"
        exit 1
    }
}

function Wait-ServerReady {
    param(
        [int]$Port,
        [int]$MaxAttempts = 60
    )

    for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
        try {
            Invoke-WebRequest `
                -Uri "http://127.0.0.1:${Port}/ui" `
                -UseBasicParsing `
                -TimeoutSec 2 | Out-Null
            return $true
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }

    return $false
}

function Show-RecentLogs {
    foreach ($path in @($LogFile, $ErrLogFile)) {
        if (-not (Test-Path $path)) {
            Write-Host "Log file not found: $path"
            continue
        }

        Write-Host "--- Last log lines ($path) ---"
        Get-Content $path -Tail 30 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
    }
}

function Start-Server {
    param(
        [string]$BindHost,
        [int]$Port
    )

    if (Test-ServerRunning -Port $Port) {
        Write-Host "agent-demo is already running on port ${Port}."
        Write-Host "Web UI: http://localhost:${Port}/ui"
        exit 0
    }

    Ensure-VirtualEnvironment
    & $VenvPython -m pip install -e $PythonDir -q
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install project in editable mode."
    }

    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

    Write-Host "Starting agent-demo on ${BindHost}:${Port}..."

    # Start uvicorn directly with venv python (avoid fragile cmd.exe quoting/redirection).
    $process = Start-Process `
        -FilePath $VenvPython `
        -ArgumentList @(
            "-m", "uvicorn", "agent_demo.main:app",
            "--host", $BindHost,
            "--port", "$Port"
        ) `
        -WorkingDirectory $PythonDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $LogFile `
        -RedirectStandardError $ErrLogFile `
        -PassThru

    $process.Id | Set-Content -Path $PidFile -Encoding ascii

    Start-Sleep -Milliseconds 300
    if ($process.HasExited) {
        Write-Host "Server process exited immediately (code $($process.ExitCode))."
        Show-RecentLogs
        exit 1
    }

    if (Wait-ServerReady -Port $Port) {
        Write-Host "Started: http://localhost:${Port}/ui"
        Write-Host "Logs: $LogFile (stdout), $ErrLogFile (stderr)"
        return
    }

    if (Test-ServerRunning -Port $Port) {
        Write-Host "Server is listening on port ${Port}, but /ui was slow to respond."
        Write-Host "Try: http://localhost:${Port}/ui"
        Write-Host "Logs: $LogFile (stdout), $ErrLogFile (stderr)"
        return
    }

    Write-Host "Server process started, but health check timed out."
    if ($process.HasExited) {
        Write-Host "Process exited (code $($process.ExitCode))."
    }
    Write-Host "Check logs: $LogFile and $ErrLogFile"
    Show-RecentLogs
}

function Show-Status {
    param([int]$Port)

    if (Test-ServerRunning -Port $Port) {
        Write-Host "Running on port ${Port}"
        Write-Host "Web UI: http://localhost:${Port}/ui"
        Write-Host "API:    http://localhost:${Port}/v1"
    } else {
        Write-Host "Not running (port ${Port})"
        exit 1
    }
}

if ($Help) {
    Show-Usage
    exit 0
}

$port = [int](Get-EnvValue -Key "PORT" -Default "8888")
$hostValue = Get-EnvValue -Key "HOST" -Default "0.0.0.0"

switch ($Action) {
    "start" {
        Start-Server -BindHost $hostValue -Port $port
    }
    "restart" {
        Stop-Server -Port $port
        Start-Server -BindHost $hostValue -Port $port
    }
    "stop" {
        Stop-Server -Port $port
        Write-Host "Stopped."
    }
    "status" {
        Show-Status -Port $port
    }
    default {
        Show-Usage
        exit 1
    }
}
