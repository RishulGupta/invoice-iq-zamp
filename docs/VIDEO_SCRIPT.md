# InvoiceIQ · Zamp PS-1 recording script

Target 4:45. The candidate guide asks for a runnable app and a recording of at most five minutes showing a live happy path and at least one live edge case. Prepare two to four edge cases for the interview. Samples 08–10 stay on the homepage for reviewers. Use the file picker for the recording PDFs below.

**Recording files** are in `tools/corpus/fixtures/qa-invoices`.

- **05 Small price difference**, the happy-path candidate. The bill is USD 26.28. Six boxes are USD 0.01 over the expected rate each, for a USD 0.06 variance. Confirm that PO-BS-2041 still has at least six unbilled boxes available for this line. Samples 01 and 04 already used the same PO and may have changed the available receipt quantities.
- **07 New price exception**, the main edge case. Twelve units at USD 76.00 versus USD 68.40 produces a USD 91.20 rate variance. Use the actual on-screen decision and recommended hold.
- **11 Total does not add up**, the second edge case. The printed total is USD 78.20 and the line total is USD 48.20. Show the arithmetic review reason if the live run confirms it.
- **06 Received quantity exceeded** and **12 Currency mismatch** are backup interview inputs. Sample 13 is an optional OCR example. Verify its live result before relying on it.

| Time | On screen | Say |
| --- | --- | --- |
| 0:00–0:20 | Open **Invoice review**. Point to upload and history. | “Hi, I’m Rishul Gupta. I chose PS-1, invoice processing for accounts payable. InvoiceIQ reads supplier invoices, checks them against purchasing records, and shows which can be posted and which need review.” |
| 0:20–0:35 | Upload **05** manually and click **Process invoice**. | “This is a synthetic supplier PDF. The vendor billed one cent more per box than expected. I’ll show how the workflow handles a small difference.” |
| 0:35–1:05 | Keep the run selected. Follow **Receive → Extract → Validate → Match → Decide**. | “The workflow records the file, reads the supplier and totals, checks required fields, and looks up the purchase order. It then compares each line with what was ordered and received. The outcome depends on those checks and the configured tolerance.” |
| 1:05–1:35 | If posted, show **Posted to sandbox**, the billed and expected rates, then **Sandbox bill**. | “Here’s the six-cent difference across six boxes. It’s within tolerance, so with the other checks passed, the workflow created this sandbox bill. The analyst can still see how the amount was checked.” |
| 1:35–2:30 | Manually upload **07**. While it runs, point to **Match**. Then show the actual decision and line comparison. | “This time the difference is much larger. Twelve units were billed at 76 dollars each against an expected 68 dollars 40. That’s 91 dollars 20 in rate variance. Here’s the review decision and the amount the system recommends holding.” Read the amount only if it appears. |
| 2:30–3:25 | Manually upload **11**. Then expand **Extracted invoice fields** and the relevant **Run activity** item. | “Here the problem is on the invoice itself. The printed total is 78 dollars 20, while the lines add up to 48 dollars 20. The workflow flags the discrepancy so an analyst can check the document before a bill is posted.” Say the final sentence after the review appears. |
| 3:25–4:15 | Open **Run history**, filter **Needs review**, search for 07 or 11, reopen the run. | “An AP analyst can filter the review queue and reopen the evidence behind a decision. Next.js provides the interface, FastAPI runs the Python pipeline, and Supabase stores the documents and run history. A parser reads these PDFs. Explicit rules make the matching and posting decisions.” |
| 4:15–4:45 | Leave the result and history visible. | “The procurement records are synthetic, and the ERP step is sandboxed. For a pilot, I’d connect email intake and an ERP test account, then measure how often invoices need manual correction or review. Thanks.” |

Keep the run open while it advances. If it runs long, show the happy path, 07, and Run history first. Cover 11 if time allows. If 05 goes to review because of receipt availability, use an unused clean fixture backed by a PO line with sufficient receipt quantity for the live happy path. Reuploading an identical PDF opens its original run, even under a different filename. A saved result can explain the evidence, but it cannot stand in for the live happy path.

Submit the public app link and the recording link. Check both in an incognito window.
