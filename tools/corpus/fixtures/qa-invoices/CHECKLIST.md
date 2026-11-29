# InvoiceIQ extra test invoices

Use the November 29, 2026 Northside demo seed. These are synthetic files. Upload them individually. Earlier posted invoices on the same PO lines can affect receipt balances. Reupload 04 if you also want to check exact-file duplicate detection.

| File | What to check |
|---|---|
| 04-clean-multi-line.pdf | Clean three-way match for $102.77 on a fresh receipt balance. |
| 05-small-price-difference.pdf | Tolerance check. Six boxes billed $0.01 higher each, for a $0.06 difference. |
| 06-received-quantity-exceeded.pdf | Quantity review. The invoice bills 11 units against four received. |
| 07-new-price-exception.pdf | Price variance. Twelve units at $76.00 vs. $68.40 gives a $91.20 difference. |
| 08-unknown-po-reference.pdf | Check whether the unknown PO is surfaced and whether a candidate match is proposed. |
| 09-po-number-omitted.pdf | Check missing PO handling and any candidate match. |
| 10-missing-invoice-date.pdf | Extraction review. The invoice date is absent. |
| 11-total-does-not-add-up.pdf | Arithmetic review. The grand total is $30.00 above the line total with no tax or freight. |
| 12-currency-mismatch.pdf | The invoice states EUR and the seeded PO is USD. Check how the app handles the currency mismatch. |
| 13-image-only-scan.pdf | Check the OCR fields and confidence, then inspect the resulting decision or review reason. |

These are test targets. The parser was checked for the nine text PDFs. The tenth PDF was verified to be image-only. Live app decisions were not exercised.
