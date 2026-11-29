# Flagship Demo Scenarios — InvoiceIQ

This document provides complete, repeatable runbook instructions for demonstrating InvoiceIQ across the **5 Flagship Accounts Payable Scenarios** defined for Zamp's AI Solutions Analyst case study.

---

## Scenario Summary Matrix

| # | Scenario Name | Primary Challenge | Autonomous AP Decision | UI Screen to Inspect |
|---|---|---|---|---|
| **1** | **Happy Path** | Digital standard PDF with PO and GRN | **Touchless Post** directly to sandbox QuickBooks ERP (`BILL-1001`) with SHA-256 audit log | `/o/northside/invoices`, `/o/northside/pipeline` |
| **2** | **Scanned / Smudged Invoice** | Scanned PNG receipt with degraded readability & low confidence | **Extraction Review Hold**; AP clerk edits and confirms field; pipeline resumes | `/o/northside/extraction`, `/capture` |
| **3** | **Contract Price Variance** | Invoiced unit price exceeds contracted clause cap ($15 vs $12) | **Short-Pay Recommendation** ($30 held, $120 paid) citing contract Clause 4.2 via RAG | `/o/northside/exceptions`, `/o/northside/match` |
| **4** | **Split Invoices / PO Overbilling** | Second invoice bills units exceeding cumulative PO line balance | **Quantity Over-Receipt Hold**; caps approved quantity to remaining 20 units | `/o/northside/match`, `/o/northside/exceptions` |
| **5** | **Altered Bank Details Fraud** | Legitimate invoice layout with tampered remittance account | **Controller Risk Hold**; fraud signal score 1.00; payment strictly blocked | `/o/northside/exceptions` (Segregation of Duties) |

---

## Scenario 1: The Touchless Happy Path

### Business Context
A regular recurring supplier (e.g. *Pacific Seafood Wholesale*) delivers goods ordered under PO-99210. The goods were fully received into inventory under GRN-4011. The invoice matches line-by-line within default tolerance (±2% or $25.00).

### Execution Steps
1. Navigate to `http://localhost:3000/capture` (or click **"Upload invoice"** in the top navigation).
2. Upload `services/core/tests/fixtures/unseen_invoices/unseen_digital_discount.pdf`.
3. Watch the real-time intake card:
   - Status updates from `Intake` -> `Extraction` -> `Enrichment` -> `Match` -> `Posting` -> `Closed`.
   - Engine displays: `RapidOCR / pdfplumber + Gemini 2.5 Flash`.
   - Gate passed: `true`, confidence >= 0.90.
4. Navigate to `/o/northside/invoices`:
   - Invoice displays status **"posted"**.
   - Click **"Verify chain"** button: SHA-256 hash chain confirms 100% cryptographic integrity.
5. Click **"Export ERP Bills (CSV)"**:
   - Downloads `invoiceiq-erp-bills.csv` containing the QuickBooks/NetSuite payload.

---

## Scenario 2: Scanned / Smudged Invoice with Missing Fields

### Business Context
A field delivery receipt is photographed or scanned via mobile phone (`unseen_scan.png`). Due to low scan quality or background noise, document confidence drops below the 0.90 floor, or optional tax fields are missing.

### Execution Steps
1. Navigate to `/capture` and upload `services/core/tests/fixtures/unseen_invoices/unseen_scan.png`.
2. The ingestion pipeline processes the image through `rapidocr-onnxruntime` and structured Gemini vision extraction.
3. The arithmetic confidence gate detects confidence below floor and routes the invoice to `Stage.REVIEW`.
4. Navigate to `/o/northside/extraction`:
   - Notice the split-screen view: original scanned image on the left with genuine OCR bounding boxes; extracted fields on the right.
   - Low confidence fields are flagged with amber warning indicators.
5. Review the values, edit any missing field (e.g. Total or Vendor Name), and click **"Confirm fields"**:
   - The application invokes `rpc_confirm_fields` with the authenticated AP clerk user ID.
   - The run automatically awakens from `wait_exception` and advances to `Enrichment` and `Screening`.

---

## Scenario 3: Contract Price Variance & Short-Pay Recommendation

### Business Context
Vendor *Northwest Meats* bills 10 units of Pacific Halibut at $15.00/unit ($150.00 total). The purchase order listed $15.00, but active enterprise contract Clause 4.2 caps the negotiated unit price at $12.00/unit.

### Execution Steps
1. Open `/o/northside/exceptions` and select the price variance exception for Northwest Meats.
2. Inspect the **Task Decompression Card**:
   - Notice Step 4: *3-Way Match & Line Tolerances* flags variance: $15.00 invoiced vs $12.00 contract cap (+$3.00/unit, +25% delta exceeding 2% tolerance).
   - Notice Step 5: *Contract RAG* cites Clause 4.2: *"Contract unit price ceiling $12.00/lb applies to all deliveries through Q4"*.
   - Notice Step 7: *Grounded Recommendation* recommends: **"short_pay"** — Pay $120.00, Hold $30.00.
3. Inspect the **Ask Ledgic Copilot** drawer:
   - Ask: *"Why is Halibut priced at $12 instead of $15?"*
   - Copilot provides grounded citations to Clause 4.2 of Northwest Master Agreement with zero hallucination.
4. As AP Manager Elena Marsh, click **"Short-pay $120.00"**:
   - Decision is recorded in tamper-evident audit log with reason, timestamp, and user ID.
   - The vendor notice draft is automatically prepared for the AP clerk to email the vendor explaining the $30 hold.

---

## Scenario 4: Split Invoices & Cumulative PO Line Overbilling

### Business Context
A supplier sends two split invoices for a single order of 100 units. Invoice 1 billed 80 units and was paid. Invoice 2 bills 30 units against the same PO line (80 + 30 = 110 units > 100 ordered units).

### Execution Steps
1. In `services/core/tests/domain/test_stage2_financial_matching.py::test_split_invoice_prior_billed_quantity_cap`, observe how `match_line` queries `prior_invoiced_qty` (80 units).
2. The remaining available quantity on the PO line is calculated as `100 - 80 = 20 units`.
3. The match engine flags verdict **"qty_over_receipt"** / **"qty_over_order"**:
   - Payable quantity is capped at 20 units ($1,000.00).
   - Overbilled quantity (10 units = $500.00) is placed on financial hold.
4. Open `/o/northside/match`:
   - Line display shows: `Invoiced: 30, Received: 100, Already invoiced: 80`.
   - Visual progress bar indicates order consumption limit reached.
   - Prevents duplicate or fraudulent double-billing across multiple partial invoices.

---

## Scenario 5: Altered Format / Changed Remit Bank Details Fraud

### Business Context
An invoice is received matching an existing vendor's recurring invoice pattern and PO number, but the remittance routing/account number or IBAN has been altered to a fraudulent account not matching the W-9 on file.

### Execution Steps
1. In `services/core/tests/domain/test_stage2_financial_matching.py::test_fraud_altered_bank_details_triggers_controller_hold`, the screening engine evaluates `FraudInputs`:
   - `bank_mismatch_w9`: Weight 0.50 (bank account differs from verified W-9).
   - `altered_bank_details`: Weight 0.60 (duplicate pattern with changed bank details).
   - Total score: `1.00` (exceeds the 0.70 risk hold threshold).
2. The workflow triggers an immediate **Payment Block Hold**:
   - Exception type: `new_vendor_screen`.
   - Reason: *"Bank details differ from the W-9 on file · Altered banking details on recurring invoice pattern"*.
3. Segregation of Duties Enforcement:
   - AP Clerk and AP Manager action buttons are **disabled** (read-only warning displayed).
   - The hold is strictly routed to the **Controller** role for mandatory phone callback verification before funds can be released.
   - All attempts and state transitions are recorded in the append-only SHA-256 audit chain.
