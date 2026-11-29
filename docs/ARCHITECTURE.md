# Architecture — InvoiceIQ (Founded on Ledgic)

This document preserves Ledgic's verified architecture (`services/core`, `apps/web`, `supabase`, `contracts`) and defines the simplest reliable deployment architecture for InvoiceIQ (Stage 0 Task 15). Why Ledgic departed from its original AWS/n8n handoff spec is recorded in [DECISIONS.md](DECISIONS.md); frozen contracts live in `contracts/`.

---

## 1. System Components

The PS-1 home page uses signed, server-to-server calls to Core for upload and read-only run history. Its history is scoped to synthetic uploads in the Northside demo organization. The operator console still uses Supabase sessions for corrections and financial decisions.

| Component | Where | Local Dev Runtime | Responsibility |
|---|---|---|---|
| **Web console** | `apps/web` (Next.js 16 App Router, React 19, TypeScript) | `pnpm dev` (`http://localhost:3000`) | Server Components read Supabase views with the **user's JWT** (RLS enforced). Server Actions invoke decision RPCs. Route handlers proxy SSE copilot, uploads, and search to Core. Browser never calls Core directly. |
| **Core service** | `services/core` (FastAPI, Python 3.12, `uv`) | `uvicorn` on `SelectorEventLoop` (`http://127.0.0.1:8000`) | Single process hosting REST API (`/v1/*`), durable orchestrator worker (`FOR UPDATE SKIP LOCKED` + `LISTEN/NOTIFY`), APScheduler jobs (leader-elected via advisory lock), AI gateway/agents/RAG, ERP adapter interface, and MCP server (`/mcp`). |
| **Database & Platform** | `supabase/migrations` (Postgres 17 + `pgvector`, `pg_trgm`, `pgcrypto`, `citext`) | `supabase start` in Docker (`:54321` API, `:54322` Postgres, `:54323` Studio) | Stores all state, RLS policies, `security_invoker` KPI/queue views, `security definer` decision RPCs, SHA-256 hash-chained `audit_log`, Auth (GoTrue), Storage (`documents` bucket), and Realtime publication. |
| **LLM provider** | `services/core/app/ai/gateway.py` | `LLM_MODE=fixture` ($0 default) or OpenAI (`gpt-4.1-mini`, `text-embedding-3-small` @ 512 dims) | Vision extraction, resolution notice drafting, and Ask Ledgic RAG copilot—strictly metered via atomic Postgres `llm_budget_reserve` / `llm_budget_settle` with deterministic $0 fallbacks. |
| **Corpus & KB** | `services/core/app/demo/corpus`, `tools/corpus` | In Core | Deterministic synthetic master data, PDF/dock-photo generators, markdown contracts/policies (`tools/corpus/kb/`), and recorded hero fixtures. |

### Inside Core (`services/core/app`)

| Package | Role |
|---|---|
| `main.py` | FastAPI app factory; lifespan opens `psycopg` async pool, starts MCP session manager, orchestrator worker, and scheduler. Mounts `/mcp` via `add_route` (no 307 redirect). |
| `api/` | `routes.py` (`/v1/documents/ingest`, `/v1/runs/{id}`, `/v1/runs/{id}/wake`, `/v1/copilot/ask`, `/v1/exceptions/{id}/draft`), `admin.py` (`/health`, `/v1/admin/*`), `auth.py` (JWT, HMAC v2, BYOK), `envelope.py`. |
| `orchestrator/` | `engine.py`, `worker.py` (3 claim loops + `LISTEN ledgic_runs`), `stages.py`, `transitions.py`, `routing.py`, `handlers/` (one module per stage), `drafts.py`. |
| `domain/` | Pure deterministic `Decimal` logic (no I/O): `tolerance`, `qty`, `gate`, `duplicates`, `fraud`, `pairing` (Hungarian), `gl_knn`, `vendor_resolve`, `match_engine`, `recommend`, `approval`, `money`, `templates`. |
| `ai/` | `gateway.py`, `extraction.py`, `resolution.py`, `copilot.py`, `tools.py`, `schemas.py`, `rag/` (`chunker`, `embed`, `index`, `retrieve`), `seed_kb.py`. See [AGENTS_RAG.md](AGENTS_RAG.md). |
| `mcp/` | `server.py` (8 tools, 2 resources, 2 prompts), `service.py`, `auth.py`, `http.py`, `stdio.py`, `tokens.py`. See [MCP.md](MCP.md). |
| `scheduler/` | APScheduler jobs (`replay_tick`, `sla_escalation`, `nightly`, `refresh_kpis`, `release_stale_llm`), leader-elected via `pg_try_advisory_lock(0x1ED61C)`. |
| `posting/` | `base.py` `ErpAdapter` protocol (`BillRequest` -> `PostingResult`) + `mock.py` deterministic QuickBooks / NetSuite sandbox adapters. |
| `repo/`, `db/` | SQL repositories (`runs`, `invoices`, `exceptions`, `journal`, `master`, `storage`) and async pool with `as_user()`. |
| `demo/` | `seed.py`, `corpus/`, `planner.py`, `replay.py`, `backfill.py`. |

---

## 2. Pipeline & Decision Flow

```
intake → extraction → review (optional park) → enrichment → screening (optional park) → match → approval (optional park) → posting → close
```

- **AI reads, deterministic code decides:** AI vision (`gpt-4.1-mini`) or planned local parsers produce structured fields + confidences. `domain/gate.py` (0.90 doc / 0.75 field floor + arithmetic check), `domain/duplicates.py`, `domain/fraud.py`, `domain/match_engine.py`, and `domain/recommend.py` compute all holds, variances, and pay/hold amounts in `Decimal`.
- **Database-enforced governance:** `rpc_confirm_fields` and `rpc_decide_exception` (`20261014000003_rpc.sql`) enforce role hierarchy (`viewer < ap_clerk < ap_manager < controller`), $5,000 manager limit, controller-only fraud release, segregation of duties, append-only hash-chained `audit_log` writes, and transactional `pg_notify('ledgic_runs', ...)` wakeup.
- **Money-figure guard:** Any LLM-drafted vendor notice or explanation (`ai/resolution.py`) is regex-scanned; if any dollar figure is absent from deterministic `DraftFacts.allowed_figures()`, the draft is rejected and replaced by a deterministic template.

---

## 3. Data Model Summary

DDL lives in `supabase/migrations/20261014000001_schema.sql` through `20261028000010_po_line_consumption.sql`:
- **Tenancy & RBAC:** `orgs`, `org_settings`, `tolerance_policies`, `profiles`, `memberships`.
- **Master & Procurement:** `entities`, `locations`, `vendors`, `vendor_aliases`, `items` (`vector(512)`), `gl_accounts`, `contracts`, `contract_prices`, `purchase_orders`, `po_lines`, `goods_receipts`, `grn_lines`.
- **Pipeline & Decisions:** `documents`, `invoices`, `invoice_fields` (versioned), `invoice_lines`, `duplicate_candidates`, `fraud_signals`, `match_results`, `match_line_results`, `pipeline_runs`, `pipeline_events`, `exceptions`, `recommendations`, `approvals`, `exception_drafts`, `dead_letters`, `erp_postings`.
- **AI, Access & Audit:** `kb_documents`, `kb_chunks` (`vector(512)` + `tsv`), `copilot_cache`, `llm_budget`, `llm_budget_reservations`, `cost_ledger`, `prompt_versions`, `eval_runs`, `mcp_tokens`, `rate_limits`, `audit_log` (`prev_hash`, `hash`).

---

## 4. Simplest Reliable Deployment Architecture (Task 15)

Evaluation of the four repositories and runtime requirements shows two clean deployment tiers—both preserving Ledgic's exact split without introducing unnecessary brokers (no Celery/Redis/n8n needed):

1. **Local & Single-Host Reproducible Stack (Recommended for PS-1 Evaluation & Development):**
   - **Database/Auth/Storage/Realtime:** Local Supabase stack via Docker (`supabase start`).
   - **Core API + Worker + Scheduler + MCP:** Single Python 3.12 FastAPI process (`services/core`), because Postgres `FOR UPDATE SKIP LOCKED`, `LISTEN/NOTIFY`, and `pg_try_advisory_lock` replace Redis/Celery/n8n with zero extra infrastructure.
   - **Web Console:** Next.js 16 Node server (`apps/web`).
   - *Why simplest & reliable:* Only 3 runtime units (Supabase Docker stack + 1 Core process + 1 Web server), full local reproducibility with $0 AI cost (`LLM_MODE=fixture`), and zero external cloud dependencies.

2. **Cloud Managed Free/Low-Cost Split (Upstream Ledgic Production Model):**
   - **Web:** Vercel (`apps/web`).
   - **Core:** Single always-on container (AWS Lightsail `services/core/Dockerfile`, 0.25 vCPU / 1 GB, scale=1, session-pooler Postgres connection for `LISTEN/NOTIFY` and advisory locks).
   - **Data Platform:** Managed Supabase (Postgres + pgvector + Auth + Storage + Realtime).
   - *Note:* Per `AGENTS.md`, no cloud deployment is executed without explicit authorization.

3. **Vercel Services submission deployment**
   - The repository root declares Next.js and a private FastAPI service. Next.js signs reviewer requests to Core across an internal binding.
   - Vercel opens database connections on demand. The selected run is advanced one stage per polling request through the existing lease, transaction, stage, and audit paths.
   - Supabase maintains database, Auth and private document storage state across deployments. See [DEPLOYMENT.md](../DEPLOYMENT.md).
