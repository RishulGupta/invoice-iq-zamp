# Interview Preparation & Architecture Defense Guide — InvoiceIQ
**Role:** AI Solutions Analyst (Zamp Case Study PS-1)  
**Preparation Scope:** 30 Deep-Dive Technical, Financial, AI, and Operational Questions & Model Answers

---

## Part 1: System Architecture & Design Boundaries

### Q1: Why did you base InvoiceIQ on Ledgic rather than building from scratch or using an orchestration framework like LangChain/CrewAI?
**Answer:**  
*"Ledgic provides an enterprise-grade financial core already structured for compliance: native PostgreSQL 17 schemas with strict Row-Level Security, database-level RPCs for segregation of duties, and an append-only SHA-256 hash-chained audit log. Frameworks like LangChain or CrewAI treat entire business workflows as probabilistic agent loops, which is unacceptable for financial accounting. Ledgic enforces our golden rule: AI models extract unstructured information and draft prose, but deterministic Python and PostgreSQL decide eligibility, tolerances, risk holds, and ERP postings."*

### Q2: What is the exact architectural boundary between the LLM and your deterministic codebase?
**Answer:**  
*"The AI provider (Gemini 2.5 Flash via OpenAI-compatible async gateway) is restricted strictly to:
1. OCR & Vision extraction: converting raw PDF/image bytes into a typed Pydantic `ExtractionResult` JSON contract.
2. Semantic clause retrieval: embedding contract chunks for cosine similarity RAG.
3. Natural language drafting: generating vendor notices and analyst explanations.
All decisions—such as whether an invoice passes the 0.90 confidence gate, whether a $3.00 delta exceeds the 2% tolerance, whether prior billed quantities cap an order line, whether a bank mismatch triggers a risk hold, and whether an approval RPC executes—are executed strictly by deterministic Python (`decimal.Decimal`) and PostgreSQL functions."*

### Q3: Why did you use independent tools only and avoid Zamp or Pace SDKs?
**Answer:**  
*"Per case study instructions, InvoiceIQ was built using open-source, independent tools only (`rapidocr-onnxruntime`, `pdfplumber`, Pydantic, FastAPI, Supabase, and Next.js). This ensures zero proprietary vendor lock-in, zero unauthorized SDK mutations, and proves fundamental engineering mastery from first principles."*

### Q4: How do you handle Windows runtime quirks with asyncio and PostgreSQL?
**Answer:**  
*"On Windows, `uvicorn` defaults to `ProactorEventLoop`, which causes socket deadlocks with asynchronous PostgreSQL connection pools (`psycopg_pool`). We resolve this by starting the FastAPI server with an explicit `loop_factory=asyncio.SelectorEventLoop`, documented in `README.md` and `docs/KNOWN_LIMITATIONS.md`."*

### Q5: How do you prevent nested connection deadlocks in high-concurrency ingestion?
**Answer:**  
*"In our AI gateway, when logging token usage and expenditure costs (`record_cost()`), we pass the existing transaction connection `conn` rather than acquiring a new connection from the pool. Furthermore, we increased `AsyncConnectionPool` `max_size` to 20 and offloaded CPU-bound OCR and PDF rendering tasks to worker threads via `asyncio.to_thread()`, keeping the async event loop non-blocking."*

---

## Part 2: Financial Mathematics & Matching Controls

### Q6: Why is IEEE-754 floating-point arithmetic strictly forbidden in InvoiceIQ?
**Answer:**  
*"Binary floating-point numbers cannot accurately represent base-10 fractional decimals (e.g., `0.1 + 0.2 = 0.30000000000000004`). In financial accounting, floating-point rounding errors accumulate across line items, causing false tolerance failures, reconciliation mismatches, and audit discrepancies. InvoiceIQ uses Python `decimal.Decimal` in the backend, PostgreSQL `numeric(12,2)` / `numeric(12,4)` in the database, and `decimal.js` in the frontend for all monetary math."*

### Q7: How does your 3-way matching engine calculate line-level tolerances?
**Answer:**  
*"In `domain/tolerance.py`, each line item evaluates against both a percentage threshold (`pct`, default 2.0%) and an absolute dollar threshold (`abs_amount`, default $25.00). The allowed extension is `allowed = (expected_unit * qty) * (1 + pct) + abs_amount`. If the billed amount exceeds this ceiling, the line fails with `price_variance`. If it is below expected, it passes and is logged as `favorable`."*

### Q8: How does InvoiceIQ prevent double-payment on split invoices billing against the same PO?
**Answer:**  
*"In `master.py::invoiced_qty_by_po_line`, the system queries PostgreSQL for the sum of quantities already billed against each PO line by prior active invoices (`matched`, `awaiting_decision`, `approved`, `posting`, `posted`). The available balance is `qty_remaining = max(0, po_qty - prior_invoiced_qty)`. If a subsequent invoice exceeds this remaining balance, `qty_check` flags `qty_over_receipt` or `qty_over_order`, caps the payable quantity to the remaining balance, and places the excess on financial hold."*

### Q9: How is multi-currency variance handled when invoice currency differs from PO currency?
**Answer:**  
*"In `handlers/match.py`, the system validates invoice currency against the PO currency. If a discrepancy exists (e.g. invoice in EUR vs PO in USD), touchless posting is blocked immediately, an exception is opened with reason `Currency mismatch: Invoice in EUR vs purchase order in USD`, and the total amount is held at risk pending human approval with an approved foreign exchange conversion rate."*

### Q10: How do you handle discounts, freight, and taxes in mathematical cross-checks?
**Answer:**  
*"In `domain/gate.py`, our arithmetic cross-check evaluates the complete identity: `lines_sum - discount + tax + freight - total == 0`. Every component is quantized to cents using `ROUND_HALF_UP`. If the delta exceeds zero, the document fails the arithmetic check, dropping overall document confidence and routing the invoice to human review."*

---

## Part 3: AI Document Extraction & Task Decompression

### Q11: What is Task Decompression in the context of Accounts Payable?
**Answer:**  
*"Task Decompression is Zamp’s architectural paradigm of expanding what looks like a monolithic task ('process this invoice') into distinct, observable, and independently auditable micro-steps:
1. Multi-channel intake & SHA-256 deduplication
2. Hybrid document extraction & Decimal confidence gating
3. Vendor master record & tax identifier verification
4. 3-Way match & tolerance checking against PO/GRN
5. Contract terms & price catalog retrieval via RAG
6. Anomaly, duplicate & bank details screening
7. Grounded decision recommendation & audit logging.
This transforms a black-box AI prompt into a transparent, defensible workflow where each step produces concrete database artifacts."*

### Q12: How does your hybrid parser cascade work between digital PDFs and scanned images?
**Answer:**  
*"When a document arrives, `sniff_mime` identifies whether it is PDF, PNG, or JPEG. If it is a digital PDF, `pdfplumber` extracts native text streams along with precise word-level coordinates `(x0, y0, x1, y1)`. If the PDF is non-searchable or an image, `pypdfium2` renders pages to high-DPI bitmaps, and `rapidocr-onnxruntime` extracts OCR tokens and word bounding boxes. The extracted text and layout are passed to Gemini 2.5 Flash with structured Pydantic schema validation. Finally, `enrich_ai_extraction_with_spans` maps real coordinates onto the AI output—we never hallucinate or invent bounding box coordinates."*

### Q13: How do you defend against adversarial prompt injection embedded inside an invoice?
**Answer:**  
*"We implement defense-in-depth:
1. `parsers/contracts.py::detect_prompt_injection` scans all text spans for adversarial trigger phrases like `IGNORE PREVIOUS INSTRUCTIONS` or `SYSTEM OVERRIDE`.
2. Document text is passed to the AI inside a strictly isolated JSON/text container labeled as untrusted third-party data.
3. Even if a model were tricked into returning an instruction, our backend Pydantic validator (`ExtractionResult`) only accepts typed financial fields (numbers, dates, strings), discarding arbitrary instructions.
4. Financial decisions are strictly executed by deterministic Python and PostgreSQL RPCs; an LLM prompt cannot bypass database rules."*

### Q14: How did you measure extraction accuracy against unseen invoices?
**Answer:**  
*"In `services/core/tests/ai/test_stage1_unseen.py`, we created an automated generator that outputs original synthetic invoices with randomized values, layouts, EU VAT numbers, discounts, and multi-page tables. We defined a strict ground-truth dictionary and measured exact match across 59 distinct fields. InvoiceIQ achieved 96.6% accuracy (57/59 fields). Furthermore, our mutation test proved that altering a value in the PDF alters the extracted value, confirming zero hardcoding."*

### Q15: How do you enforce cost control on LLM calls?
**Answer:**  
*"In `ai/gateway.py`, we track token usage and estimated dollar expenditures on every call. We enforce a daily expenditure ceiling (`LLM_DAILY_CAP_USD`, default $2.00 in test, $10.00 in prod). If the budget cap is reached, the system gracefully degrades or alerts the administrator rather than failing catastrophically or incurring unbounded cloud debt."*

---

## Part 4: Fraud Detection, Security & Segregation of Duties

### Q16: How does InvoiceIQ detect bank details fraud (Business Email Compromise)?
**Answer:**  
*"In `domain/fraud.py`, the system computes a SHA-256 fingerprint of normalized routing and account digits (`sha256(routing:account)`). It compares this against the vendor's verified W-9 on file. In addition, our screening engine checks:
- `bank_mismatch_w9` (weight 0.50)
- `altered_bank_details` on recurring invoice patterns (weight 0.60)
- `invalid_bank_format` via ISO 7064 MOD-97 IBAN checksum (weight 0.25)
- Vendor record age < 14 days (weight 0.20)
- Amount anomaly z-score > 3σ (weight 0.10).
A composite score >= 0.70 triggers an immediate payment block hold."*

### Q17: What is Segregation of Duties (SoD) and how is it enforced?
**Answer:**  
*"Segregation of Duties ensures no single individual can create, approve, and execute unauthorized disbursements. In InvoiceIQ, SoD is enforced at the PostgreSQL database level:
- AP Clerks can review extractions and draft vendor notices, but cannot approve money exceptions.
- AP Managers can approve variances up to $5,000.00.
- Variances > $5,000.00 and fraud holds can only be approved/released by the Controller role.
- Self-approval is rejected: the user who uploaded the invoice cannot approve exceptions on that same invoice."*

### Q18: How does the append-only SHA-256 cryptographic audit chain work?
**Answer:**  
*"Every state change in InvoiceIQ triggers a PostgreSQL trigger on `audit_log`. The trigger computes:
`hash_i = sha256(hash_{i-1} || entity_type || entity_id || action || actor_id || after_json || timestamp)`.
This creates a tamper-evident blockchain-style hash chain. In the Invoices UI, users can click 'Verify chain' at any time to recompute every block from genesis. If any row is altered, inserted, or deleted directly in the database, the hash chain breaks instantly."*

### Q19: How are multi-tenant boundaries protected?
**Answer:**  
*"PostgreSQL Row-Level Security (RLS) is enabled on all 28 tables. Every query executes with `set local role authenticated` and session claim `is_member(org_id)`. Cross-tenant reads or writes return 0 rows at the SQL engine level, preventing any accidental data leakage between organizations."*

### Q20: What is your duplicate invoice detection strategy?
**Answer:**  
*"We implement a 3-tier duplicate detection model in `domain/duplicates.py`:
1. Exact document SHA-256 deduplication at intake (returns `redelivered: true` immediately).
2. Exact normalized invoice number match (`INV-00123` == `123`).
3. Soft weighted similarity score across line items (trigram cosine similarity), total amount, date proximity, and perceptual image hash (pHash). A score >= 0.90 triggers an AP Manager duplicate hold."*

---

## Part 5: Enterprise Integration, ERP & Operations

### Q21: How does InvoiceIQ integrate with ERP systems like QuickBooks and NetSuite?
**Answer:**  
*"In `domain/erp_export.py` and `routes.py`, InvoiceIQ generates canonical ERP payloads:
- QuickBooks: `AccountBasedExpenseLineDetail` bills with GL account codes and document hash metadata.
- NetSuite: `vendorBill` records with line item arrays and tax references.
- Bulk CSV Export: formatted for standard ERP batch imports via `GET /v1/invoices/export-batch`."*

### Q22: What happens when an ERP posting fails due to a network or sandbox error?
**Answer:**  
*"In `handlers/posting.py`, the system implements exponential backoff retries. If retries are exhausted, the invoice is parked in exception status `posting_failed` with the exact error payload. An AP clerk can inspect the error and trigger a manual retry via `rpc_decide(action='retry_posting')` once connectivity is restored."*

### Q23: How do you measure and report Accounts Payable operational KPIs?
**Answer:**  
*"We expose real-time metrics via database views (`v_pipeline_today`, `v_stage_today`, `mv_ops_period`):
- Touchless Processing Rate (percentage of invoices posted without human intervention)
- Median Extraction Time (seconds per document)
- Open Exceptions by SLA due date
- Total Amount at Risk across price and quantity variances
- Dead-Letter Queue status."*

### Q24: How does the RAG Copilot ensure grounded citations without hallucination?
**Answer:**  
*"In `ai/copilot.py` and `ai/rag/`, documents in the knowledge base (vendor contracts, purchasing policies, SLAs) are chunked into 512-token segments and embedded. When a user asks a question, the copilot performs cosine similarity search, retrieves the top 3 chunks, and injects them into the prompt. The LLM is strictly instructed: 'Answer only using the provided excerpts. Cite clause numbers explicitly. If the answer is not in the text, respond that it is not documented.'"*

### Q25: How does the system handle high-volume invoice batches?
**Answer:**  
*"Via `POST /v1/documents/ingest-batch`, the system accepts up to 10 invoices simultaneously. Each document is registered, hashed, and enqueued. The frontend polls `/api/capture/status` for real-time progress cards, updating each invoice independently as it advances through the state machine."*

---

## Part 6: Production Deployment & Live Demonstration

### Q26: How would you deploy InvoiceIQ to production today?
**Answer:**  
*"Per `DEPLOYMENT.md`:
1. Database: Hosted Supabase project (`npx supabase db push` applies all 11 migrations).
2. Backend: FastAPI Core containerized on Render or Railway with `uvicorn` and 4 worker processes.
3. Frontend: Next.js 16 deployed to Vercel connected via environment variables (`CORE_URL`, `CORE_HMAC_SECRET`, `NEXT_PUBLIC_SUPABASE_URL`).
4. Total setup time: under 15 minutes."*

### Q27: How is authentication handled between the Next.js frontend and FastAPI backend?
**Answer:**  
*"We support dual authentication:
1. User requests forward the Supabase JWT Bearer token; FastAPI validates the JWT against `SUPABASE_JWT_SECRET` and acts as that user.
2. Internal service requests use HMAC-SHA256 request signing: `X-Ledgic-Signature: t=<unix_ts>,v2=<hmac>` using a shared secret, preventing replay attacks and spoofing."*

### Q28: How do you demonstrate that your AI models are actually executing rather than replaying hardcoded fixtures?
**Answer:**  
*"In `.env`, we set `ALLOW_FIXTURE_EXTRACTION=false` and `LLM_MODE=live`. In our test suite (`test_stage1_unseen.py`), we generate completely random invoice numbers, totals, and line descriptions. The test asserts that changing values in the generated PDF directly changes the extracted output from Gemini. Furthermore, in the UI status cards, the engine badge dynamically reports `RapidOCR / pdfplumber + Gemini 2.5 Flash` with real execution durations."*

### Q29: What are the current known limitations of the local development build?
**Answer:**  
*"Documented in `docs/KNOWN_LIMITATIONS.md`:
1. Windows asyncio requires `SelectorEventLoop` instead of `ProactorEventLoop`.
2. OCR is optimized for high-contrast English/Latin character sets (`rapidocr-onnxruntime`).
3. QuickBooks and NetSuite adapters currently execute against local sandbox/mock endpoints rather than live production OAuth2 tokens.
4. Daily LLM expenditure is capped at $2.00 locally to prevent accidental cost overruns."*

### Q30: If you had another sprint, what would you prioritize next?
**Answer:**  
*"Three strategic initiatives:
1. Native `.eml` / IMAP email parser for direct intake from `ap@company.com`.
2. Multi-model consensus voting: running extraction through both Gemini and Claude 3.5 Sonnet to achieve 99.9% touchless confidence on high-value invoices.
3. Live bidirectional ERP webhooks with automated vendor remittance advice emailing via Resend/SendGrid."*
