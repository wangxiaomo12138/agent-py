param(
    [switch]$NoBrowser,
    [switch]$Start,
    [Alias("h")]
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$ScriptsDir = $PSScriptRoot
$RepoDir = Split-Path -Parent $PSScriptRoot
$PythonDir = Join-Path $RepoDir "agent-server-py"
$VenvDir = Join-Path $RepoDir ".venv"
$EnvFile = Join-Path $RepoDir ".env"
$EnvExample = Join-Path $RepoDir ".env.example"
$McpConfig = Join-Path $PythonDir "mcp_servers.json"
$McpExample = Join-Path $PythonDir "mcp_servers.json.example"
$LogDir = Join-Path $RepoDir "logs"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

function Show-Usage {
    Write-Host @"
Usage: $(Split-Path -Leaf $PSCommandPath) [options]

One-click setup for agent-demo.

Options:
  -NoBrowser   Skip Playwright Chromium install
  -Start       Start server after installation
  -Help        Show this help

Examples:
  .\scripts\install.ps1
  .\scripts\install.ps1 -Start
  .\scripts\install.ps1 -NoBrowser
  scripts\install.bat
"@
}

function Write-Log {
    param([string]$Message)
    Write-Host "==> $Message"
}

function Stop-WithError {
    param([string]$Message)
    Write-Error $Message
    exit 1
}

function Find-PythonCommand {
    $candidates = @(
        @{ Command = "py"; Args = @("-3") },
        @{ Command = "python"; Args = @() },
        @{ Command = "python3"; Args = @() }
    )

    foreach ($candidate in $candidates) {
        $command = Get-Command $candidate.Command -ErrorAction SilentlyContinue
        if (-not $command) {
            continue
        }

        $versionOutput = & $candidate.Command @($candidate.Args + @(
            "-c",
            "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
        )) 2>$null

        if ($LASTEXITCODE -ne 0 -or -not $versionOutput) {
            continue
        }

        $parts = $versionOutput.Trim() -split "\."
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 11)) {
            Stop-WithError "Python 3.11+ is required (found $($versionOutput.Trim()))."
        }

        return @{
            Command = $candidate.Command
            Args = $candidate.Args
        }
    }

    Stop-WithError "Python 3.11+ is required but not found."
}

function Invoke-Python {
    param(
        [hashtable]$Python,
        [string[]]$ScriptArgs
    )
    & $Python.Command @($Python.Args + $ScriptArgs)
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed: $($Python.Command) $($Python.Args -join ' ') $($ScriptArgs -join ' ')"
    }
}

function Ensure-Layout {
    New-Item -ItemType Directory -Force -Path $LogDir, (Join-Path $RepoDir "skills") | Out-Null
    if (-not (Test-Path (Join-Path $RepoDir "skills"))) {
        Stop-WithError "Skills directory missing: $(Join-Path $RepoDir 'skills')"
    }
}

function New-VirtualEnvironment {
    param([hashtable]$Python)

    if (Test-Path $VenvDir) {
        Write-Log "Virtual environment already exists: $VenvDir"
    } else {
        Write-Log "Creating virtual environment at $VenvDir ..."
        Invoke-Python $Python @("-m", "venv", $VenvDir)
    }

    & $VenvPython -m pip install --upgrade pip setuptools wheel -q
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to upgrade pip in virtual environment."
    }
}

function Install-Dependencies {
    $requirements = Join-Path $PythonDir "requirements.txt"
    Write-Log "Installing Python dependencies..."
    if (Test-Path $requirements) {
        & $VenvPython -m pip install -r $requirements -q
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to install requirements."
        }
    }

    Write-Log "Installing project (editable)..."
    & $VenvPython -m pip install -e $PythonDir -q
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install project."
    }
}

function Install-PlaywrightBrowser {
    if ($NoBrowser) {
        Write-Log "Skipping Playwright browser install (-NoBrowser)"
        return
    }

    Write-Log "Installing Playwright Chromium (browser tools)..."
    & $VenvPython -m playwright install chromium
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install Playwright Chromium."
    }
}

function Initialize-ConfigFiles {
    if (-not (Test-Path $EnvFile)) {
        if (Test-Path $EnvExample) {
            Copy-Item $EnvExample $EnvFile
            Write-Log "Created $EnvFile from .env.example"
        } else {
            Stop-WithError "Missing $EnvFile and $EnvExample"
        }
    } else {
        Write-Log "Using existing $EnvFile"
    }

    if (-not (Test-Path $McpConfig) -and (Test-Path $McpExample)) {
        Copy-Item $McpExample $McpConfig
        Write-Log "Created $McpConfig from mcp_servers.json.example"
    }
}

function Test-Installation {
    Write-Log "Verifying installation..."
    & $VenvPython -c "import agent_demo; print('agent_demo import OK')"
    if ($LASTEXITCODE -ne 0) {
        throw "agent_demo import failed."
    }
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

function Show-NextSteps {
    $port = Get-EnvValue -Key "PORT" -Default "8888"

    Write-Host @"

Installation complete.

Directory layout:
  Repo root:   $RepoDir
  Python app:  $PythonDir
  Config:      $EnvFile
  Skills:      $(Join-Path $RepoDir 'skills')\
  Logs:        $LogDir\

Next steps:
  1. Edit configuration:
       $EnvFile
     At minimum, set OPENAI_API_KEY and OPENAI_BASE_URL.

  2. Start the server:
       .\scripts\server.ps1 start
       scripts\server.bat start

  3. Open Web UI:
       http://localhost:${port}/ui

  4. API endpoint:
       http://localhost:${port}/v1

Useful commands:
  .\scripts\server.ps1 status
  .\scripts\server.ps1 restart
  .\scripts\server.ps1 stop

"@
}

if ($Help) {
    Show-Usage
    exit 0
}

Write-Log "Repo root:   $RepoDir"
Write-Log "Python app:  $PythonDir"

$python = Find-PythonCommand
Ensure-Layout
New-VirtualEnvironment -Python $python
Install-Dependencies
Install-PlaywrightBrowser
Initialize-ConfigFiles
Test-Installation
Show-NextSteps

if ($Start) {
    Write-Log "Starting server..."
    & (Join-Path $ScriptsDir "server.ps1") start
}
