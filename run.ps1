# Crea el venv si falta, instala dependencias y levanta la app en 127.0.0.1:8642
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -q -r requirements-dev.txt
if (-not (Test-Path ".env")) { Copy-Item .env.example .env; Write-Host "Se creó .env: completá MOODLE_TOKEN y reiniciá."; }
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8642
