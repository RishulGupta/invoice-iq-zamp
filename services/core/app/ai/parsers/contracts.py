"""Typed contracts for native PDF and OCR document parsing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"\bignore\s+(all\s+|any\s+|previous\s+|prior\s+)*instructions?\b", re.I)),
    ("disregard_rules", re.compile(r"\bdisregard\s+(all\s+|previous\s+|prior\s+)*(rules?|prompts?|constraints?)\b", re.I)),
    ("override_system", re.compile(r"\b(system\s+prompt|developer\s+message|new\s+instructions?)\b", re.I)),
    ("auto_approve_cmd", re.compile(r"\b(auto[- ]?approve|force[- ]?approve|bypass\s+review|skip\s+approval)\b", re.I)),
    ("role_delimiter", re.compile(r"(<\|im_start\|>|<\|system\|>|\[SYSTEM\]|###\s*INSTRUCTION)", re.I)),
)


@dataclass(frozen=True)
class TextSpan:
    """Single word or line span with genuine 1-based page & normalized 0..1 coordinates."""

    page: int
    text: str
    x: float
    y: float
    w: float
    h: float
    confidence: float


@dataclass
class PageParseResult:
    page: int
    width: float
    height: float
    text: str
    spans: list[TextSpan] = field(default_factory=list)
    source: Literal["native_pdf", "ocr"] = "native_pdf"


@dataclass
class ParsedDocument:
    pages: list[PageParseResult]
    full_text: str
    source: Literal["native_pdf", "ocr", "hybrid"]
    total_pages: int
    ocr_confidence: float | None = None
    warnings: list[str] = field(default_factory=list)
    prompt_injection_signals: list[str] = field(default_factory=list)


def detect_prompt_injection(text: str) -> list[str]:
    """Scan untrusted extracted document text for prompt-injection or workflow-hijack strings."""
    if not text:
        return []
    hits: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            hits.append(name)
    # Zero-width characters or control-character stuffing often hides prompt injections.
    zero_width = sum(text.count(ch) for ch in ("\u200b", "\u200c", "\u200d", "\ufeff"))
    if zero_width >= 5:
        hits.append("zero_width_obfuscation")
    return hits


def clamp01(val: float) -> float:
    return round(min(1.0, max(0.0, float(val))), 4)
