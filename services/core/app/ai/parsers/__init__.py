"""Document parsers for native PDFs (pdfplumber) and scanned PDFs/images (RapidOCR)."""

from .contracts import PageParseResult, ParsedDocument, TextSpan, detect_prompt_injection
from .structured import (
    enrich_ai_extraction_with_spans,
    find_span_bbox,
    parse_document_bytes,
    parse_document_to_extraction,
)

__all__ = [
    "PageParseResult",
    "ParsedDocument",
    "TextSpan",
    "detect_prompt_injection",
    "enrich_ai_extraction_with_spans",
    "find_span_bbox",
    "parse_document_bytes",
    "parse_document_to_extraction",
]
