"""Japanese era date (和暦) conversion utilities."""

from __future__ import annotations

import re
from datetime import date

_ERA_OFFSETS: dict[str, int] = {
    "明治": 1867,
    "大正": 1911,
    "昭和": 1925,
    "平成": 1988,
    "令和": 2018,
}

_DATE_RE = re.compile(
    r"(明治|大正|昭和|平成|令和)\s*(元|\d+)\s*年\s*(\d+)\s*月\s*(\d+)\s*日"
)


def parse_japanese_date(text: str) -> str | None:
    """Convert a Japanese era date string like '令和8年10月1日' to '2026-10-01'.

    Returns None if no valid Japanese era date is found.
    """
    normalized = _to_ascii_digits(text)
    match = _DATE_RE.search(normalized)
    if not match:
        return None
    era, year_str, month_str, day_str = match.groups()
    year = _ERA_OFFSETS[era] + (1 if year_str == "元" else int(year_str))
    month = int(month_str)
    day = int(day_str)
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _to_ascii_digits(text: str) -> str:
    return text.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
