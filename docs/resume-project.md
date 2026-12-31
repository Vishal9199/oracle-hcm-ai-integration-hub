# Resume & LinkedIn Project Descriptions (Honest & Interview-Safe)

> Clearly distinguishes locally implemented reference components from live Oracle Fusion / OIC production environments.

## 1. Resume Bullet Version
- **Oracle HCM AI Integration Hub** *(Python, FastAPI, Official MCP SDK, OAuth 2.0, Postman)* — Architected a dual-mode enterprise integration reference implementation connecting AI agents via **MCP (FastMCP, Streamable HTTP & stdio)** to an **OIC-style orchestration layer** and a **production-ready Oracle Fusion HCM REST adapter** (`HCM_MODE=oracle|mock`, `ORCHESTRATION_MODE=local|oic`), implementing date-effective lookups (`Effective-Of`), semantic field mapping, two-step leave confirmation, `Idempotency-Key` duplicate prevention, `429`/`503` backoff retry, `POST` timeout reconciliation, RBAC (`401` vs `403`), structured JSON logging, 18 automated pytest tests, 22 SIT cases, OIC Lookup CSVs, and a 10-folder Postman collection.

## 2. LinkedIn Project Description
Built **Oracle HCM AI Integration Hub**, an interview-ready enterprise reference architecture demonstrating how AI agents should safely integrate with Oracle Fusion Cloud HCM using **Model Context Protocol (MCP)** and **Oracle Integration Cloud (OIC)** orchestration patterns.

Key capabilities implemented:
- Official **MCP Python SDK (`FastMCP`)** exposing 7 fine-grained business tools with semantic field mapping (`PersonNumber` → `employee_id`).
- Dual-mode **Oracle Fusion HCM REST adapter** supporting OAuth 2.0 (`client_credentials` & RS256 JWT User Assertion), `REST-Framework-Version: 4`, `Effective-Of` date-effective queries, `onlyData=true`, and RFC-7807 `o:errorDetails` parsing.
- Dual-mode orchestration supporting either a local Python OIC-style reference service or live OIC Gen 3 REST Triggers (`ORCHESTRATION_MODE=oic`), backed by OIC Lookup CSVs and deployment blueprints.
- Enterprise resilience & security: AuthN vs AuthZ (`employee`/`manager`/`admin`), confirmation gate for write actions, `Idempotency-Key` + `POST` timeout reconciliation, multi-page pagination over 120 records, correlation ID propagation, and fault-injection testing.
- *Note:* Validated end-to-end locally against a behaviorally representative offline Fusion HCM mock; ready for live pod verification via `/describe` script without Docker.

## 3. 60-Second Interview Explanation
> "I wanted to show how an AI agent integrates with Oracle Fusion HCM safely—not by calling HCM directly from an LLM, and not by building a toy CRUD app. I built **Oracle HCM AI Integration Hub** with three cleanly separated layers: an official **MCP server** using `FastMCP` that exposes 7 business-oriented tools and maps Fusion terminology to AI-friendly semantic fields; an **OIC-style orchestration layer** that handles authorization, validation, date-effective queries, `Idempotency-Key`, controlled `429`/`503` retries, and `POST` timeout reconciliation; and a **real Oracle Fusion HCM REST client** supporting OAuth 2.0 JWT User Assertion and `Effective-Of` headers. Because I didn't have a live Fusion or OIC pod for local demos, I created an isolated offline mock for testing and documented the exact translation to OIC Gen 3—plus added config switches so the same MCP server can point straight at live OIC triggers and a live Fusion pod."
