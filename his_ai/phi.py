"""Data minimisation for text that is persisted or leaves the request (activity logs, telemetry).

Regex masking cannot recognise free-text names; it masks direct identifiers only.
"""

from __future__ import annotations

import re

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    # Aadhaar: 12 digits, optionally grouped 4-4-4.
    (re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)"), "[id-number]"),
    # Indian mobile numbers with optional +91 / 0 prefix and an optional 5-5 split.
    (re.compile(r"(?<![\w+])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)"), "[phone]"),
    # PAN card.
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[id-number]"),
    # Alphanumeric record identifiers (UHID, IP/OP numbers, visit numbers) with five or more digits.
    (re.compile(r"\b(?=[A-Za-z0-9/-]*[A-Za-z])(?=(?:[A-Za-z/-]*\d){5})[A-Za-z0-9/-]{6,}\b"), "[record-id]"),
    # Any remaining long digit run (account, card or record numbers).
    (re.compile(r"(?<!\d)\d{9,}(?!\d)"), "[number]"),
)


def redact_text(text: str) -> str:
    """Mask direct identifiers (email, phone, Aadhaar, PAN, record numbers) in free text."""
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
