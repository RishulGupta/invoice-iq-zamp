# Repository Integration Map — InvoiceIQ

This document maps the four inspected repositories, distinguishes strongest reusable modules from dead/stubbed code, and defines what InvoiceIQ keeps from Ledgic vs. selectively adapts in later stages.

---

## 1. Repository Inventory & License Verification

| Role | Repository | Upstream Commit | License Verified | Decision |
|---|---|---|---|---|
| **Primary Base** | [`alihdrndm/ledgic`](https://github.com/alihdrndm/ledgic) | `9b7e63791fcbd2c7e794b625b642e0850c7c4f37` | **MIT** (`LICENSE`, Copyright © 2026 Ali Haider Nadeem) | **Selected as primary base.** Complete running full-stack AP platform. |
| **Reference 1** (Fallback Candidate) | [`mshojaei77/invoice-to-pay-agent`](https://github.com/mshojaei77/invoice-to-pay-agent) | `98658e583f72dfa4edeaf4fa4eb534a716e71d73` | **MIT** (`LICENSE`, Copyright © 2026 mshojaei77) | Not needed as fallback; **selectively adapt** parser abstraction, IBAN/VAT checks, CSV export. |
| **Reference 2** | [`rishibhor326-lgt/invoice-processing-ap-automation`](https://github.com/rishibhor326-lgt/invoice-processing-ap-automation) | `ff2e3e4d06bde22432db452bba5ecf039d473396` | **MIT** (`LICENSE`, Copyright © 2026 Rishi Bhor) | **Selectively adapt** local `pdfplumber` digital-PDF fallback pattern, flag/action taxonomy, batch anomaly checks. |
| **Reference 3** | [`Johnny-Poon/SmartAP`](https://github.com/Johnny-Poon/SmartAP) | `1e3695a1ab0d6b1b371663a632678793270f56db` | **Unverified** (No root `LICENSE` file; MIT badge + inline block in `README.md` only) | **Do NOT copy code.** Reference architectural ideas only (clean-room). |

---

## 2. Comparative Module Audit Across All Four Repositories

| Capability | Ledgic (Primary) | `invoice-to-pay-agent` | `invoice-processing-ap-automation` | `SmartAP` |
|---|---|---|---|---|
| **Persistence & Multi-Tenancy** | **Strongest.** Supabase Postgres + 10 migrations, RLS, `security_invoker` views, `security definer` RPCs, Storage, Realtime. | In-memory dicts (`RUNS`, `InMemorySaver`) + `.jsonl` files; lost on restart. | Read-only SQLite `purchase_orders` table + CSV + static `output/` files. | SQLAlchemy async (`invoices`, `purchase_orders`, `vendors`, `matching_results`, `risk_assessments`, `processing_events`), but sync/async session bugs & missing `alembic.ini`. |
| **Durable Orchestration** | **Strongest.** Python state machine in Postgres (`FOR UPDATE SKIP LOCKED` leases, `LISTEN/NOTIFY`, retry backoff, dead letters, park/resume). | Linear 42-node LangGraph (`InMemorySaver`), ~20 stubbed planning nodes, disconnected from `app/services/`. | Synchronous batch CLI (`InvoicePipeline`). | Dual inconsistent paths (`/upload` inline vs `/process` LangGraph). |
| **Document Parsing & Extraction** | OpenAI `gpt-4.1-mini` vision -> strict `ExtractionResult` schema + bbox + calibration + arithmetic gate. **Gap:** Parks empty if `LLM_MODE=fixture` or no key. | **Strong non-LLM parser contract:** `ParsedDocument`, `LiteParseAdapter` + `DoclingAdapter` + `parser_router.py`. **Gap:** `normalize_ap_documents` returns `None`! | **Strong lightweight local text parser:** `pdfplumber` + regex field/line extraction (`src/extractor.py`), though `modern` 2-col `bill_to` bleeds. | `pypdf` + optional Foxit Cloud OCR + OpenAI `ChatAgent`, `custom_extractor` returns dummy string. |
| **Matching Engine** | **Strongest.** Pure `Decimal` 3-way (and 2-way) match + contract price & clause precedence + Hungarian line pairing + ±2%/$25 tolerance + prior short-pay history. | Standalone `app/services/matching.py` (never called by graph; graph checks filename strings). | Header-total 2-way check only (dead `exceeds_po_remaining` branch on `INV-009`). | 2-way only (no GRN), quantity discrepancy branch dead code. |
| **Duplicate & Fraud Screening** | **Strongest.** Exact normalized # + weighted soft score (amount, date, line Jaccard, trigram #, perceptual `phash`) + 5-signal W-9 bank/age/no-PO/remit/z-score fraud screen. | `app/services/duplicates.py` exists (`rapidfuzz`), bypassed by graph (`"duplicate"` in filename). | Batch-only duplicate `(vendor_name, total)` + round amount + vendor concentration. | `DuplicateDetector._check_hash_duplicate` is a stub returning `None`; `VendorRiskAnalyzer` hardcodes `std_dev=0.0`. |
| **Decision Governance & Audit** | **Strongest.** DB-enforced RBAC (`viewer < ap_clerk < ap_manager < controller`), $5k manager limit, controller-only fraud release, SoD checks, SHA-256 hash-chained `audit_log` + `audit_verify_org`. | `interrupt`/`Command(resume=...)` + `audit.jsonl` hash dedup. | Static `APPROVED`/`REVIEW`/`REJECTED` CSV/HTML output; no RBAC or audit chain. | Approval routes unmounted/stubbed; ERP & eSign routes return hardcoded `"Acme Corp"` / `100000`. |
| **AI Copilot, RAG & MCP** | **Strongest.** Hybrid `pgvector` + FTS RRF + BM25 rerank, clause-ref pinning, money-figure guard on drafts, citation validation, budget cap, MCP HTTP & stdio server. | None. | None. | None. |
| **Frontend UI** | **Strongest.** Next.js 16 App Router, 6 real SQL-backed screens + `/capture` + Ask Ledgic SSE drawer + cmd-K search + Realtime refresh. | Read-only single-page Streamlit (no approve/reject UI). | Read-only Streamlit over static CSV (`₹` hardcoded across USD/EUR). | Next.js 16 UI, but approval/eSign/field-edit buttons hit broken/stubbed endpoints. |

---

## 3. Selective Integration Plan (Stage 1+ Candidates)

Keep Ledgic's core architecture untouched. Adapt only targeted, high-value modules from MIT-licensed reference repos where Ledgic currently has gaps:

1. **Non-LLM Local Extraction Fallback (from `invoice-processing-ap-automation` + `invoice-to-pay-agent`):**
   - *Gap in Ledgic:* Uploading an unfamiliar PDF in `LLM_MODE=fixture` (or when AI budget is exhausted / no OpenAI key is provided) yields empty fields and parks immediately in `extraction_review`.
   - *Planned Adaptation:* Add a deterministic local digital-PDF parser (inspired by `invoice-processing-ap-automation/src/extractor.py` using `pdfplumber`/`pypdfium2` text + layout-aware table heuristics, behind `invoice-to-pay-agent`'s `ParsedDocument` / `ParserAdapter` contract) as a pre-review/local-mode extraction stage (`extraction_mode='local_ocr'` or `'local_text'`) that still passes through Ledgic's strict `evaluate_gate` (0.90 doc / 0.75 field floor) and arithmetic cross-check!
2. **IBAN / VAT / Tax ID Structural Validators (from `invoice-to-pay-agent`):**
   - *Gap in Ledgic:* Bank fingerprinting handles US routing/account numbers (`bank_fingerprint`), while European/international invoices use IBAN / VAT / GSTIN identifiers.
   - *Planned Adaptation:* Port IBAN/VAT/tax-ID regex + check-digit validators (`invoice-to-pay-agent/app/services/validation.py`) into `services/core/app/domain/` for enrichment & fraud screening.
3. **Cross-Invoice Anomaly & Export Enhancements (from `invoice-processing-ap-automation` + `invoice-to-pay-agent`):**
   - *Gap in Ledgic:* No standalone ERP payload CSV export or standalone batch AP report download from the UI; no round-amount / duplicate-line-item / vendor-concentration informational flags.
   - *Planned Adaptation:* Add deterministic ERP bill payload CSV export (`csv_export.py` pattern) and optional informational anomaly checks (`round_amount`, `duplicate_line_item`) in `domain/` without weakening blocking holds.
4. **Analyst Investigation & Intake Ergonomics (Zamp AOP + Clean-Room Ideas):**
   - Add an unfamiliar-invoice evaluation harness (inspired by `eval_manifest.jsonl` / `generate_sample_data.py`), live intake/upload from the main console (in addition to `/capture`), clear per-invoice decision rationale dossier (task decompression trace), and editable policy/vendor/PO/GRN management screens in later stages.
