# HWIDO 프로젝트 정리 — 캐시·테스트 로그·중복 백업 (실행 중 ingest.log는 스킵될 수 있음)
$ErrorActionPreference = "SilentlyContinue"
$Root = Split-Path $PSScriptRoot -Parent
Set-Location $Root

Write-Host "[cleanup] __pycache__ / *.pyc ..."
Get-ChildItem -Recurse -Directory -Filter __pycache__ | Remove-Item -Recurse -Force
Get-ChildItem -Recurse -Include *.pyc,*.pyo -File | Remove-Item -Force

Write-Host "[cleanup] logs/_test_*.txt, v325_diag, zero_chunks ..."
Remove-Item "logs\_test_*.txt" -Force
@("logs\v325_diag.txt", "logs\zero_chunks.json") | ForEach-Object {
    if (Test-Path $_) { Remove-Item $_ -Force }
}
if (Test-Path "logs\pdf\ingest.log") {
    try { Remove-Item "logs\pdf\ingest.log" -Force; Write-Host "  ingest.log removed" }
    catch { Write-Host "  ingest.log locked (launcher running) — skip" }
}

if (Test-Path ".env.env.bak") { Remove-Item ".env.env.bak" -Force; Write-Host "[cleanup] .env.env.bak" }

$older = "backups\hwido_agi_memory_pre_p1_20260520_111053.db"
$newer = "backups\hwido_agi_memory_pre_p1_20260520_113955.db"
if ((Test-Path $older) -and (Test-Path $newer)) {
    Remove-Item $older -Force
    Write-Host "[cleanup] duplicate DB backup (kept 113955)"
}

Write-Host "[cleanup] done."
