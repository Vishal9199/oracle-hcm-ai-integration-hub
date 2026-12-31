# Native Windows launcher (NO Docker required)
# Starts mock-hcm-api (:8001, only if HCM_MODE=mock), integration-service (:8002, only if ORCHESTRATION_MODE=local), and mcp-server (:8003)
param(
    [ValidateSet("mock", "oracle")]
    [string]$HcmMode = "mock",
    [ValidateSet("local", "oic")]
    [string]$OrchestrationMode = "local",
    [switch]$WithUi
)

$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
$env:HCM_MODE = $HcmMode
$env:ORCHESTRATION_MODE = $OrchestrationMode

if (-not (Test-Path (Join-Path $root ".env"))) {
    Copy-Item (Join-Path $root ".env.example") (Join-Path $root ".env")
    Write-Host "Created .env from .env.example (edit it for live Oracle / OIC credentials)." -ForegroundColor Yellow
}

if ($HcmMode -eq "mock") {
    & $py (Join-Path $root "scripts\seed-data.py")
    Start-Process -FilePath $py -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8001" -WorkingDirectory (Join-Path $root "mock-hcm-api")
    Write-Host "Started mock-hcm-api on http://127.0.0.1:8001" -ForegroundColor Green
}

if ($OrchestrationMode -eq "local") {
    Start-Process -FilePath $py -ArgumentList "-m uvicorn app.main:app --host 127.0.0.1 --port 8002" -WorkingDirectory (Join-Path $root "integration-service")
    Write-Host "Started integration-service on http://127.0.0.1:8002 (HCM_MODE=$HcmMode)" -ForegroundColor Green
}

Start-Process -FilePath $py -ArgumentList "-m app.server" -WorkingDirectory (Join-Path $root "mcp-server")
Write-Host "Started mcp-server on http://127.0.0.1:8003 (ORCHESTRATION_MODE=$OrchestrationMode, MCP endpoint: /mcp)" -ForegroundColor Green

if ($WithUi) {
    Start-Process -FilePath $py -ArgumentList "demo-ui\app.py" -WorkingDirectory $root
    Write-Host "Started Web Demo UI on http://127.0.0.1:8004" -ForegroundColor Cyan
}
