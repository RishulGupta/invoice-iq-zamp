"""Native PDF text & coordinate extraction using pdfplumber."""

from __future__ import annotations

import io
import logging

import pdfplumber

from .contracts import PageParseResult, TextSpan, clamp01

log = logging.getLogger("invoice_uploader.ai.parsers.native_pdf")

# Minimum non-whitespace characters needed on a page to treat it as native digital text
# instead of an image-only scan requiring OCR.
MIN_NATIVE_CHARS_PER_PAGE = 40


def extract_native_pdf_pages(raw: bytes, *, max_pages: int = 10) -> tuple[list[PageParseResult], int, list[int]]:
    """Inspect a PDF and extract text + normalized word bboxes for text-bearing pages.

    Returns (page_results, total_pdf_pages, pages_needing_ocr).
    Pages whose meaningful text length is below `MIN_NATIVE_CHARS_PER_PAGE` are flagged
    in `pages_needing_ocr` so OCR handles scanned/hybrid PDFs cleanly.
    """
    results: list[PageParseResult] = []
    needs_ocr: list[int] = []

    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        total_pages = len(pdf.pages)
        limit = min(total_pages, max_pages)
        for idx in range(limit):
            page = pdf.pages[idx]
            page_no = idx + 1
            width = float(page.width or 1.0)
            height = float(page.height or 1.0)

            layout_text = page.extract_text(layout=True) or page.extract_text() or ""
            stripped = "".join(layout_text.split())
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False) or []

            spans: list[TextSpan] = []
            for w in words:
                txt = str(w.get("text") or "").strip()
                if not txt:
                    continue
                x0 = float(w.get("x0", 0.0))
                top = float(w.get("top", 0.0))
                x1 = float(w.get("x1", x0))
                bottom = float(w.get("bottom", top))
                spans.append(
                    TextSpan(
                        page=page_no,
                        text=txt,
                        x=clamp01(x0 / width),
                        y=clamp01(top / height),
                        w=clamp01(max(0.0, x1 - x0) / width),
                        h=clamp01(max(0.0, bottom - top) / height),
                        confidence=0.98,
                    )
                )

            if len(stripped) < MIN_NATIVE_CHARS_PER_PAGE or not spans:
                needs_ocr.append(page_no)
            else:
                # Re-normalize layout spacing slightly while preserving columns on each line.
                clean_lines = [line.rstrip() for line in layout_text.splitlines() if line.strip()]
                results.append(
                    PageParseResult(
                        page=page_no,
                        width=width,
                        height=height,
                        text="\n".join(clean_lines),
                        spans=spans,
                        source="native_pdf",
                    )
                )

    return results, total_pages, needs_ocr
