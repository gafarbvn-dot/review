"""Match keys for duplicate detection (D2 default: exact match on normalised values).

These rules are provisional until GBO confirms them; see
docs/decisions/0005-crm-provisional-rules.md.
"""

from __future__ import annotations

import re

_NON_DIGIT = re.compile(r"\D")
_NON_WORD = re.compile(r"[^a-z0-9 ]+")
_SPACES = re.compile(r"\s+")
# Legal-form words ignored when comparing organisation names.
_LEGAL_WORDS = frozenset(
    {"m/s", "ms", "the", "pvt", "private", "ltd", "limited", "llp", "co", "company", "and"}
)
GSTIN_PATTERN = r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$"


def phone(raw: str | None) -> str | None:
    """Indian numbers become their 10-digit national form; others keep all digits with '+'."""
    if raw is None:
        return None
    digits = _NON_DIGIT.sub("", raw)
    international = raw.strip().startswith("+")
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 11 and digits.startswith("0") and not international:
        return digits[1:]
    if len(digits) == 10 and not international:
        return digits
    if len(digits) < 7:
        return None
    return "+" + digits


def email(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.strip().lower()
    return value or None


def gstin(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = re.sub(r"\s+", "", raw).upper()
    return value or None


def organisation_name(raw: str | None) -> str | None:
    if raw is None:
        return None
    value = raw.lower().replace("&", " and ").replace("m/s", " ")
    value = _NON_WORD.sub(" ", value)
    words = [w for w in _SPACES.split(value) if w and w not in _LEGAL_WORDS]
    return " ".join(words) or None
