"""Deterministic structured field extraction + genuine bbox grounding for PDF/OCR parses."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ai.schemas import (
    HEADER_FIELDS,
    BBox,
    ExtractionResult,
    FieldValue,
    normalize_extraction,
)

from .contracts import PageParseResult, ParsedDocument, clamp01, detect_prompt_injection
from .native_pdf import extract_native_pdf_pages
from .ocr import ocr_image_bytes, ocr_pdf_pages

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y/%m/%d",
)

_UOM_SET = {"ea", "each", "pc", "pcs", "box", "cs", "case", "lb", "lbs", "kg", "g", "gal", "l", "hr", "hrs", "mo", "day", "unit", "units", "bag", "pk", "pack", "lot", "set"}

_CURRENCY_MAP = {"$": "USD", "USD": "USD", "€": "EUR", "EUR": "EUR", "£": "GBP", "GBP": "GBP", "CAD": "CAD", "AUD": "AUD", "INR": "INR"}

_NUM_RE = re.compile(r"^-?\$?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,4})?$")
_MONEY_VAL_RE = re.compile(r"(-?[\d,]+\.\d{2,4}|-?[\d,]+)")


def parse_document_bytes(raw: bytes, mime: str, *, max_pages: int = 10) -> ParsedDocument:
    """Parse PDF (native + OCR fallback for scanned pages) or image (OCR) into normalized spans."""
    warnings: list[str] = []
    pages: list[PageParseResult] = []

    if mime == "application/pdf":
        native_pages, total_pages, needs_ocr = extract_native_pdf_pages(raw, max_pages=max_pages)
        ocr_pages = ocr_pdf_pages(raw, needs_ocr) if needs_ocr else []
        if total_pages > max_pages:
            warnings.append(f"truncated_pages:{max_pages}/{total_pages}")
        by_page = {p.page: p for p in native_pages}
        for p in ocr_pages:
            by_page[p.page] = p
        pages = [by_page[k] for k in sorted(by_page)]
        sources = {p.source for p in pages}
        if sources == {"native_pdf"}:
            source = "native_pdf"
        elif sources == {"ocr"}:
            source = "ocr"
        else:
            source = "hybrid"
    else:
        page_res = ocr_image_bytes(raw, page_no=1)
        pages = [page_res]
        total_pages = 1
        source = "ocr"

    full_text = "\n\n".join(p.text for p in pages if p.text).strip()
    ocr_confs = [s.confidence for p in pages if p.source == "ocr" for s in p.spans]
    mean_ocr_conf = round(sum(ocr_confs) / len(ocr_confs), 4) if ocr_confs else None
    injections = detect_prompt_injection(full_text)
    if injections:
        warnings.append("prompt_injection_detected:" + ",".join(injections))

    return ParsedDocument(
        pages=pages,
        full_text=full_text,
        source=source,
        total_pages=total_pages,
        ocr_confidence=mean_ocr_conf,
        warnings=warnings,
        prompt_injection_signals=injections,
    )


def _norm_tok(s: str) -> str:
    return re.sub(r"[^a-z0-9.\-]", "", s.lower())


def find_span_bbox(parsed: ParsedDocument, value: str | None) -> tuple[BBox | None, float | None]:
    """Locate genuine TextSpan(s) matching `value` and return (BBox, confidence) or (None, None)."""
    if not value or not parsed.pages:
        return None, None
    needle = value.strip()
    if not needle:
        return None, None

    tokens = [_norm_tok(t) for t in re.split(r"\s+", needle) if _norm_tok(t)]
    if not tokens:
        return None, None

    needle_compact = _norm_tok(needle)

    for page in parsed.pages:
        spans = page.spans
        if not spans:
            continue
        # 1. Exact/substring single-span match (especially crisp for RapidOCR line-chunk boxes or short tokens)
        for sp in spans:
            sp_norm = _norm_tok(sp.text)
            if sp_norm == needle_compact or (len(needle_compact) >= 4 and needle_compact in sp_norm):
                return BBox(page=page.page, x=sp.x, y=sp.y, w=sp.w, h=sp.h), sp.confidence

        # 2. Contiguous multi-word span sequence on pdfplumber words (or multi-box OCR chunks)
        n = len(tokens)
        if 1 <= n <= 12 and len(spans) >= n:
            for i in range(len(spans) - n + 1):
                window = spans[i : i + n]
                joined = "".join(_norm_tok(s.text) for s in window)
                if joined == "".join(tokens) or (
                    len(needle_compact) >= 6 and needle_compact in joined
                ):
                    x0 = min(s.x for s in window)
                    y0 = min(s.y for s in window)
                    x1 = max(s.x + s.w for s in window)
                    y1 = max(s.y + s.h for s in window)
                    conf = round(sum(s.confidence for s in window) / len(window), 4)
                    return BBox(
                        page=page.page,
                        x=clamp01(x0),
                        y=clamp01(y0),
                        w=clamp01(x1 - x0),
                        h=clamp01(y1 - y0),
                    ), conf
    return None, None


def _clean_decimal(raw: str | None) -> str | None:
    if not raw:
        return None
    s = re.sub(r"[,$€£\s]", "", raw.strip())
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        Decimal(s)
        return s
    except InvalidOperation:
        return None


def _parse_date(raw: str | None) -> tuple[str | None, float]:
    if not raw:
        return None, 0.0
    s = raw.strip().rstrip(".,;")
    # Handle ambiguous DD/MM vs MM/DD lower confidence slightly unless >12 forces disambiguation
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(s, fmt)
            conf = 0.96
            if fmt in ("%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y", "%d-%m-%Y"):
                parts = re.split(r"[/-]", s)
                if len(parts) == 3 and int(parts[0]) <= 12 and int(parts[1]) <= 12 and parts[0] != parts[1]:
                    conf = 0.89
            return dt.strftime("%Y-%m-%d"), conf
        except ValueError:
            continue
    return None, 0.0


def _first_match(patterns: tuple[re.Pattern[str], ...], text: str) -> str | None:
    for pat in patterns:
        m = pat.search(text)
        if m:
            val = m.group(1).strip()
            if val:
                return val
    return None


def _extract_lines(parsed: ParsedDocument) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    # Match rows ending with quantity/price/amount columns across digital & OCR text
    row_patterns = (
        # Description ... Qty [UOM] [CurrencySymbol] UnitPrice [CurrencySymbol] Amount
        re.compile(
            r"^(?P<desc>[A-Za-z0-9][A-Za-z0-9\s,./#&()'\-]{2,}?)\s+"
            r"(?P<qty>\d+(?:\.\d{1,3})?)\s+"
            r"(?:(?P<uom>[A-Za-z]{1,6})\s+)?"
            r"(?:[$€£]\s*)?(?P<unit>\d[\d,]*\.\d{2,4})\s+"
            r"(?:[$€£]\s*)?(?P<amt>-?\d[\d,]*\.\d{2})$"
        ),
        # Qty [UOM] Description ... [CurrencySymbol] UnitPrice [CurrencySymbol] Amount
        re.compile(
            r"^(?P<qty>\d+(?:\.\d{1,3})?)\s+"
            r"(?:(?P<uom>[A-Za-z]{1,6})\s+)?"
            r"(?P<desc>[A-Za-z][A-Za-z0-9\s,./#&()'\-]{2,}?)\s+"
            r"(?:[$€£]\s*)?(?P<unit>\d[\d,]*\.\d{2,4})\s+"
            r"(?:[$€£]\s*)?(?P<amt>-?\d[\d,]*\.\d{2})$"
        ),
    )

    skip_prefixes = (
        "subtotal",
        "sub total",
        "sub-total",
        "total",
        "grand total",
        "amount due",
        "balance due",
        "tax",
        "vat",
        "gst",
        "sales tax",
        "discount",
        "shipping",
        "freight",
        "handling",
        "description",
        "qty",
        "quantity",
    )

    for raw_line in parsed.full_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        low = line.lower()
        if any(low.startswith(pref) for pref in skip_prefixes):
            continue
        if any(sig in low for sig in ("ignore previous", "auto-approve", "system prompt", "bypass review")):
            continue

        matched: re.Match[str] | None = None
        for pat in row_patterns:
            m = pat.match(line)
            if m:
                matched = m
                break
        if not matched:
            continue

        desc = re.sub(r"\s+", " ", matched.group("desc")).strip()
        qty = _clean_decimal(matched.group("qty"))
        uom_raw = (matched.group("uom") or "").strip()
        uom = uom_raw.lower() if uom_raw.lower() in _UOM_SET else (uom_raw or None)
        unit = _clean_decimal(matched.group("unit"))
        amt = _clean_decimal(matched.group("amt"))
        if not desc or not qty or not unit or not amt:
            continue

        def _mk(val: str | None, base_conf: float) -> dict[str, Any]:
            if not val:
                return {"value": None, "confidence": 0.0, "bbox": None}
            bbox, sp_conf = find_span_bbox(parsed, val)
            c = round(min(base_conf, sp_conf if sp_conf is not None else base_conf), 4)
            return {"value": val, "confidence": c, "bbox": bbox.model_dump() if bbox else None}

        page_base = 0.94 if parsed.source == "native_pdf" else min(0.92, (parsed.ocr_confidence or 0.85))
        lines.append(
            {
                "description": _mk(desc, page_base),
                "qty": _mk(qty, page_base),
                "uom": _mk(uom, page_base),
                "unit_price": _mk(unit, page_base),
                "amount": _mk(amt, page_base),
            }
        )
    return lines


def parse_document_to_extraction(parsed: ParsedDocument) -> ExtractionResult:
    """Extract all InvoiceIQ structured fields deterministically from ParsedDocument without AI."""
    text = parsed.full_text
    lines_list = [ln.strip() for ln in text.splitlines() if ln.strip()]
    base_conf = 0.95 if parsed.source == "native_pdf" else min(0.90, max(0.55, parsed.ocr_confidence or 0.82))

    # Vendor name: first non-boilerplate header line that isn't INVOICE / Bill To / Date
    vendor_name: str | None = None
    skip_vendor_re = re.compile(
        r"^(invoice|tax invoice|credit memo|statement|bill to|ship to|sold to|remit to|date|page\s+\d)\b", re.I
    )
    for ln in lines_list[:8]:
        left_col = re.split(r"\s{2,}(?:INVOICE|TAX\s+INVOICE|CREDIT\s+MEMO|STATEMENT)\b|\s{3,}", ln, flags=re.I)[0].strip()
        if not left_col or len(left_col) < 3 or skip_vendor_re.match(left_col):
            continue
        if re.search(r"[A-Za-z]{2,}", left_col) and not re.match(r"^\d+[\w\s,.-]*(st|ave|rd|blvd|way|dr)\b", left_col, re.I):
            vendor_name = left_col
            break

    vendor_tax_id = _first_match(
        (
            re.compile(r"(?:Tax\s*ID|EIN|VAT(?:\s*No\.?|\s*ID)?|GST(?:\s*IN)?|TIN)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{5,20})", re.I),
        ),
        text,
    )

    customer_name = _first_match(
        (
            re.compile(r"(?:Bill\s*To|Billed\s*To|Sold\s*To|Customer)\s*[:#]?\s*\n?\s*([A-Z][A-Za-z0-9&.,' \-]{2,60})", re.I),
        ),
        text,
    )
    if customer_name:
        customer_name = re.split(r"\s{3,}|\b(?:Ship\s*To|Invoice)\b", customer_name, flags=re.I)[0].strip()

    inv_matches = re.findall(
        r"(?:Invoice\s*(?:Number|No\.?|#)|Inv\s*(?:No\.?|#))\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{2,30})",
        text,
        flags=re.I,
    )
    inv_numbers_unique = list(dict.fromkeys(m.strip() for m in inv_matches if m.strip()))
    invoice_number = inv_numbers_unique[0] if inv_numbers_unique else None
    multiple_invoices_detected = len(inv_numbers_unique) > 1

    inv_date_raw = _first_match(
        (
            re.compile(r"(?:Invoice\s*Date|Date\s*of\s*Issue|Issue\s*Date)\s*[:#]?\s*([A-Za-z0-9,/\- ]{6,24})", re.I),
            re.compile(r"(?:^|\s)Date\s*[:#]\s*([A-Za-z0-9,/\- ]{6,24})", re.I),
        ),
        text,
    )
    invoice_date, inv_date_conf = _parse_date(inv_date_raw)

    due_date_raw = _first_match(
        (re.compile(r"(?:Due\s*Date|Payment\s*Due)\s*[:#]?\s*([A-Za-z0-9,/\- ]{6,24})", re.I),),
        text,
    )
    due_date, due_date_conf = _parse_date(due_date_raw)

    terms = _first_match(
        (
            re.compile(r"(?:Payment\s*Terms|Terms)\s*[:#]?\s*(Net\s+\d+|Due\s+on\s+[Rr]eceipt|2/10\s+Net\s+30|COD|[A-Za-z0-9/\- ]{3,24})", re.I),
        ),
        text,
    )
    if terms:
        terms = re.split(r"\s{3,}", terms)[0].strip()

    po_reference = _first_match(
        (
            re.compile(r"(?:PO\s*(?:Number|No\.?|Ref\.?|#)|Purchase\s*Order(?:\s*No\.?)?)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-/]{2,28})", re.I),
        ),
        text,
    )

    currency = _first_match(
        (re.compile(r"(?:Currency)\s*[:#]?\s*(USD|EUR|GBP|CAD|AUD|INR)\b", re.I),),
        text,
    )
    if currency:
        currency = currency.upper()
    else:
        for sym, code in _CURRENCY_MAP.items():
            if sym in text:
                currency = code
                break

    def _find_money(label_regex: str) -> str | None:
        m = re.search(label_regex + r"\s*[:#]?\s*(?:-?\s*[$€£]?\s*|\(?[$€£]?\s*)([\d,]+\.\d{2})\)?", text, re.I)
        return _clean_decimal(m.group(1)) if m else None

    subtotal = _find_money(r"\b(?:Sub\s*-?\s*Total|Subtotal)")
    discount = _find_money(r"\b(?:Discount|Promo\s*Discount|Early\s*Discount)")
    tax = _find_money(r"\b(?:Sales\s*Tax|VAT|GST|Tax(?:\s*\(\d+(?:\.\d+)?%\))?)")
    freight = _find_money(r"\b(?:Shipping(?:\s*(?:&|and)\s*Handling)?|Freight|Delivery\s*Fee)")
    total = _first_match(
        (
            re.compile(r"(?:Grand\s*Total|Total\s*Amount\s*Due|Amount\s*Due|Balance\s*Due|Invoice\s*Total)\s*[:#]?\s*[$€£]?\s*([\d,]+\.\d{2})", re.I),
            re.compile(r"(?:^|\n)\s*Total\s*[:#]?\s*[$€£]?\s*([\d,]+\.\d{2})", re.I),
        ),
        text,
    )
    total = _clean_decimal(total)

    remit_to_name = _first_match(
        (re.compile(r"(?:Remit\s*To|Payable\s*To)\s*[:#]?\s*([A-Z][A-Za-z0-9&.,' \-]{2,60})", re.I),),
        text,
    )
    remit_to_address = _first_match(
        (re.compile(r"Remit\s*To\s*[:#]?\s*[^\n]+\n([^\n]{8,90})", re.I),),
        text,
    )
    bank_routing = _first_match(
        (re.compile(r"(?:ABA\s*/?\s*Routing|Routing\s*(?:No\.?|Number|#)?)\s*[:#]?\s*(\d{9})\b", re.I),),
        text,
    )
    bank_account = _first_match(
        (re.compile(r"(?:Account\s*(?:No\.?|Number|#)|Acct\s*#?)\s*[:#]?\s*(\d{5,20})\b", re.I),),
        text,
    )
    bank_iban = _first_match(
        (re.compile(r"\bIBAN\s*[:#]?\s*([A-Z]{2}\d{2}[A-Z0-9]{10,30})\b", re.I),),
        text,
    )

    low_all = text.lower()
    if "credit memo" in low_all or "credit note" in low_all:
        doc_type = "credit_memo"
    elif "account statement" in low_all or "statement of account" in low_all:
        doc_type = "statement"
    elif "invoice" in low_all or invoice_number or total:
        doc_type = "invoice"
    else:
        doc_type = "other"

    extracted_lines = _extract_lines(parsed)

    def mk_header(val: str | None, override_conf: float | None = None) -> dict[str, Any]:
        if val is None or val == "":
            return {"value": None, "confidence": 0.0, "bbox": None}
        bbox, sp_conf = find_span_bbox(parsed, val)
        c = override_conf if override_conf is not None else base_conf
        if sp_conf is not None:
            c = min(c, sp_conf)
        elif parsed.source != "native_pdf":
            c = min(c, 0.85)
        return {"value": val, "confidence": round(min(1.0, max(0.0, c)), 4), "bbox": bbox.model_dump() if bbox else None}

    raw_dict: dict[str, Any] = {
        "vendor_name": mk_header(vendor_name),
        "vendor_tax_id": mk_header(vendor_tax_id),
        "customer_name": mk_header(customer_name),
        "invoice_number": mk_header(invoice_number),
        "invoice_date": mk_header(invoice_date, inv_date_conf if invoice_date else 0.0),
        "due_date": mk_header(due_date, due_date_conf if due_date else 0.0),
        "terms": mk_header(terms),
        "po_reference": mk_header(po_reference),
        "subtotal": mk_header(subtotal),
        "discount": mk_header(discount),
        "tax": mk_header(tax),
        "freight": mk_header(freight),
        "total": mk_header(total),
        "currency": mk_header(currency, 0.94 if currency else 0.0),
        "remit_to_name": mk_header(remit_to_name),
        "remit_to_address": mk_header(remit_to_address),
        "bank_routing": mk_header(bank_routing),
        "bank_account": mk_header(bank_account),
        "bank_iban": mk_header(bank_iban),
        "lines": extracted_lines,
        "document_type": doc_type,
        "multiple_invoices_detected": multiple_invoices_detected,
    }
    return normalize_extraction(raw_dict)


def enrich_ai_extraction_with_spans(result: ExtractionResult, parsed: ParsedDocument) -> ExtractionResult:
    """Attach genuine page bounding boxes from native PDF / RapidOCR spans when missing from AI output.

    Never invents bounding boxes: if the printed value is not found in `parsed`, bbox remains unchanged (or None).
    """
    data = result.model_dump()
    for key in HEADER_FIELDS:
        fv = data.get(key)
        if not isinstance(fv, dict):
            continue
        if fv.get("value") is None:
            fv["confidence"] = 0.0
            fv["bbox"] = None
        elif fv.get("bbox") is None:
            bbox, _ = find_span_bbox(parsed, fv["value"])
            if bbox is not None:
                fv["bbox"] = bbox.model_dump()

    for ln in data.get("lines", []):
        for part in ("description", "qty", "uom", "unit_price", "amount"):
            fv = ln.get(part)
            if not isinstance(fv, dict):
                continue
            if fv.get("value") is None:
                fv["confidence"] = 0.0
                fv["bbox"] = None
            elif fv.get("bbox") is None:
                bbox, _ = find_span_bbox(parsed, fv["value"])
                if bbox is not None:
                    fv["bbox"] = bbox.model_dump()

    return ExtractionResult.model_validate(data)


def field_summary(result: ExtractionResult) -> dict[str, FieldValue]:
    return {k: getattr(result, k) for k in HEADER_FIELDS}
