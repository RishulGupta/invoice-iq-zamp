"""Render live-upload invoice PDFs whose purchase orders are in the demo seed."""

import sys
from argparse import ArgumentParser
from datetime import date
from decimal import Decimal
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas


def render(path: Path, lines: list[str]) -> None:
    pdf = Canvas(str(path), invariant=True)
    pdf.setFont("Courier", 11)
    for index, line in enumerate(lines):
        pdf.drawString(54, 755 - 23 * index, line)
    pdf.save()


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "services" / "core"))
    from app.demo.corpus import build_catalog, hero_docs

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--day", type=date.fromisoformat, default=date.today())
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "out" / "mvp")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    docs = {d.hero: d for d in hero_docs(build_catalog(args.day), args.day) if d.po}
    cases = (
        ("01-matched.pdf", "BD-104882", "MATCH", Decimal(0)),
        ("02-price-variance.pdf", "PS-88214", "VAR", Decimal("0.44")),
        ("03-missing-number.pdf", "BD-104882", None, Decimal(0)),
    )
    for filename, hero, tag, markup in cases:
        doc = docs[hero]
        assert doc.po is not None
        line = doc.po["lines"][0]
        quantity = Decimal(line["qty"])
        unit = Decimal(line["unit_price"]) + markup
        total = quantity * unit
        description = line["description"].replace("\u00d7", "x")
        number = [f"Invoice Number: MVP-{tag}-{args.day:%Y%m%d}"] if tag else []
        render(args.out / filename, [
            doc.truth["vendor_name"], "INVOICE", *number,
            f"Invoice Date: {args.day.isoformat()}",
            f"PO Number: {doc.po['po_number']}", "Bill To: Northside Restaurant Group",
            f"Payment Terms: {doc.truth['terms']}", "Currency: USD", "",
            "Description                         Qty  UOM  Unit price  Amount",
            f"{description:<35} {quantity:g} {line['uom']}  ${unit:.2f}  ${total:.2f}",
            "", f"Subtotal: ${total:.2f}", "Sales Tax: $0.00", f"Grand Total: ${total:.2f}",
        ])
        print(args.out / filename)


if __name__ == "__main__":
    main()
