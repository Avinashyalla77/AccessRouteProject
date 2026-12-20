#!/usr/bin/env pwsh
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== AccessRoute Phase-2 One-Command Setup (Windows) ===" -ForegroundColor Cyan

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env from .env.example" -ForegroundColor Yellow
}

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) {
    throw "Python 3.10+ is required on PATH."
}

Write-Host "Checking Python dependencies..." -ForegroundColor Cyan
python -m pip install --quiet -r requirements.txt

Write-Host "Running R2/NFR A* Performance Benchmark..." -ForegroundColor Cyan
python perf_benchmark.py

Write-Host "Starting AccessRoute Server on http://localhost:8080/user.html ..." -ForegroundColor Green
python server.py
