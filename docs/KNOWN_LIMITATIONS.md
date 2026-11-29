# Known Limitations, Mocks & Incomplete Features — InvoiceIQ (Stage 0)

This document records every verified fixture, mock, hardcoded result, simulated workflow, test failure, and incomplete feature observed during Stage 0 across Ledgic and the three reference repositories.

---

## 1. Acceptable Synthetic Data & Sandbox Adapters vs. Unacceptable Simulated Results

### Acceptable (Synthetic Business Data & Sandbox Adapters)
- **Synthetic Master Data & Corpus (`services/core/app/demo/corpus/`, `tools/corpus/`):**
  - Northside Restaurant Group (3 entities, 34 locations, 10 vendors, 185 items, 58 contract prices, historical POs/GRNs, and 9 KB markdown documents) is 100% synthetic, deterministic (`SEED = 20260713`), and mirrors realistic enterprise master records.
  - Synthetic PDF and degraded dock-photo generation (`layout.py`, `render.py`, `photo.py`) produces real PDF/JPEG artifacts for testing.
- **Sandbox ERP Adapters (`services/core/app/posting/mock.py`):**
  - `MockErp` implements the `ErpAdapter` protocol (`posting/base.py`) for QuickBooks and NetSuite. It deterministically derives external bill IDs from `invoice_id`, validates `BillRequest` line sums and duplicate blocks, models 300–900 ms API latency, and supports failure injection (`fail=True`) to exercise retry/backoff and `posting_failed` parking. No live external ERP books are touched.
- **Historical Pipeline Backfill (`services/core/app/demo/backfill.py`):**
  - Pushes 7–30 days of historical documents through Ledgic's real orchestrator stage handlers on a virtual clock so SQL views (`mv_ops_period`, `v_pipeline_today`) reflect real pipeline executions.

### Unacceptable for Live/Unfamiliar Processing (Must Remain Demo-Only or Be Replaced)
1. **Simulated Extraction Payloads (`PlannedDoc.simulated_extraction` & Recorded Hero JSONs `tools/corpus/fixtures/heroes/*.json`):**
   - Demo replay and backfill pass pre-computed extraction payloads in `pipeline_runs.context.fixture` (`extraction_mode='simulated'` or `'recorded'`), skipping `gpt-4.1-mini` vision calls.
   - *Safety check:* `services/core/app/api/routes.py` forces `mode = "live"` for all `/v1/documents/ingest` user uploads (`extraction_mode` cannot be spoofed to `simulated`/`recorded` by uploads).
2. **Simulated Human Decisions (`services/core/app/demo/planner.py::simulated_decision` & `app/demo/replay.py`):**
   - When `REPLAY_ENABLED=true`, background `replay_tick` acts as the `"Demo replay"` AP manager and auto-decides non-hero exceptions through `rpc_decide_exception` / `rpc_confirm_fields` after simulated delays. Currently `REPLAY_ENABLED=false` locally. Must never run on non-demo orgs.
3. **Simulated Extraction Accuracy KPIs (`services/core/app/demo/seed.py` -> `eval_runs`):**
   - `seed.py` populates 12 weekly rows in `eval_runs` (rendered on the Operations screen via `v_eval_weekly`) using calibrated synthetic error probabilities (`a field reported at 0.95 is wrong 5% of the time`), not live model evaluations against unseen invoices.
4. **Recorded Hero Drafts (`tools/corpus/fixtures/heroes/*.draft.json`):**
   - In `LLM_MODE=fixture`, `resolution.py` falls back to pre-recorded hero drafts (`recorded_draft`) or deterministic `template_draft`. While safe and money-guarded, it does not invoke an LLM unless `LLM_MODE=live` and a key is supplied.

---

## 2. Incomplete Features & Product Gaps in Primary Base (Ledgic)

1. **No Non-LLM Local Extraction Fallback for Unfamiliar Uploads:**
   - Under `LLM_MODE=fixture` (or when `OPENAI_API_KEY` is unset / daily cap is reached), uploading an unfamiliar PDF or image via `/capture` or `POST /v1/documents/ingest` fails `_live()` and immediately parks the invoice in `extraction_review` with empty fields (`"AI budget reached — enter fields manually"`). Stage 1 will add a local digital-PDF/OCR fallback parser behind Ledgic's confidence gate.
2. **No Main-Console Upload Entry Point / Email `.eml` Ingestion:**
   - Upload UI exists only at `/capture` (mobile/desktop capture page); there is no upload trigger directly inside `/o/[org]/pipeline` or `/o/[org]/invoices`, and `email` / `edi` / `portal` channels have no live ingestion connectors (DECISIONS D4).
3. **No UI for Master Data / Procurement Record Authoring:**
   - Vendors, contracts, POs, and GRNs are seeded via Python (`app.demo.seed` / `replay.persist_masters`). There are no UI screens to create or edit vendors, POs, GRNs, or policy tolerances when testing unfamiliar invoices.
4. **No Currency Conversion / Multi-Currency Mismatch Guard in `match_engine.py`:**
   - `invoices.currency` is stored (default `USD`), and `match_engine.py` does not explicitly reject or flag when an invoice currency differs from the PO/contract currency.
5. **No ERP Payload Export / Standalone Audit Dossier Export:**
   - `erp_postings.request` stores the JSON payload in Postgres, but there is no UI/API export to CSV or downloadable analyst decision report.
6. **Real vs. Demo Boundary:**
   - `MockErp` is sandbox-only (`mock: true` in `erp_postings.response`); live QuickBooks Online OAuth / NetSuite TBA integrations are not implemented.

---

## 3. Observed Stage 0 Test Failures & Tooling Limitations

1. **`supabase test db` (pgTAP) — 1 of 126 failed (`04_views_kpis.sql` test #33):**
   - `Failed test 33: "prompt version marker in one week" (have: 2, want: 1)`.
   - *Root cause:* `04_views_kpis.sql` was written for a clean/unseeded database (`supabase db reset`). Running it after `app.demo.seed` finds both the seeded `p-1` row and the test's `p-test` row in the global `prompt_versions` table inside `mv_eval_weekly`.
2. **`services/core` `mypy app` — 67 type errors in 21 upstream files:**
   - Mostly `psycopg` `dict_row` vs `tuple` indexing annotations (`No overload variant of "__getitem__" of "tuple" matches argument type "str"`) and minor union/container typing issues in upstream Ledgic (`app/mcp/auth.py`, `app/ai/resolution.py`, `app/ai/rag/retrieve.py`, `app/demo/planner.py`, etc.). `ruff check .` passed with 0 errors.
3. **`services/core` Hypothesis deadline sensitivity on cold Windows/OneDrive runs:**
   - On the very first cold `pytest` run before Supabase/caches warmed up, `test_property_pay_plus_hold_equals_total` (656.21 ms) and `test_cents_idempotent_and_two_places` (390.64 ms) failed Hypothesis's default 200 ms deadline (`DeadlineExceeded`). On re-run after warmup, all 394 non-integration tests passed (1 skipped: `test_render` corpus PDF test because `tools/corpus/out` was not generated).
4. **Playwright E2E (`pnpm test:e2e`) — 25 passed, 19 failed, 3 skipped (of 47):**
   - **12 failures** (`accessibility (axe)` across 6 screens × 2 viewports): upstream Ledgic axe-core violation `serious label-content-name-mismatch` on `.ledgic-search` and `.ledgic-avatar` in the TopBar.
   - **2 failures** (`viewer sees decision buttons disabled`): `PS-88214` had already been decided during the prior `pytest -m integration` run, so the `Short-pay` button was no longer present.
   - **5 failures** (`/login` and `/pipeline` timeouts): concurrent cold route compilation by 8 Playwright workers against `next dev` (instead of a prebuilt `next start`).
5. **Windows Event Loop Incompatibility with `uvicorn >= 0.54`:**
   - Running `uv run uvicorn app.main:app --port 8000` directly on Windows fails at startup with `Psycopg cannot use the 'ProactorEventLoop'`, because `uvicorn 0.54.0` initializes `ProactorEventLoop` before importing `app/main.py`. Workaround verified: launch `uvicorn.Server` via `asyncio.run(srv.serve(), loop_factory=asyncio.SelectorEventLoop)`.
6. **Network TLS Issue to `registry.npmjs.org` on Host:**
   - Direct HTTPS requests to `https://registry.npmjs.org` failed TLS handshake (`ECONNRESET` / `schannel`) in this environment; installing via `npm_config_registry=https://registry.yarnpkg.com` succeeded cleanly without altering lockfiles.
7. **`SmartAP` Reference License Gap:**
   - `_reference_repos/SmartAP` has no root `LICENSE` file (only an inline MIT notice in `README.md`), so no code may be copied from it.


## PS-1 demo limitations

- The execution environment denied loopback PostgreSQL and Docker access. The authenticated CLI link could not reach the hosted project status endpoint. Hosted migrations and the full pipeline remain unverified.
- The demo page surfaces approval and extraction review cases. Corrections and approvals remain in the authenticated workspace. The public demo shares its history and daily upload quota.
- Public demo uploads are capped at 4 MB to fit Vercel ingress. The separate authenticated capture flow uploads documents directly to Supabase Storage.
- The main repository index was read-only during the checkpoint attempt.
- Vercel processes one stage per request for a selected run. Unattended worker polling, scheduled replay, MCP over HTTP, and background drafts are available in the local service. Cloud packaging, native OCR and the deployed sample flow still need a Vercel rehearsal.
