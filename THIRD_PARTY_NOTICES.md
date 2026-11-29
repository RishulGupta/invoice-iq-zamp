# Third-Party Notices & Upstream Attribution

This project (**InvoiceIQ**) builds directly upon **Ledgic** and selectively evaluates reference patterns from three open-source repositories located in `_reference_repos/` (git-ignored and excluded from application runtime). All upstream copyright notices and license terms are preserved below.

---

## 1. Primary Base Application

### Ledgic
- **Repository:** https://github.com/alihdrndm/ledgic
- **Upstream Commit (Stage 0 baseline):** `9b7e63791fcbd2c7e794b625b642e0850c7c4f37` (`2026-11-25 23:52:09 +0500`)
- **License:** MIT License (`LICENSE`)
- **Copyright:** `Copyright (c) 2026 Ali Haider Nadeem`
- **Role in InvoiceIQ:** Primary full-stack application (`apps/web/`, `services/core/`, `supabase/`, `contracts/`, `tools/`, `packages/db-types/`, `docs/`).

<details>
<summary>Upstream MIT License text (from <code>LICENSE</code>)</summary>

```text
MIT License

Copyright (c) 2026 Ali Haider Nadeem

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

</details>

---

## 2. Reference Repositories (`_reference_repos/`, Read-Only Evaluation)

### A. invoice-to-pay-agent
- **Repository:** https://github.com/mshojaei77/invoice-to-pay-agent
- **Upstream Commit:** `98658e583f72dfa4edeaf4fa4eb534a716e71d73` (`2026-06-29 15:42:08 +0330`)
- **License:** MIT License (`_reference_repos/invoice-to-pay-agent/LICENSE`)
- **Copyright:** `Copyright (c) 2026 mshojaei77`
- **Stage 0 Integration Status:** Evaluated only; **no source files copied into runtime in Stage 0**.
- **Candidate Reusable Modules for Later Stages (with attribution required if ported):**
  - `app/services/parser.py`, `app/services/parser_router.py`, `app/schemas/parsed_document.py` — non-LLM PDF parser adapter abstraction (`LiteParseAdapter` / `DoclingAdapter`) and confidence/complexity escalation routing.
  - `app/services/validation.py` — IBAN and VAT format validators.
  - `app/services/csv_export.py` — deterministic flattened `field,value` ERP CSV export utility.

### B. invoice-processing-ap-automation
- **Repository:** https://github.com/rishibhor326-lgt/invoice-processing-ap-automation
- **Upstream Commit:** `ff2e3e4d06bde22432db452bba5ecf039d473396` (`2026-09-09 00:40:52 +0530`)
- **License:** MIT License (`_reference_repos/invoice-processing-ap-automation/LICENSE`)
- **Copyright:** `Copyright (c) 2026 Rishi Bhor`
- **Stage 0 Integration Status:** Evaluated only; **no source files copied into runtime in Stage 0**.
- **Candidate Reusable Modules/Patterns for Later Stages (with attribution required if ported):**
  - `src/extractor.py` — local `pdfplumber` digital-PDF text/regex extraction fallback pattern (useful for zero-cost unfamiliar PDF intake when `LLM_MODE=fixture` or no API key is configured).
  - `src/validator.py` & `src/edge_cases.py` — structured `severity / category / message / action` flag taxonomy and cross-invoice anomaly patterns (duplicate line items, round-amount and vendor-concentration alerts).
  - `src/report.py` — standalone HTML/CSV/JSON batch AP summary export pattern.

### C. SmartAP
- **Repository:** https://github.com/Johnny-Poon/SmartAP
- **Upstream Commit:** `1e3695a1ab0d6b1b371663a632678793270f56db` (`2026-03-01 00:42:34 +0000`)
- **License Verification Warning:** **No root `LICENSE` or `LICENSE.md` file exists in the repository.** `README.md` (lines 3, 356–382) contains an MIT badge and an inline MIT text block naming `Copyright (c) 2026 SmartAP Contributors`, while `frontend/package.json` and `e2e/package.json` declare `"private": true` without a `"license"` field.
- **Stage 0 Integration Status:** Evaluated only; **no code copied**. Because no dedicated `LICENSE` file is present in the repository root, InvoiceIQ will **not** copy source files from `SmartAP` unless upstream adds an unambiguous `LICENSE` file; only clean-room architectural ideas (e.g., runtime-configurable risk/matching policy UI, circuit breaker for external providers, transaction-isolated event telemetry) are referenced.

---

## 3. Runtime & Package Dependencies

Ledgic's Node.js (`apps/web`, `packages/db-types` via `pnpm-lock.yaml`) and Python (`services/core` via `uv.lock`) transitive dependencies retain their respective upstream licenses in `node_modules/` and `.venv/`.
