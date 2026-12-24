
# ============================================================
# HR/IT Helpdesk Agent - Local Development Launcher
# Starts FastAPI + React/Vite and monitors their readiness.
# PostgreSQL must already be running.
# ============================================================

$ErrorActionPreference = "Stop"

$ProjectRoot = $PSScriptRoot
$BackendDir = Join-Path $ProjectRoot "backend"
$FrontendDir = Join-Path $ProjectRoot "frontend"

$Python = Join-Path $BackendDir ".venv\Scripts\python.exe"
$ViteCli = Join-Path $FrontendDir "node_modules\vite\bin\vite.js"

$BackendUrl = "http://127.0.0.1:8000"
$FrontendUrl = "http://127.0.0.1:5173"
$DatabaseHealthUrl = "$BackendUrl/api/v1/health/database"

$LogDir = Join-Path $ProjectRoot ".dev-logs"
$BackendOut = Join-Path $LogDir "backend.log"
$BackendErr = Join-Path $LogDir "backend-error.log"
$FrontendOut = Join-Path $LogDir "frontend.log"
$FrontendErr = Join-Path $LogDir "frontend-error.log"

$StartedProcesses = @()

function Test-Port {
    param([int]$Port)

    $Connection = Get-NetTCPConnection `
        -State Listen `
        -LocalPort $Port `
        -ErrorAction SilentlyContinue |
        Select-Object -First 1

    return ($null -ne $Connection)
}

function Wait-ForHttp {
    param(
        [string]$Url,
        [System.Diagnostics.Process]$Process,
        [string]$ServiceName,
        [int]$TimeoutSeconds = 60
    )

    $Timer = [System.Diagnostics.Stopwatch]::StartNew()

    while ($Timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
        $Process.Refresh()

        if ($Process.HasExited) {
            throw "$ServiceName exited unexpectedly. Check .dev-logs."
        }

        try {
            $Response = Invoke-WebRequest `
                -Uri $Url `
                -TimeoutSec 3 `
                -UseBasicParsing

            if ($Response.StatusCode -eq 200) {
                Write-Host "[READY] $ServiceName" -ForegroundColor Green
                return
            }
        }
        catch {
            Start-Sleep -Seconds 2
        }
    }

    throw "$ServiceName did not become ready within $TimeoutSeconds seconds."
}

function Stop-StartedProcesses {
    Write-Host "`nStopping services started by this script..." -ForegroundColor Yellow

    foreach ($Process in $StartedProcesses) {
        try {
            $Process.Refresh()

            if (-not $Process.HasExited) {
                # Stop this process and its child processes only.
                & taskkill.exe /PID $Process.Id /T /F 2>$null | Out-Null
            }
        }
        catch {
            Write-Warning "Could not stop process $($Process.Id)."
        }
    }

    Write-Host "Development services stopped." -ForegroundColor Green
}

try {
    Write-Host "`nHR/IT HELPDESK AGENT - DEVELOPMENT STARTUP" -ForegroundColor Cyan
    Write-Host "Project: $ProjectRoot`n"

    # 1. Validate project files.
    if (-not (Test-Path $Python)) {
        throw "Backend virtual environment not found: $Python"
    }

    if (-not (Test-Path $ViteCli)) {
        throw "Vite installation not found. Check frontend/node_modules."
    }

    $NodeCommand = Get-Command node.exe -ErrorAction Stop
    $Node = $NodeCommand.Source

    # 2. Check PostgreSQL.
    Write-Host "[CHECK] PostgreSQL..."

    if (-not (Test-NetConnection 127.0.0.1 -Port 5432 -InformationLevel Quiet)) {
        throw "PostgreSQL is unavailable on port 5432. Start PostgreSQL first."
    }

    Write-Host "[READY] PostgreSQL TCP connection" -ForegroundColor Green

    # 3. Refuse to take over occupied application ports.
    foreach ($Port in @(8000, 5173)) {
        if (Test-Port -Port $Port) {
            throw "Port $Port is already occupied. Stop the existing service or identify its owner before retrying."
        }
    }

    # 4. Prepare logs.
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null

    # 5. Start FastAPI.
    Write-Host "`n[STARTING] FastAPI backend..."

    $BackendArgs = "-m uvicorn app.main:app --app-dir `"$BackendDir`" --host 127.0.0.1 --port 8000"

    $BackendProcess = Start-Process `
        -FilePath $Python `
        -ArgumentList $BackendArgs `
        -WorkingDirectory $ProjectRoot `
        -RedirectStandardOutput $BackendOut `
        -RedirectStandardError $BackendErr `
        -WindowStyle Hidden `
        -PassThru

    $StartedProcesses += $BackendProcess

    Wait-ForHttp `
        -Url $DatabaseHealthUrl `
        -Process $BackendProcess `
        -ServiceName "FastAPI + PostgreSQL readiness"

    # 6. Start React/Vite.
    Write-Host "`n[STARTING] React frontend..."

    $FrontendArgs = "`"$ViteCli`" --host 127.0.0.1 --port 5173 --strictPort"

    $FrontendProcess = Start-Process `
        -FilePath $Node `
        -ArgumentList $FrontendArgs `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardOutput $FrontendOut `
        -RedirectStandardError $FrontendErr `
        -WindowStyle Hidden `
        -PassThru

    $StartedProcesses += $FrontendProcess

    Wait-ForHttp `
        -Url $FrontendUrl `
        -Process $FrontendProcess `
        -ServiceName "React/Vite frontend"

    # 7. Display service information.
    Write-Host "`n============================================" -ForegroundColor Cyan
    Write-Host " ALL SERVICES ARE RUNNING" -ForegroundColor Green
    Write-Host "============================================"
    Write-Host "Frontend : $FrontendUrl"
    Write-Host "Backend  : $BackendUrl"
    Write-Host "API Docs : $BackendUrl/docs"
    Write-Host "Health   : $BackendUrl/api/v1/health/"
    Write-Host "Database : $DatabaseHealthUrl"
    Write-Host "============================================"
    Write-Host "Press Ctrl+C to stop the services." -ForegroundColor Yellow
    Write-Host "Logs: $LogDir`n"

    # 8. Keep launcher alive and monitor both processes.
    while ($true) {
        Start-Sleep -Seconds 2

        foreach ($Process in $StartedProcesses) {
            $Process.Refresh()

            if ($Process.HasExited) {
                throw "A development service exited. Check its log file."
            }
        }
    }
}
catch {
    Write-Host "`n[ERROR] $($_.Exception.Message)" -ForegroundColor Red
}
finally {
    Stop-StartedProcesses
}
