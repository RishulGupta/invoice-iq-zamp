# Master Plan — InvoiceIQ

**Objective:** Build an autonomous, enterprise-grade AI accounts payable analyst (Zamp AI Solutions Analyst PS-1 case study) on top of **Ledgic** (`services/core`, `apps/web`, `supabase`, `contracts`) that ingests unfamiliar invoices, extracts structured evidence, validates them against procurement records (POs, GRNs, contracts, vendor masters), investigates exceptions with task decompression, and produces clear, reasoned, auditable decisions—using independent tools only (no Zamp or Pace integrations).

---

## Stage Roadmap

### Stage 0 — Baseline Verification, Multi-Repo Audit & Governance *(Current)*
- Clone Ledgic as primary base and 3 reference repositories into git-ignored `_reference_repos/`.
- Record upstream commit hashes, verify licenses, and author `THIRD_PARTY_NOTICES.md`.
- Audit all 4 codebases, schemas, APIs, tests, frontends, fixtures, mocks, and simulated workflows.
- Boot local Supabase (Postgres 17 + pgvector + Auth + Storage + Realtime), FastAPI Core (`:8000`), and Next.js Web (`:3000`) using isolated dev credentials and synthetic data.
- Execute unit, integration, pgTAP, lint/typecheck, and real browser verification.
- Establish `AGENTS.md` and `docs/*` governance artifacts + Stage 0 Git checkpoint.

### Stage 1 — Unfamiliar Invoice Intake & Hybrid Extraction (Local PDF/OCR + Vision)
- Port a clean `ParserAdapter` abstraction + local digital-PDF parser (`pdfplumber` / `pypdfium2` text + layout-aware table extraction, adapted from `invoice-processing-ap-automation` and `invoice-to-pay-agent` MIT modules) so unfamiliar digital PDFs extract real fields and line items even when `LLM_MODE=fixture` or no OpenAI key is present, while `LLM_MODE=live` / BYOK `gpt-4.1-mini` handles scanned images and complex layouts.
- Preserve strict `ExtractionResult` schema, confidence calibration, arithmetic cross-checks, and human `extraction_review` gate.
- Add an interactive desktop upload / unfamiliar-invoice submission workflow inside the main operator console (complementing `/capture`) and optional `.eml` attachment ingestion.

### Stage 2 — Procurement Matching, Compliance & Multi-Signal Anomaly Hardening
- Extend enrichment & screening with international tax/bank structural validators (IBAN / VAT / GSTIN from `invoice-to-pay-agent`) and cross-line / cross-invoice anomaly indicators (duplicate line items, round-amount / velocity alerts inspired by `invoice-processing-ap-automation`).
- Add UI/API management for Vendors, Contracts, POs, and Goods Receipts (read + controlled creation/edit for synthetic procurement testing against unfamiliar invoices).
- Enforce multi-currency guardrails (preventing silent currency mixing; explicit currency mismatch exception when invoice currency ≠ PO/contract currency).

### Stage 3 — Task Decompression, Reasoned Investigation & Analyst Dossier
- Operationalize Zamp's **Task Decompression** model inside Ledgic's durable orchestrator: emit an explicit, evidence-linked investigation trace per invoice showing dynamically decomposed checks (intake/dedupe -> extraction evidence -> vendor/W-9 -> PO/GRN -> contract clause -> tolerance/policy -> recommendation & rationale).
- Upgrade the Resolution & Exceptions UI with an **Analyst Decision Dossier**: side-by-side source PDF/image highlights, line-by-line PO/GRN/contract variance math, linked contract clauses, vendor short-pay precedent, and grounded draft correspondence guarded by the deterministic money-figure guard.
- Add live-run evaluation against real unfamiliar invoices (replacing simulated `eval_runs` metrics with genuine measured accuracy where ground-truth labels exist).

### Stage 4 — ERP Payload Export, Deployment Packaging & End-to-End Verification
- Keep `MockErp` (`posting/mock.py`) strictly labeled as a sandbox ERP adapter; add deterministic ERP bill payload CSV/JSON export (adapted from `invoice-to-pay-agent`'s `csv_export.py`) and downloadable AP batch audit/decision reports.
- Harden single-host Docker Compose / minimal deployment profile (Web + Core + Supabase) and resolve Windows/CI tooling ergonomics (`mypy` psycopg typing cleanup, Playwright browser verification).
- Execute full unfamiliar-invoice end-to-end test suite (clean touchless, smudged dock photo, price variance over contract, quantity over-receipt, duplicate submission across channels, W-9 bank-change fraud hold, currency mismatch, no-PO candidate link).
