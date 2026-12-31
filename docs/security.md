# Security Model & OAuth 2.0 Architecture

## 1. Two Distinct Security Boundaries
```
[AI Agent / MCP Client]
        │  Boundary 1: Caller Bearer JWT (AuthN) + RBAC (AuthZ)
        ▼
[MCP Server → Integration Service / OIC]
        │  Boundary 2: OAuth 2.0 (JWT User Assertion / Client Credentials)
        ▼
[Oracle Fusion Cloud HCM]
```

**Critical Rule:** Never trust an `employee_id` / `personNumber` supplied by an AI model alone. The integration service enforces server-side authorization against the **authenticated caller token**.

## 2. Authentication (AuthN) vs. Authorization (AuthZ)
- **Authentication:** *Who are you?* Verifies JWT signature, issuer, audience, and expiration (`exp`). Failures return **401 Unauthorized**.
- **Authorization:** *What are you allowed to access?* Checks role (`employee` / `manager` / `admin`), scopes (`hcm.read`, `hcm.absence.write`), and target `personNumber`. Failures return **403 Forbidden** (and HCM is never called!).

| Persona | PersonNumber | Role | Access Rule |
| --- | --- | --- | --- |
| Aarav Sharma | `100100` | `employee` | Self only (`100100`) |
| Priya Nair | `100010` | `manager` | Self + direct reports (`100100..100104`) |
| Meera Kulkarni | `100001` | `admin` | Global access across workers |

## 3. OAuth 2.0 Modes Supported for Oracle Fusion (`HCM_MODE=oracle`)
1. **`oauth_jwt_assertion` (Recommended Production Pattern):** RS256 signed JWT assertion (`urn:ietf:params:oauth:grant-type:jwt-bearer`) exchanged at Oracle IAM/IDCS `/oauth2/v1/token`. Private key path loaded from `ORACLE_OAUTH_PRIVATE_KEY_PATH` (never committed!).
2. **`oauth_client_credentials`:** Standard confidential-client grant with automatic in-memory caching and 60s pre-expiry refresh.
3. **`basic`:** Supported solely for initial non-prod connectivity diagnostics (emits warning log).

## 4. Secret & PII Handling
- All secrets loaded via `.env` (gitignored); only placeholders live in `.env.example`.
- Structured logger redacts `authorization`, `access_token`, `client_secret`, `password`, `private_key`, `dateOfBirth`.
- `DateOfBirth` and raw document binaries are excluded from MCP semantic tool outputs.
