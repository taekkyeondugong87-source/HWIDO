# Jules OAuth login with stdin automation (run in a normal PowerShell window).
# Usage:
#   .\scripts\jules_login_automated.ps1
#   .\scripts\jules_login_automated.ps1 -AuthCode 'paste-code-here'
param(
    [string]$AuthCode = ''
)

$ErrorActionPreference = 'Stop'
$jules = Join-Path $env:APPDATA 'npm\bin\jules.exe'
if (-not (Test-Path $jules)) {
    throw "jules.exe not found at $jules"
}

Write-Host "Starting: $jules login --no-launch-browser" -ForegroundColor Cyan
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName = $jules
$psi.Arguments = 'login --no-launch-browser'
$psi.RedirectStandardInput = $true
$psi.RedirectStandardOutput = $true
$psi.RedirectStandardError = $true
$psi.UseShellExecute = $false
$psi.CreateNoWindow = $true

$p = [System.Diagnostics.Process]::Start($psi)
$deadline = (Get-Date).AddMinutes(5)
$readyForCode = $false
$codeSent = $false

while ((Get-Date) -lt $deadline -and -not $p.HasExited -and -not $codeSent) {
    $hadOutput = $false
    foreach ($reader in @($p.StandardOutput, $p.StandardError)) {
        while ($reader.Peek() -ge 0) {
            $hadOutput = $true
            $line = $reader.ReadLine()
            if ($line) { Write-Host $line }
            if ($line -match 'oauth2/auth\?') { $readyForCode = $true }
            if ($line -match 'Paste the authorization code') { $readyForCode = $true }
        }
    }
    if ($readyForCode) {
        if (-not $AuthCode) {
            $codeFile = Join-Path (Split-Path $PSScriptRoot -Parent) 'logs\jules_auth_code.txt'
            Write-Host ''
            Write-Host '>>> Paste authorization code below (must match the URL above) <<<' -ForegroundColor Yellow
            Write-Host "    Or save code to: $codeFile" -ForegroundColor DarkYellow
            $pollUntil = (Get-Date).AddMinutes(5)
            while ((Get-Date) -lt $pollUntil -and -not $AuthCode) {
                if (Test-Path $codeFile) {
                    $AuthCode = (Get-Content -LiteralPath $codeFile -Raw).Trim()
                    Remove-Item -LiteralPath $codeFile -Force -ErrorAction SilentlyContinue
                    Write-Host 'Read code from logs\jules_auth_code.txt' -ForegroundColor Green
                    break
                }
                Start-Sleep -Milliseconds 400
            }
            if (-not $AuthCode) {
                $AuthCode = Read-Host 'Paste authorization code'
            }
        }
        Start-Sleep -Milliseconds 400
        $p.StandardInput.WriteLine($AuthCode.Trim())
        $p.StandardInput.Flush()
        $codeSent = $true
        break
    }
    if (-not $hadOutput) { Start-Sleep -Milliseconds 150 }
}

if (-not $codeSent) {
    throw 'Timed out waiting for Jules OAuth URL (login prompt).'
}

$drainDeadline = (Get-Date).AddMinutes(2)
$loginError = $null
while ((Get-Date) -lt $drainDeadline -and -not $p.HasExited) {
    foreach ($reader in @($p.StandardOutput, $p.StandardError)) {
        while ($reader.Peek() -ge 0) {
            $line = $reader.ReadLine()
            if ($line) {
                if ($reader -eq $p.StandardError) {
                    Write-Host $line -ForegroundColor Red
                } else {
                    Write-Host $line
                }
                if ($line -match 'failed to login|invalid_grant|Invalid code verifier') {
                    $loginError = $line
                }
            }
        }
    }
    if ($loginError) { break }
    Start-Sleep -Milliseconds 100
}
if (-not $p.HasExited) {
    $p.Kill()
    $p.WaitForExit(5000)
}

if ($loginError) {
    throw "jules login failed: $loginError"
}

Write-Host 'Verifying login...' -ForegroundColor Cyan
$verify = & $jules remote list --repo 2>&1
$verify | ForEach-Object { Write-Host $_ }
if ($LASTEXITCODE -ne 0) {
    $exitNote = if ($p.ExitCode) { " (jules exit $($p.ExitCode))" } else { '' }
    throw "jules login verification failed$exitNote"
}
Write-Host 'Jules login complete.' -ForegroundColor Green
