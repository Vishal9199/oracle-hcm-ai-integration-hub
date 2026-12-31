# Deployment Guide (Native Python — No Docker Required)

## Prerequisites
- Python **3.12+** (tested on **Python 3.14.4** on Windows)
- `git`
- Optional: Postman Desktop (or Node.js + `npx newman`)
- Optional (for live modes): Oracle Fusion Cloud HCM pod + OAuth 2.0 credentials, and/or Oracle Integration Cloud Gen 3 instance

## 1. Local Setup
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r mock-hcm-api\requirements.txt -r integration-service\requirements.txt -r mcp-server\requirements.txt
Copy-Item .env.example .env
```
Update `APP_JWT_SECRET` in `.env` with a strong random secret:
```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 2. Run Modes
### Mode A — Fully Offline Dev/SIT (Default)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1 -HcmMode mock -OrchestrationMode local
```
Services started:
- `mock-hcm-api`: `http://127.0.0.1:8001` (`/health`, `/docs`)
- `integration-service`: `http://127.0.0.1:8002` (`/health`, `/docs`, `/openapi.json`)
- `mcp-server`: `http://127.0.0.1:8003` (`/health`, `/tools`, **`/mcp`**)

### Mode B — Live Oracle Fusion HCM + Local Orchestration
Set in `.env`: `HCM_MODE=oracle`, `ORCHESTRATION_MODE=local`, plus `ORACLE_HCM_BASE_URL`, `ORACLE_AUTH_MODE`, and OAuth settings. Validate endpoints first:
```powershell
.\.venv\Scripts\python.exe scripts\validate-oracle-endpoints.py
powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1 -HcmMode oracle -OrchestrationMode local
```

### Mode C — Live Oracle Integration Cloud (OIC) + Live Oracle Fusion HCM
Set in `.env`: `ORCHESTRATION_MODE=oic` plus `OIC_BASE_URL` and OIC OAuth settings. Only `mcp-server` needs to run:
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-local.ps1 -OrchestrationMode oic
```

### Running MCP Server in `stdio` Mode (Claude Desktop / Cursor)
```powershell
cd mcp-server
..\.venv\Scripts\python.exe -m app.server --stdio
```

## 3. Running All Tests
```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-tests.ps1
```
