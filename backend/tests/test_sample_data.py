"""Tests for BE-16 generated sample CSV files."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def test_sample_guests_400_counts_limits_and_special_cases() -> None:
    path = DATA_DIR / "sample_guests_400.csv"
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" not in raw

    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ["family", "name", "age", "uncertain", "wheelchair"]
        rows = list(reader)

    assert 390 <= len(rows) <= 410
    assert len(rows) <= 1000

    family_counts = Counter(row["family"] for row in rows)
    assert len(family_counts) == 120
    assert max(family_counts.values()) <= 30

    ages = [int(row["age"]) for row in rows]
    assert min(ages) >= 0
    assert max(ages) <= 120
    assert any(age < 18 for age in ages)
    assert any(age >= 80 for age in ages)

    assert any(row["uncertain"] == "yes" for row in rows)
    assert any(row["wheelchair"] == "yes" for row in rows)
    assert any(any("\u0900" <= ch <= "\u097f" for ch in row["family"]) for row in rows)
    assert all(1 <= len(row["family"]) <= 80 for row in rows)
    assert all(1 <= len(row["name"]) <= 80 for row in rows)


def test_sample_guests_edge_cases_format_and_variants() -> None:
    path = DATA_DIR / "sample_guests_edge_cases.csv"
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert b"\r\n" in raw

    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(text.splitlines()))
    assert rows[0] == ["Family", "NAME", "Age", "UnCeRtAiN", "WheelChair"]
    assert rows[1][0] == "Sharma, South Delhi"
    assert rows[1][1] == "Ramesh, Jr."
    assert any(r[0] == "" for r in rows[1:])

    bool_values = {r[3] for r in rows[1:]} | {r[4] for r in rows[1:]}
    assert {"yes", "no", "true", "false", "y", "n", "1", "0", ""} <= bool_values
    assert {r[0].strip().lower() for r in rows[2:5]} == {"verma"}


def test_sample_guests_errors_covers_every_case() -> None:
    path = DATA_DIR / "sample_guests_errors.csv"
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))

    assert len(rows) == 42
    assert rows[2][0] == "Sharma" and rows[2][:3] == rows[1][:3]  # duplicate name+age
    assert rows[3][1] == ""  # missing name
    assert rows[4][2] == "thirty"  # non-integer age
    assert rows[5][2] == "-1"  # age < 0
    assert rows[6][2] == "121"  # age > 120
    assert rows[7][3] == "maybe"  # bad uncertain bool
    assert rows[8][4] == "sometimes"  # bad wheelchair bool
    assert len(rows[9][1]) == 81  # member name > 80
    assert len(rows[10][0]) == 81  # family name > 80
    assert sum(1 for r in rows[11:] if r[0] == "Bhatia") == 31  # >30 in one family
