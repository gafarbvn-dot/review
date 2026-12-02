"""Pure-function tests: match-key normalisation and document numbering."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from gbo_api.modules.crm import normalise
from gbo_api.shared.numbering import financial_year


@pytest.mark.parametrize(
    "raw",
    ["9825012345", "+91 98250 12345", "098250-12345", "91-9825012345", "(+91) 98250.12345"],
)
def test_indian_phone_variants_share_one_key(raw: str) -> None:
    assert normalise.phone(raw) == "9825012345"


def test_foreign_and_short_numbers() -> None:
    assert normalise.phone("+44 20 7946 0958") == "+442079460958"
    assert normalise.phone("12345") is None
    assert normalise.phone(None) is None


def test_email_and_gstin_keys() -> None:
    assert normalise.email("  Asha@Example.COM ") == "asha@example.com"
    assert normalise.email("   ") is None
    assert normalise.gstin(" 24aaacb1234c1z5 ") == "24AAACB1234C1Z5"


@pytest.mark.parametrize(
    "raw",
    [
        "Shree Krishna Agro Pvt. Ltd.",
        "M/s Shree Krishna Agro Private Limited",
        "shree  krishna agro",
    ],
)
def test_organisation_name_ignores_legal_form(raw: str) -> None:
    assert normalise.organisation_name(raw) == "shree krishna agro"


def test_name_with_only_legal_words_has_no_key() -> None:
    assert normalise.organisation_name("Pvt Ltd") is None


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 3, 31), "2025-26"),
        (date(2026, 4, 1), "2026-27"),
        (date(2099, 12, 31), "2099-00"),
    ],
)
def test_financial_year(day: date, expected: str) -> None:
    assert financial_year(day) == expected


def test_financial_year_uses_india_time() -> None:
    # 31 March 20:00 UTC is already 1 April in India.
    moment = datetime(2026, 3, 31, 20, 0, tzinfo=ZoneInfo("UTC"))
    assert financial_year(moment.astimezone(ZoneInfo("Asia/Kolkata")).date()) == "2026-27"
