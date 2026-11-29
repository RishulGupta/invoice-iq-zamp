"""Real OCR parsing for scanned PDFs and raster images via RapidOCR."""

from __future__ import annotations

import io
import logging
from threading import Lock
from typing import Any

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageOps

from .contracts import PageParseResult, TextSpan, clamp01

log = logging.getLogger("invoice_uploader.ai.parsers.ocr")

_OCR_LOCK = Lock()
_OCR_ENGINE: Any | None = None


def _get_ocr() -> Any:
    global _OCR_ENGINE
    if _OCR_ENGINE is not None:
        return _OCR_ENGINE
    with _OCR_LOCK:
        if _OCR_ENGINE is None:
            from rapidocr_onnxruntime import RapidOCR

            _OCR_ENGINE = RapidOCR()
    return _OCR_ENGINE


def _ocr_pil_image(img: Image.Image, page_no: int) -> PageParseResult:
    rgb = ImageOps.exif_transpose(img).convert("RGB")
    width, height = rgb.size
    arr = np.asarray(rgb)
    engine = _get_ocr()
    raw_res, _ = engine(arr)

    spans: list[TextSpan] = []
    if raw_res:
        for item in raw_res:
            if not item or len(item) < 3:
                continue
            poly, txt, score = item[0], str(item[1] or "").strip(), float(item[2] or 0.0)
            if not txt or not poly:
                continue
            xs = [float(pt[0]) for pt in poly]
            ys = [float(pt[1]) for pt in poly]
            x0, x1 = min(xs), max(xs)
            y0, y1 = min(ys), max(ys)
            spans.append(
                TextSpan(
                    page=page_no,
                    text=txt,
                    x=clamp01(x0 / max(1, width)),
                    y=clamp01(y0 / max(1, height)),
                    w=clamp01(max(0.0, x1 - x0) / max(1, width)),
                    h=clamp01(max(0.0, y1 - y0) / max(1, height)),
                    confidence=round(min(1.0, max(0.0, score)), 4),
                )
            )

    text = _reconstruct_lines(spans)
    return PageParseResult(
        page=page_no,
        width=float(width),
        height=float(height),
        text=text,
        spans=spans,
        source="ocr",
    )


def _reconstruct_lines(spans: list[TextSpan]) -> str:
    """Group OCR text boxes into visual rows by vertical center, then left-to-right."""
    if not spans:
        return ""
    sorted_spans = sorted(spans, key=lambda s: (s.y + s.h / 2.0, s.x))
    rows: list[list[TextSpan]] = []
    for span in sorted_spans:
        cy = span.y + span.h / 2.0
        tol = max(0.012, span.h * 0.65)
        placed = False
        for row in rows:
            ref = row[0]
            ref_cy = ref.y + ref.h / 2.0
            if abs(cy - ref_cy) <= max(tol, ref.h * 0.65):
                row.append(span)
                placed = True
                break
        if not placed:
            rows.append([span])

    lines: list[str] = []
    for row in rows:
        row.sort(key=lambda s: s.x)
        lines.append("  ".join(s.text for s in row))
    return "\n".join(lines)


def ocr_image_bytes(raw: bytes, *, page_no: int = 1) -> PageParseResult:
    with Image.open(io.BytesIO(raw)) as img:
        return _ocr_pil_image(img, page_no)


def ocr_pdf_pages(raw: bytes, page_numbers: list[int], *, dpi: int = 200) -> list[PageParseResult]:
    """Render specified 1-based PDF pages via pypdfium2 and run RapidOCR."""
    if not page_numbers:
        return []
    pdf = pdfium.PdfDocument(raw)
    out: list[PageParseResult] = []
    scale = dpi / 72.0
    try:
        total = len(pdf)
        for pno in page_numbers:
            if pno < 1 or pno > total:
                continue
            page = pdf[pno - 1]
            bitmap = page.render(scale=scale)
            pil = bitmap.to_pil()
            out.append(_ocr_pil_image(pil, pno))
    finally:
        pdf.close()
    return out
