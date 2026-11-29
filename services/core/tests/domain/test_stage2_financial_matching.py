"""Stage 2 tests: Financial matching, contract pricing, currency mismatch, and fraud anomaly controls."""

from datetime import date
from decimal import Decimal

from app.domain.duplicates import DupInvoice, DupLine, best_match
from app.domain.fraud import FraudInputs, bank_fingerprint, screen as fraud_screen
from app.domain.match_engine import ContractPrice, MatchLineInput, match_invoice, match_line
from app.domain.validators import validate_currency_code, validate_iban, validate_tax_id


def test_iban_validation_mod97() -> None:
    # Valid German IBAN
    valid_de = "DE89 3704 0044 0532 0130 00"
    ok, err = validate_iban(valid_de)
    assert ok is True
    assert err is None

    # Invalid checksum (tampered digit)
    invalid_de = "DE89 3704 0044 0532 0130 01"
    ok, err = validate_iban(invalid_de)
    assert ok is False
    assert "failed checksum" in (err or "")

    # Invalid country length
    short_de = "DE89 3704 0044"
    ok, err = validate_iban(short_de)
    assert ok is False
    assert "Invalid IBAN length" in (err or "")


def test_tax_id_validation() -> None:
    # Valid US EIN
    assert validate_tax_id("12-3456789", "US")[0] is True
    assert validate_tax_id("123456789", "US")[0] is True
    assert validate_tax_id("123-45", "US")[0] is False

    # Valid EU VAT
    assert validate_tax_id("DE123456789", "EU")[0] is True
    assert validate_tax_id("GB999999973", "EU")[0] is True
    assert validate_tax_id("INVALID", "EU")[0] is False


def test_currency_code_validation() -> None:
    assert validate_currency_code("USD") is True
    assert validate_currency_code("EUR") is True
    assert validate_currency_code("GBP") is True
    assert validate_currency_code("XYZ") is False


def test_three_way_match_with_tolerance() -> None:
    # 10 units at $10.00 = $100.00 expected.
    # Invoiced at $10.15 = $101.50 (+$1.50 is +1.5%, which is within default 2% / $25 tolerance).
    line = MatchLineInput.of(
        line_no=1,
        description="Atlantic Salmon",
        qty=10,
        unit_price="10.15",
        amount="101.50",
        po_unit_price="10.00",
        po_qty=10,
        grn_qty=10,
    )
    res = match_line(line, invoice_date=date(2026, 11, 29), pct=Decimal("0.02"), abs_amount=Decimal("25.00"))
    assert res.verdict == "matched"
    assert res.verified is True
    assert res.hold_amount == Decimal("0")

    # Invoiced at $11.00 = $110.00 (+$10.00 is +10%, exceeds 2% tolerance).
    line_fail = MatchLineInput.of(
        line_no=1,
        description="Atlantic Salmon",
        qty=10,
        unit_price="11.00",
        amount="110.00",
        po_unit_price="10.00",
        po_qty=10,
        grn_qty=10,
    )
    res_fail = match_line(line_fail, invoice_date=date(2026, 11, 29), pct=Decimal("0.02"), abs_amount=Decimal("25.00"))
    assert res_fail.verdict == "price_variance"
    assert res_fail.verified is False
    assert res_fail.hold_amount == Decimal("10.00")
    assert "over PO" in (res_fail.reason or "")


def test_contract_price_override() -> None:
    # PO says $15.00, but active contract on invoice date says $12.00
    contract = ContractPrice(
        unit_price=Decimal("12.00"),
        clause_ref="4.2",
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
    )
    line = MatchLineInput.of(
        line_no=1,
        description="Pacific Halibut",
        qty=10,
        unit_price="15.00",
        amount="150.00",
        po_unit_price="15.00",
        po_qty=10,
        grn_qty=10,
        contract_prices=[contract],
    )
    res = match_line(line, invoice_date=date(2026, 11, 29))
    # Should evaluate against contract price ($12.00), not PO ($15.00)
    assert res.expected_source == "contract"
    assert res.expected_unit == Decimal("12.00")
    assert res.verdict == "price_variance"
    assert res.hold_amount == Decimal("30.00")  # (15 - 12) * 10
    assert "over contract" in (res.reason or "")


def test_split_invoice_prior_billed_quantity_cap() -> None:
    # PO has 100 units total.
    # Prior invoices already billed 80 units.
    # Current invoice bills 30 units (80 + 30 = 110 > 100).
    line = MatchLineInput.of(
        line_no=1,
        description="Organic Beef Tenderloin",
        qty=30,
        unit_price="50.00",
        amount="1500.00",
        po_unit_price="50.00",
        po_qty=100,
        grn_qty=100,
        prior_invoiced_qty=80,
    )
    res = match_line(line, invoice_date=date(2026, 11, 29))
    assert res.verdict == "qty_over_receipt"
    assert res.qty is not None
    assert res.qty.payable_qty == Decimal("20")  # Only 20 units remaining
    assert res.hold_amount == Decimal("500.00")  # 10 units over order * $50.00
    assert "already invoiced" in (res.reason or "")


def test_fraud_altered_bank_details_triggers_controller_hold() -> None:
    w9_fp = bank_fingerprint("021000021", "111222333")
    attacker_fp = bank_fingerprint("026009593", "999888777")

    # Established vendor with PO, but bank account has been altered
    res = fraud_screen(
        FraudInputs(
            amount=Decimal("15000.00"),
            vendor_age_days=365,
            has_po=True,
            invoice_bank_fingerprint=attacker_fp,
            w9_bank_fingerprint=w9_fp,
            remit_address_new=False,
            altered_bank_details=True,
            tax_id_mismatch=False,
        )
    )
    # bank_mismatch_w9 (0.50) + altered_bank_details (0.60) = 1.00 (score >= 0.70 hold)
    assert res.score == Decimal("1.00")
    assert res.hold is True
    signal_names = [s.signal for s in res.signals]
    assert "bank_mismatch_w9" in signal_names
    assert "altered_bank_details" in signal_names
