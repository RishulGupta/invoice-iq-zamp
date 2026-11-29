# InvoiceIQ submission walkthrough

Keep the video under five minutes. Open the reviewer URL you will submit. Have the three PDFs from the README ready in your file picker. Run the live browser test before recording. Use the values shown by your actual run.

| Time | Show | Explain |
|---|---|---|
| 0:00 to 0:35 | InvoiceIQ home page | "I'm Rishul Gupta. InvoiceIQ takes a supplier invoice, checks it against procurement records, and shows the evidence behind its decision." |
| 0:35 to 1:40 | Upload `01-matched.pdf`. Open its activity and decision panels. | Point out the extracted amount, the matched PO, the receipt reference, and the sandbox bill. Explain that local PDF extraction reads the document and deterministic rules make the payment decision. |
| 1:40 to 2:15 | Submit `01-matched.pdf` again. | Show the duplicate notice and same run number. The file hash prevents a resubmission from creating another run or bill. |
| 2:15 to 3:25 | Upload `02-price-variance.pdf`. | Compare the invoice and expected totals. If the live run confirms it, explain that 200 lb at $4.12 vs. $3.68 creates an $88.00 difference. Show the hold recommendation. |
| 3:25 to 4:20 | Upload `03-missing-number.pdf`. | Show the missing invoice number and the review decision. The pipeline parks until an authorized clerk confirms the missing data. |
| 4:20 to 4:50 | Return to history and reopen a result. | Show how a reviewer can revisit the decision and its evidence. Mention the synthetic procurement data and sandbox ERP. |

Check both links in a private browser window before submitting. The app link should open the reviewer demo and the recording link should play without requesting access.
