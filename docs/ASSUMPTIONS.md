# Assumptions — InvoiceIQ (Stage 0)

This document records verified operating assumptions, environment constraints, and scope boundaries established during Stage 0. Update this file whenever an assumption changes or is validated/invalidated in later stages.

---

## 1. Platform & Foundation Assumptions

1. **Ledgic as Primary Base:** Ledgic (`9b7e63791fcbd2c7e794b625b642e0850c7c4f37`) boots locally end-to-end (Supabase Postgres/Auth/Storage/Realtime + FastAPI core + Next.js 16 console) and passes 403/404 pytest unit/integration tests and live browser verification. Therefore, InvoiceIQ retains Ledgic's architecture and does **not** switch to the fallback (`invoice-to-pay-agent`).
2. **Independent Tooling Only:** InvoiceIQ will not integrate Zamp or Pace proprietary APIs, SDKs, or cloud services. All orchestration, extraction, matching, RAG, MCP, and ERP adapter interfaces remain self-contained and open-source.
3. **Synthetic & Isolated Development Data Only:**
   - All demo master data (Northside Restaurant Group: 3 legal entities, 34 locations, 10 vendors, 185 items, 58 contract prices, historical POs/GRNs/invoices) is synthetic.
   - Local `.env` and `apps/web/.env.local` use local Supabase demo keys (`127.0.0.1:54321`, `127.0.0.1:54322`) and local-only demo passwords, and are git-ignored.

---

## 2. AI Extraction vs. Deterministic Decision Boundary

4. **Strict Separation of Concerns ("LLM Reads, Deterministic Code Decides"):**
   - AI models / local parsers convert unstructured PDFs/images into structured `ExtractionResult` payloads with per-field confidence scores and bounding boxes, draft correspondence, and answer RAG queries with grounded citations.
   - All monetary calculations use exact decimal arithmetic (`decimal.Decimal` in Python, `decimal.js` in TypeScript, `numeric` in Postgres).
   - Confidence gating (0.90 doc / 0.75 field floor), tolerance checks (±2% or $25), duplicate detection, fraud scoring, recommendation generation, role limits ($5,000 AP manager cap; controller-only fraud release), segregation of duties, and SHA-256 hash-chained audit logging remain 100% deterministic.
5. **Default Zero-Cost Mode (`LLM_MODE=fixture`):**
   - Stage 0 runs with `LLM_MODE=fixture` and no `OPENAI_API_KEY` configured.
   - Under this setting, pre-recorded hero outputs (`recorded`), deterministic corpus payloads (`simulated`), template/recorded drafts, and `hash-bow-512` lexical/vector fallback retrieval (`retrieval_only` copilot answers) run at $0 cost.
   - Live OpenAI vision extraction (`gpt-4.1-mini`) and live embeddings (`text-embedding-3-small`) are verified in unit tests via mocks and require an explicit `OPENAI_API_KEY` (or per-request `X-OpenAI-Key` BYOK header) + `LLM_MODE=live` to execute against real unfamiliar PDFs/images unless a local non-LLM PDF/OCR fallback is added in a later stage.

---

## 3. Acceptable Synthetic Data vs. Unacceptable Simulated Results

6. **Acceptable Synthetic Business Data & Sandbox Adapters:**
   - Synthetic vendor masters, GL charts of accounts, POs, GRNs, contracts (`tools/corpus/kb/`), synthetic invoice PDFs/dock photos, and sandbox/mock ERP adapters (`posting/mock.py` implementing the `ErpAdapter` protocol for QuickBooks and NetSuite) are acceptable provided they operate deterministically over real database records and never fabricate financial approvals or posting outcomes.
   - Historical KPI backfill (`app.demo.backfill`) is acceptable as demo seed history because it pushes documents through the real orchestrator stage handlers on a virtual clock.
7. **Unacceptable Simulated Processing Results (Targets for Stage 1+ Hardening):**
   - Any live user-uploaded invoice must never be satisfied by fake hardcoded extraction outputs or simulated approvals. Currently, Ledgic safely refuses to fake live uploads (if `LLM_MODE=fixture` or budget is exhausted, `_live()` returns `None` and parks the invoice in `extraction_review` with `"AI budget reached — enter fields manually"`).
   - However, two demo-only artifacts in Ledgic must remain strictly isolated to `is_demo` replay/seed and **never** be used for real enterprise invoice evaluation:
     - `app/demo/planner.py` (`simulated_decision`) and `app/demo/replay.py` (background simulated AP manager decisions).
     - `app/demo/seed.py` (`eval_rows` generating `eval_runs` with simulated error probabilities rather than evaluating real live extraction runs).

---

## 4. Environment & Network Assumptions

8. **Local Docker + Supabase Runtime:** Local development assumes Docker Desktop (Linux engine) is running so `supabase start` can host Postgres 17 (with `pgvector`, `pg_trgm`, `pgcrypto`, `citext`), GoTrue Auth, Storage, and Realtime.
9. **Windows Event Loop Behavior:** On Windows with Python 3.12 and `uvicorn 0.54.0`, running `uvicorn` directly from CLI initializes `ProactorEventLoop`, causing `psycopg_pool` startup to fail. Starting `services/core` with an explicit `asyncio.SelectorEventLoop` factory resolves this cleanly.
10. **npm Registry Mirror in Restricted TLS Environments:** On this workstation, `https://registry.npmjs.org` fails TLS handshake (`ECONNRESET` / `schannel` error), whereas `https://registry.yarnpkg.com` succeeds (`200 OK`) and resolves identical `pnpm-lock.yaml` packages without modifying committed lockfiles or `.npmrc`.


## PS-1 demo assumptions

- The no-sign-in page uses a dedicated synthetic Northside dataset and shares selected invoice fields and run results. Use synthetic samples for the submission.
- Use the same date for the procurement seed and sample generator. Uploads run actual extraction and use a sandbox ERP adapter.
- The bundled reviewer PDFs use the November 29, 2026 procurement snapshot. If the demo data is reseeded for a different date, regenerate the PDFs and update the bundled copies together.
- The hosted reviewer flow uses one Vercel project and a pre-seeded Supabase database. The selected run advances while the reviewer has it open. Use project environment variables for the pooler URI and API credentials.
