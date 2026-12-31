# AgentFabric — Product Strategy & Commercialization

**Category:** **Enterprise AI Action Gateway** (*Governed execution infrastructure for AI agents*)  
**Tagline:** *"Connect. Govern. Approve. Execute. Audit."*  
**Not:** "Another enterprise chatbot."

---

## 1. Problem
Enterprises want AI agents and copilots to take real actions inside Oracle Fusion HCM, ServiceNow, Salesforce, and ERP systems — but CIOs, CISOs, and HR/IT leaders block deployment because:
- Raw ERP/ITSM APIs are unsafe to expose directly to LLMs.
- Hallucinated or injected tool calls can trigger duplicate writes, data leaks, or cross-employee access.
- Enterprises lack approval workflows, transaction journals, reconciliation, and tamper-evident audit trails for AI actions.

## 2. Ideal Customer Profile (ICP) & Buyers
- **ICP:** Mid-market and enterprise organizations (1,000–50,000+ employees) running **Oracle Fusion Cloud HCM**, **Oracle Integration Cloud (OIC)**, or **ServiceNow** planning governed AI automation.
- **Economic Buyer:** CIO, VP of Enterprise Integrations, VP of IT/Digital Workplace.
- **Technical Champions:** Enterprise Architects, Oracle Integration Leads, AI Platform Engineers, CISO/IAM Teams.

## 3. Core Product Value & Differentiation
| Capability | Typical Chatbot / Raw MCP Wrapper | **AgentFabric** |
| --- | --- | --- |
| Write safety | Relies on LLM prompt instructions | Deterministic **Policy + Risk + Approval** engines (non-bypassable) |
| Uncertain timeouts | Blind retry → duplicates | Generalized **Reconciliation Engine** + Transaction Journal |
| Multi-system | Custom glue per vendor | **Universal Connector SDK** + Canonical Semantic Layer |
| API onboarding | Hand-coded tools | **API-to-Agent Compiler** (`DRAFT → REVIEW → APPROVED → PUBLISHED`) |
| Audit & security | Plain app logs | **SHA-256 hash-chained Audit Trail** + built-in **AI Red-Team suite** |
| Model lock-in | Hardcoded single vendor | Model-agnostic runtime (Deterministic / OpenAI / Anthropic / Local) |

## 4. MVP & Pricing Hypotheses
- **MVP:** AgentFabric Control Plane + MCP Gateway + Oracle HCM connector (+ OIC Gen 3 backend) + ServiceNow connector + Policy/Risk/Approval/Journal/Audit + FDE Console + Red-Team suite.
- **Pricing Hypotheses:**
  - *Design Partner Pilot:* \$15k–\$25k fixed (4-week FDE-led read-only → pilot deployment).
  - *Platform SaaS / Annual License:* \$60k–\$150k/year (tiered by connected systems & governed action volume).
  - *Enterprise Dedicated / VPC:* \$180k+/year with SSO, SLA, custom connectors, and audit exports.

## 5. Implementation Services & Expansion Strategy
- **Land:** FDE-led **Oracle Fusion HCM** or **ServiceNow** safe self-service (leave, profile, incident tickets) in **4 weeks** ([fde-deployment-playbook.md](fde-deployment-playbook.md)).
- **Expand:** Cross-system workflows (onboarding, offboarding, procurement), **Salesforce** / **Workday** / **SAP SuccessFactors** connectors, ML-based risk scoring, and automated compliance packs (SOC 2 / ISO 27001 / GDPR).
