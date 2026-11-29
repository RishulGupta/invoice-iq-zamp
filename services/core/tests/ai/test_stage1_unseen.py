"""Stage 1 end-to-end tests on original unseen synthetic invoices, OCR, adversarial guards & ground truth."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from app.ai.extraction import ExtractionUnavailable, extract_document
from app.ai.gateway import LlmGateway
from app.ai.parsers import parse_document_bytes
from app.domain.gate import LineAmounts, check_arithmetic, evaluate_gate

from ..fixtures.unseen_invoices.generator import build_unseen_dataset, render_invoice_pdf_bytes
from .conftest import MemoryBudgetStore, make_settings


def _val(result: Any, field: str) -> str | None:
    fv = getattr(result, field)
    return fv.value


def _norm_compare(field: str, extracted: str | None, expected: Any) -> bool:
    if extracted is None:
        return False
    if isinstance(expected, Decimal):
        try:
            return Decimal(extracted) == expected
        except Exception:
            return False
    return extracted.strip().lower() == str(expected).strip().lower()


async def test_unseen_ground_truth_accuracy_and_missing_fields() -> None:
    """Measure real PDF/RapidOCR field extraction accuracy against original unseen invoices."""
    cases = build_unseen_dataset()
    gw = LlmGateway(
        make_settings(llm_mode="fixture", allow_fixture_extraction=False, openai_api_key="", gemini_api_key=""),
        MemoryBudgetStore(),
    )

    total_checked = 0
    total_correct = 0

    for case in cases:
        outcome = await extract_document(
            [case.raw_bytes],
            mime=case.mime,
            gateway=gw,
            allow_fixture=False,
            allow_parser_fallback=True,
        )
        res = outcome.result
        assert outcome.mode == "live"
        assert outcome.model and outcome.model.startswith("parser:")

        # Missing fields must remain explicitly null with confidence=0.0 and bbox=None (never invented).
        for missing in case.absent_fields:
            fv = getattr(res, missing)
            assert fv.value is None, f"{case.case_id}.{missing} invented {fv.value!r}"
            assert fv.confidence == 0.0
            assert fv.bbox is None

        # Any bbox reported must be genuine 0..1 coordinates on a real page.
        for fname in ("vendor_name", "invoice_number", "total"):
            fv = getattr(res, fname)
            if fv.bbox is not None:
                assert 1 <= fv.bbox.page <= 10
                assert 0.0 <= fv.bbox.x <= 1.0 and 0.0 <= fv.bbox.y <= 1.0
                assert 0.0 <= fv.bbox.w <= 1.0 and 0.0 <= fv.bbox.h <= 1.0

        # Prompt injection banner triggers explicit warning without altering extracted numeric total.
        if case.expect_injection:
            assert any(w.startswith("prompt_injection_detected:") for w in outcome.warnings)
            assert Decimal(res.total.value or "0") == Decimal("1001.00")

        # Count field accuracy across ground-truth expectations.
        for key, expected in case.ground_truth.items():
            total_checked += 1
            if key == "line_count":
                if len(res.lines) == expected:
                    total_correct += 1
            else:
                if _norm_compare(key, _val(res, key), expected):
                    total_correct += 1

    accuracy = total_correct / total_checked
    assert total_checked >= 45
    assert accuracy >= 0.90, f"Unseen ground-truth accuracy {accuracy:.2%} ({total_correct}/{total_checked}) < 90%"


async def test_multipage_and_image_only_scan_routing() -> None:
    """Verify multi-page native PDFs preserve page 2 spans and image-only PDFs route to RapidOCR."""
    cases = {c.case_id: c for c in build_unseen_dataset()}

    multi = parse_document_bytes(cases["multipage_eu"].raw_bytes, "application/pdf", max_pages=10)
    assert multi.source == "native_pdf"
    assert multi.total_pages == 2
    assert any(sp.page == 2 for p in multi.pages for sp in p.spans)

    scanned_pdf = parse_document_bytes(cases["scanned_image_pdf"].raw_bytes, "application/pdf", max_pages=10)
    assert scanned_pdf.source == "ocr"
    assert scanned_pdf.ocr_confidence is not None and scanned_pdf.ocr_confidence > 0.5
    assert "IQ-SCAN-903" in scanned_pdf.full_text


async def test_mutating_pdf_values_changes_extracted_output() -> None:
    """Verify changing actual printed values in two brand-new PDFs changes extracted values."""
    gw = LlmGateway(
        make_settings(llm_mode="fixture", allow_fixture_extraction=False),
        MemoryBudgetStore(),
    )
    pdf_a = render_invoice_pdf_bytes(
        vendor_name="Aperture Metrology Inc.",
        invoice_number="MUT-101",
        po_reference="PO-MUT-1",
        lines=[("Optical Micrometer", "2", "ea", "125.00", "250.00")],
        subtotal="250.00",
        discount="10.00",
        tax="20.00",
        freight="15.00",
        total="275.00",
    )
    pdf_b = render_invoice_pdf_bytes(
        vendor_name="BorealCryo Biotech Ltd.",
        invoice_number="MUT-202",
        po_reference="PO-MUT-9",
        lines=[("Cryo Storage Rack", "5", "ea", "90.00", "450.00")],
        subtotal="450.00",
        discount="25.00",
        tax="34.00",
        freight="0.00",
        total="459.00",
    )

    out_a = await extract_document([pdf_a], mime="application/pdf", gateway=gw, allow_fixture=False)
    out_b = await extract_document([pdf_b], mime="application/pdf", gateway=gw, allow_fixture=False)

    assert out_a.result.invoice_number.value == "MUT-101"
    assert out_b.result.invoice_number.value == "MUT-202"
    assert out_a.result.vendor_name.value == "Aperture Metrology Inc."
    assert out_b.result.vendor_name.value == "BorealCryo Biotech Ltd."
    assert Decimal(out_a.result.total.value or "0") == Decimal("275.00")
    assert Decimal(out_b.result.total.value or "0") == Decimal("459.00")
    assert Decimal(out_a.result.discount.value or "0") == Decimal("10.00")
    assert Decimal(out_b.result.discount.value or "0") == Decimal("25.00")


def test_decimal_arithmetic_with_discount() -> None:
    """Verify independent Decimal recalculation subtracts discounts accurately."""
    lines = [
        LineAmounts.of("4", "150.00", "600.00"),
        LineAmounts.of("10", "25.00", "250.00"),
        LineAmounts.of("1", "100.00", "100.00"),
    ]
    arith = check_arithmetic(lines, discount="50.00", tax="76.00", freight="25.00", total="1001.00")
    assert arith.passes
    assert arith.total_delta == Decimal("0.00")

    gate = evaluate_gate(
        {"vendor_name": 0.96, "invoice_number": 0.96, "invoice_date": 0.95, "total": 0.95},
        lines=lines,
        discount="50.00",
        tax="76.00",
        freight="25.00",
        total="1001.00",
    )
    assert gate.passes


async def test_fixture_disabled_in_submission_mode() -> None:
    """When allow_fixture_extraction is False, caller fixtures/heroes are never returned."""
    gw = LlmGateway(make_settings(llm_mode="fixture", allow_fixture_extraction=False), MemoryBudgetStore())
    with pytest.raises(ExtractionUnavailable):
        await extract_document(
            [b"not-a-pdf-or-image"],
            mime="image/png",
            fixture={"invoice_number": {"value": "FAKE", "confidence": 1.0, "bbox": None}},
            hero="PS-88214",
            gateway=gw,
            allow_fixture=False,
        )
