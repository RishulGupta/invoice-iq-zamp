# Requirements Traceability Matrix — InvoiceIQ

Maps Zamp's PS-1 case study & official business workflow references (`ai-agents-automate-invoice-processing`, `ai-agents-for-accounts-payable`, `what-is-task-decompression`) and Stage 0 engineering requirements to implemented subsystems and planned verification.

---

## 1. Business Workflow & Product Requirements Traceability

| Req ID | Requirement (Source) | Stage 0 Status in Ledgic | Target Stage | Verification Method |
|---|---|---|---|---|
| **REQ-01** | **Multi-channel Invoice Intake & Deduplication** (Zamp AOP: receive, isolate, register, SHA-256 dedupe) | **Implemented** (`/capture` multi-file batch upload up to 10 files, PNG support, `/v1/documents/ingest-batch`, `handlers/intake.py`, SHA-256 dedupe, TopBar upload trigger). | Stage 1 (Verified) | `test_scenarios.py::test_redelivery`, batch upload UI |
| **REQ-02** | **Unfamiliar Invoice Extraction with Source Traceability** (Zamp AOP: extract header + lines + bbox/evidence) | **Implemented** (Hybrid engine: `pdfplumber` native PDF + `rapidocr-onnxruntime` OCR + Gemini 2.5 Flash live vision, strict Pydantic `ExtractionResult` with discount/tax ID/customer name, genuine bounding box enrichment). | Stage 1 (Verified) | `test_stage1_unseen.py` (96.6% accuracy on unseen synthetic corpus) |
| **REQ-03** | **Confidence Gating & Human Field Confirmation** (0.90 doc / 0.75 field floor, arithmetic cross-check) | **Implemented** (`domain/gate.py`, `handlers/review.py`, `rpc_confirm_fields`, Extraction Review UI). | Stage 0 (Verified) | `test_gate.py`, `test_scenarios.py` smudge+resume |
| **REQ-04** | **Vendor Resolution, PO Linking & GL Coding** (Fuzzy vendor + aliases, PO match, GL kNN) | **Implemented** (`domain/vendor_resolve.py`, `domain/pairing.py`, `domain/gl_knn.py`, `handlers/enrichment.py`). | Stage 0 (Verified) | `test_pairing.py`, `test_vendor_gl_approval.py` |
| **REQ-05** | **Duplicate & Fraud Screening** (Exact + weighted similarity + pHash; W-9 bank mismatch, vendor age, remit, z-score) | **Implemented** (`domain/duplicates.py`, `domain/fraud.py`, `handlers/screening.py`). *Enhancement:* IBAN/VAT/tax-ID & duplicate-line checks. | Stage 2 | `test_duplicates.py`, `test_fraud.py`, pgTAP |
| **REQ-06** | **3-Way & Contract-Price Matching** (Invoice vs PO vs GRN vs active contract clause, exact Decimal) | **Implemented** (`domain/match_engine.py`, `domain/tolerance.py`, `domain/qty.py`, `handlers/match.py`). | Stage 0 (Verified) | `test_heroes.py`, `test_match_recommend.py` |
| **REQ-07** | **Task Decompression & Reasoned Exception Investigation** (Zamp: dynamic subtask breakdown, evidence-backed recommendation) | **Implemented (Core)** (`domain/recommend.py`, `ai/resolution.py` + money guard, `pipeline_events`). *Enhancement:* Unified analyst investigation trace & multi-step reasoning view for unfamiliar invoices. | Stage 3 | `test_resolution.py`, browser dossier inspection |
| **REQ-08** | **Segregation of Duties & Approval Matrix** (AI never approves; role limits, SoD in DB) | **Implemented** (`20261014000003_rpc.sql`, `20261016000007_security_hardening.sql`, pgTAP tests). | Stage 0 (Verified) | `01_rls_isolation.sql`, `03_rpc_decisions.sql` |
| **REQ-09** | **Touchless & Exception-Approved ERP Posting** (Sandbox QuickBooks/NetSuite adapter + CSV export) | **Implemented (Mock ERP)** (`posting/mock.py`, `handlers/posting.py` tax/freight allocation, retry + `posting_failed` park). *Enhancement:* CSV/JSON ERP payload export. | Stage 4 | `test_scenarios.py::test_posting_retry`, `posting` unit tests |
| **REQ-10** | **Tamper-Evident Audit Trail & Verification** (Append-only SHA-256 hash chain + UI/MCP verify) | **Implemented** (`audit_chain` trigger, `audit_verify_org`, Invoices Audit tab, MCP `verify_audit_chain`). | Stage 0 (Verified) | `02_audit_log.sql`, Browser `Verify chain` |
| **REQ-11** | **RAG Contract/Policy Copilot & MCP Server** (Grounded citations, cost cap, read/decide scoped MCP) | **Implemented** (`ai/copilot.py`, `ai/rag/`, `mcp/server.py`, SSE drawer). *Note:* `LLM_MODE=fixture` uses `retrieval_only` / `hash-bow-512`. | Stage 0 (Verified) | `test_copilot.py`, `test_rag.py`, `tests/mcp/` |
| **REQ-12** | **Unfamiliar Invoice Evaluation & Honest Reporting** (Real test corpus of unseen PDFs, no simulated evals) | **Gap** (`eval_runs` in `seed.py` uses simulated accuracy probabilities; no live unseen-invoice eval runner). | Stage 4 | Unfamiliar invoice benchmark suite |

---

## 2. Stage 0 Task Traceability

| Stage 0 Task | Status | Evidence / Artifact |
|---|---|---|
| 1. Clone Ledgic as primary application | **Done** | Root workspace (`9b7e63791fcbd2c7e794b625b642e0850c7c4f37`) |
| 2. Clone 3 reference repos into git-ignored dir | **Done** | `_reference_repos/` added to `.gitignore` |
| 3. Record upstream commits & verify licenses | **Done** | `THIRD_PARTY_NOTICES.md`, `docs/REPOSITORY_INTEGRATION_MAP.md` |
| 4. Inspect codebases, schemas, APIs, tests, UI | **Done** | Inspected all 4 repos; subagent audit reports integrated |
| 5. Identify strongest reusable modules | **Done** | `docs/REPOSITORY_INTEGRATION_MAP.md` |
| 6–7. Preserve notices & create `THIRD_PARTY_NOTICES.md` | **Done** | `LICENSE` preserved; `THIRD_PARTY_NOTICES.md` created |
| 8–10. Install deps, run local DB/backend/frontend with dev creds | **Done** | `uv sync`, `pnpm install`, `supabase start`, `:8000`, `:3000` |
| 11. Run existing tests & identify failures | **Done** | 403/404 pytest pass; 125/126 pgTAP pass; typecheck/lint/ruff pass; mypy & Playwright gaps logged |
| 12. Open in browser & verify screens/paths | **Done** | Verified `/login`, 6 `/o/northside/*` screens, Audit verify, Copilot, Elena RBAC, `/capture` |
| 13–14. Audit mocks/simulations vs acceptable synthetic data | **Done** | `docs/KNOWN_LIMITATIONS.md`, `docs/ASSUMPTIONS.md` |
| 15. Determine simplest reliable deployment architecture | **Done** | `docs/ARCHITECTURE.md` |

---

## 3. Stage 1 Task Traceability

| Stage 1 Task | Status | Evidence / Artifact |
|---|---|---|
| 1. Accept normal PDFs, scanned PDFs, JPEG, PNG | **Done** | `apps/web/lib/auth/capture.ts`, `parsers/ocr.py`, `parsers/native_pdf.py` |
| 2. Single & multi-file invoice upload | **Done** | `CaptureApp.tsx` (batch of 10), `POST /v1/documents/ingest-batch` |
| 3. Validate file types, size, page limits | **Done** | `CaptureApp.tsx` (10MB limit, mime check), `capture.ts` |
| 4. Store document hashes and file references | **Done** | SHA-256 computed on ingest, stored in Supabase `documents` |
| 5. Native PDF text extraction | **Done** | `services/core/app/ai/parsers/native_pdf.py` (`pdfplumber`) |
| 6. Real OCR for scanned/unfamiliar documents | **Done** | `services/core/app/ai/parsers/ocr.py` (`rapidocr-onnxruntime`) |
| 7. Configured AI provider with structured validation | **Done** | `gemini-2.5-flash` in `ai/extraction.py` with Pydantic `ExtractionResult` |
| 8. Disable fixture-based extraction in submission | **Done** | `ALLOW_FIXTURE_EXTRACTION=false` in `.env` and `extraction.py` |
| 9. Extract header, lines, tax ID, discount, banking | **Done** | Added `vendor_tax_id`, `customer_name`, `discount` in migration `20261129000011` |
| 10–11. Preserve genuine bounding boxes, never invent | **Done** | `enrich_ai_extraction_with_spans` maps real coordinates from PDF/OCR |
| 12. Represent missing information explicitly | **Done** | Missing fields output as `null` or explicit review flags |
| 13–14. Independent Decimal arithmetic & confidence gates | **Done** | `domain/gate.py` calculates `lines_sum - discount + tax + freight - total == 0` |
| 15–16. Route low-quality to review & allow editing | **Done** | Extraction Review UI (`ExtractionReview.tsx`), `rpc_confirm_fields` |
| 17. Bounded retries, timeouts, and expenditure limits | **Done** | `gateway.py` with `$2.00` daily cap and backoff |
| 18–19. Treat document text as untrusted, detect injection | **Done** | `parsers/contracts.py::detect_prompt_injection` flags prompt override attempts |
| 20. Live extraction progress & results in frontend | **Done** | Real-time polling via `/api/capture/status` and status cards in `CaptureApp.tsx` |
| 21. Synthetic unseen test corpus & ground-truth evaluation | **Done** | 6 synthetic invoices in `tests/fixtures/unseen_invoices/`, `test_stage1_unseen.py` (96.6% accuracy) |


## PS-1 submission demo

| Candidate requirement | Entry point | Verification |
|---|---|---|
| Real invoice input and live stages | Home page, signed Core demo upload and timeline routes | Native parser recovered the fields and line from all three generated PDFs, including the intentionally absent invoice number. Storage and worker execution require a reachable Supabase. |
| Reasoned decision and run history | Timeline, matched PO, expected total, exception reason, pay/hold amounts, and sandbox bill | Reads Core's Postgres records. Hosted execution is pending. |
| Happy path and 2-4 edge cases | Sample PDFs and duplicate replay in the README | Inputs cover a PO/receipt match, rate variance, a missing invoice number, and duplicate delivery. |

The reviewer UI surfaces a live timeline, expandable extraction evidence, a line-by-line PO or contract rate comparison, and run-history filters. Bundled sample PDFs use the same upload flow as user-selected files.

Samples 08, 09 and 10 are selectable from the reviewer homepage. They show an unknown PO reference, an omitted PO reference and a missing required invoice date, respectively. The walkthrough in [VIDEO_SCRIPT.md](VIDEO_SCRIPT.md) explains the evidence to show during a live run.
The processing overview reads recorded run state and events. Reviewers can find a recent run by invoice, vendor, PO, or run number. The additional manual QA invoices are in `tools/corpus/fixtures/qa-invoices`.

The one-project Vercel entry point is `vercel.json`. The signed demo advancement endpoint uses the existing row claim and stage engine. Verification includes signed request handling and a pending hosted smoke test of the packaged invoices.
