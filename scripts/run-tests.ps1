# Single command to run ALL test suites natively (isolated per service package)
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"

Write-Host "`n=== 1/3 Mock HCM API Tests ===" -ForegroundColor Cyan
& $py -m pytest (Join-Path $root "mock-hcm-api\tests")
$c1 = $LASTEXITCODE

Write-Host "`n=== 2/3 Integration Service Tests (Real Oracle Adapter + OIC Orchestration) ===" -ForegroundColor Cyan
& $py -m pytest (Join-Path $root "integration-service\tests")
$c2 = $LASTEXITCODE

Write-Host "`n=== 3/4 MCP Server Tests (FastMCP + Semantic Mapping + Dual Mode) ===" -ForegroundColor Cyan
& $py -m pytest (Join-Path $root "mcp-server\tests")
$c3 = $LASTEXITCODE

Write-Host "`n=== 4/4 AgentFabric Core Tests ===" -ForegroundColor Cyan
$env:PYTHONPATH = $root
& $py -m pytest (Join-Path $root "agentfabric\tests")
$c4 = $LASTEXITCODE

if ($c1 -ne 0 -or $c2 -ne 0 -or $c3 -ne 0 -or $c4 -ne 0) {
    Write-Host "`nOne or more test suites failed (exit codes: $c1, $c2, $c3, $c4)." -ForegroundColor Red
    exit 1
}
Write-Host "`nAll 4 test suites PASSED!" -ForegroundColor Green
