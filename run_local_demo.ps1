<#
Local convenience only: no install, model download, indexing or Ollama startup.
Usage: .\run_local_demo.ps1 [-Diagnostics] [-CheckOnly] [-OfflineCheck]
#>
[CmdletBinding()]
param(
    [switch]$Diagnostics,
    [switch]$CheckOnly,
    [switch]$OfflineCheck,
    [string]$Python = (Join-Path $PSScriptRoot '.venv\Scripts\python.exe')
)

$ErrorActionPreference = 'Stop'
if ($OfflineCheck -and -not $CheckOnly) {
    throw '-OfflineCheck harus digunakan bersama -CheckOnly.'
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw 'Python venv tidak ditemukan. Buat .venv dan install requirements lebih dahulu, atau berikan -Python dengan path interpreter yang sudah disiapkan.'
}
if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot '.env') -PathType Leaf)) {
    throw 'File .env belum ada. Salin .env.example ke .env, lalu tinjau konfigurasi lokal.'
}

$oldDiagnostics = [Environment]::GetEnvironmentVariable('ENABLE_DIAGNOSTICS', 'Process')
Push-Location -LiteralPath $PSScriptRoot
try {
    # Explicit local opt-in; do not inherit diagnostics=true accidentally.
    $env:ENABLE_DIAGNOSTICS = if ($Diagnostics) { 'true' } else { 'false' }
    $probeArgs = @('diagnostics/local_demo_preflight_17f_e.py')
    if ($OfflineCheck) { $probeArgs += '--offline' }
    & $Python @probeArgs
    if ($LASTEXITCODE -ne 0) { throw 'Preflight gagal. Perbaiki pesan di atas sebelum menjalankan demo.' }
    if ($CheckOnly) { return }
    Write-Host 'Buka http://127.0.0.1:8000 | Ctrl+C untuk menghentikan FastAPI.'
    Write-Host 'Ollama dikelola terpisah; script ini tidak menyalakan atau menghentikannya.'
    & $Python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
    if ($LASTEXITCODE -ne 0) { throw 'FastAPI berhenti dengan error. Tinjau log lokal yang aman.' }
}
finally {
    [Environment]::SetEnvironmentVariable('ENABLE_DIAGNOSTICS', $oldDiagnostics, 'Process')
    Pop-Location
}
