"""ERP Export Payloads (QuickBooks Bill / NetSuite VendorBill format and CSV generator)."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from typing import Any


def invoice_to_quickbooks_bill(inv: dict[str, Any], lines: list[dict[str, Any]], vendor: dict[str, Any] | None) -> dict[str, Any]:
    """Format invoice into a canonical QuickBooks Bill JSON payload."""
    qb_lines = []
    for ln in lines:
        qb_lines.append({
            "DetailType": "AccountBasedExpenseLineDetail",
            "Amount": float(ln.get("amount") or 0.0),
            "Description": ln.get("description", ""),
            "AccountBasedExpenseLineDetail": {
                "AccountRef": {
                    "value": str(ln.get("gl_account_id") or "2000"),
                    "name": ln.get("gl_account_code") or "Accounts Payable",
                },
                "TaxCodeRef": {"value": "NON"},
                "BillableStatus": "NotBillable",
            },
            "CustomField": [
                {"Name": "Qty", "StringValue": str(ln.get("qty") or "1")},
                {"Name": "UnitPrice", "StringValue": str(ln.get("unit_price") or "0")},
                {"Name": "PoLineRef", "StringValue": str(ln.get("po_line_id") or "")},
            ],
        })

    return {
        "DocNumber": inv.get("invoice_number", ""),
        "TxnDate": str(inv.get("invoice_date") or ""),
        "DueDate": str(inv.get("due_date") or ""),
        "TotalAmt": float(inv.get("total") or 0.0),
        "CurrencyRef": {"value": inv.get("currency") or "USD"},
        "VendorRef": {
            "value": str(inv.get("vendor_id") or ""),
            "name": (vendor or {}).get("display_name") or inv.get("extracted_vendor") or "",
        },
        "PrivateNote": f"Processed touchlessly by InvoiceIQ. Document hash: {inv.get('sha256', '')[:16]}...",
        "Line": qb_lines,
        "CustomFields": {
            "InvoiceIQ_Status": inv.get("status", "approved"),
            "PayableAmount": float(inv.get("approved_amount") or inv.get("total") or 0.0),
            "HoldAmount": float(inv.get("hold_amount") or 0.0),
            "DocConfidence": float(inv.get("doc_confidence") or 1.0),
        },
    }


def invoice_to_netsuite_bill(inv: dict[str, Any], lines: list[dict[str, Any]], vendor: dict[str, Any] | None) -> dict[str, Any]:
    """Format invoice into a canonical NetSuite VendorBill JSON payload."""
    ns_items = []
    for ln in lines:
        ns_items.append({
            "line": ln.get("line_no", 1),
            "description": ln.get("description", ""),
            "quantity": float(ln.get("qty") or 1.0),
            "rate": float(ln.get("unit_price") or 0.0),
            "amount": float(ln.get("amount") or 0.0),
            "account": ln.get("gl_account_code") or "Accounts Payable",
            "poLine": str(ln.get("po_line_id") or ""),
        })

    return {
        "recordType": "vendorBill",
        "entity": {
            "id": str(inv.get("vendor_id") or ""),
            "name": (vendor or {}).get("display_name") or inv.get("extracted_vendor") or "",
        },
        "tranId": inv.get("invoice_number", ""),
        "tranDate": str(inv.get("invoice_date") or ""),
        "dueDate": str(inv.get("due_date") or ""),
        "userTotal": float(inv.get("total") or 0.0),
        "currency": inv.get("currency") or "USD",
        "memo": f"InvoiceIQ autonomous AP post (SHA: {inv.get('sha256', '')[:16]})",
        "itemList": {"item": ns_items},
        "controls": {
            "matchVerdict": inv.get("match_verdict", "clean"),
            "fraudScore": float(inv.get("fraud_score") or 0.0),
            "auditVerified": True,
        },
    }


def invoices_to_csv(rows: list[dict[str, Any]]) -> str:
    """Generate ERP bulk bills import CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Invoice_ID",
        "Invoice_Number",
        "Vendor_Name",
        "Vendor_Tax_ID",
        "Invoice_Date",
        "Total_Amount",
        "Currency",
        "Approved_Pay_Amount",
        "Hold_Amount",
        "Status",
        "ERP_Ref",
        "Lines_Count",
        "Doc_Confidence",
        "Audit_SHA256",
    ])
    for r in rows:
        writer.writerow([
            r.get("id", ""),
            r.get("invoice_number", ""),
            r.get("vendor_name", ""),
            r.get("vendor_tax_id", ""),
            str(r.get("invoice_date") or ""),
            str(r.get("total") or "0.00"),
            r.get("currency", "USD"),
            str(r.get("approved_amount") or r.get("total") or "0.00"),
            str(r.get("hold_amount") or "0.00"),
            r.get("status", ""),
            r.get("erp_ref", ""),
            str(r.get("line_count", 0)),
            str(r.get("doc_confidence", "1.000")),
            r.get("sha256", ""),
        ])
    return buf.getvalue()
