#!/usr/bin/env python3
"""Deterministic generator for sample guest CSV files (standard library only)."""

from __future__ import annotations

import csv
import io
import random
from pathlib import Path

SEED = 20261217

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"

LATIN_SURNAMES = [
    "Agarwal",
    "Bansal",
    "Bhatia",
    "Chopra",
    "Desai",
    "Dhawan",
    "Gandhi",
    "Goyal",
    "Gupta",
    "Iyer",
    "Jain",
    "Joshi",
    "Kapoor",
    "Khanna",
    "Kulkarni",
    "Malhotra",
    "Mehta",
    "Menon",
    "Mishra",
    "Nair",
    "Oberoi",
    "Pandey",
    "Patel",
    "Rao",
    "Reddy",
    "Saxena",
    "Sen",
    "Sethi",
    "Sharma",
    "Singhania",
    "Sood",
    "Tiwari",
    "Trivedi",
    "Varma",
    "Verma",
]

FIRST_NAMES = [
    "Aarav",
    "Aditi",
    "Akash",
    "Alok",
    "Ananya",
    "Anil",
    "Anita",
    "Anjali",
    "Arjun",
    "Asha",
    "Bhavna",
    "Chetan",
    "Deepak",
    "Devika",
    "Divya",
    "Gaurav",
    "Geeta",
    "Harish",
    "Isha",
    "Karan",
    "Kavita",
    "Kiran",
    "Lakshmi",
    "Manish",
    "Meera",
    "Mohan",
    "Neha",
    "Nikhil",
    "Nisha",
    "Pallavi",
    "Pooja",
    "Prakash",
    "Priya",
    "Rahul",
    "Rajesh",
    "Rakesh",
    "Ramesh",
    "Ritu",
    "Rohan",
    "Sanjay",
    "Seema",
    "Shalini",
    "Shreya",
    "Siddharth",
    "Sneha",
    "Sunita",
    "Suresh",
    "Tanvi",
    "Vikram",
    "Vivek",
]

DEVANAGARI_FAMILIES = [
    ("शर्मा परिवार", "शर्मा", ["रमेश", "सुनीता", "अमित", "प्रिया"]),
    ("वर्मा परिवार", "वर्मा", ["दीपक", "कविता", "रोहन", "अंजलि"]),
    ("मेहता परिवार", "मेहता", ["राजेश", "मीरा", "विवेक", "नेहा"]),
    ("गुप्ता परिवार", "गुप्ता", ["सुरेश", "आशा", "राहुल", "पूजा"]),
    ("पटेल परिवार", "पटेल", ["महेश", "गीता", "करण", "दिव्या"]),
    ("जोशी परिवार", "जोशी", ["हरीश", "लक्ष्मी", "निखिल", "स्नेहा"]),
    ("कपूर परिवार", "कपूर", ["संजय", "रीतु", "अर्जुन", "तन्वी"]),
    ("नायर परिवार", "नायर", ["मनोज", "सीमा", "गौरव", "श्रेया"]),
]


def _pick_age(rng: random.Random, role_idx: int) -> int:
    if role_idx == 0:
        return rng.randint(62, 87)
    if role_idx == 1:
        return rng.randint(35, 58)
    if role_idx == 2:
        return rng.randint(18, 34)
    return rng.randint(4, 17)


def generate_400_csv() -> str:
    rng = random.Random(SEED)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["family", "name", "age", "uncertain", "wheelchair"])

    rows: list[list[str]] = []

    # 8 Devanagari families (3-4 members each = ~28 members)
    for fam_name, surname, firsts in DEVANAGARI_FAMILIES:
        size = rng.choice([3, 4])
        for i in range(size):
            age = _pick_age(rng, i % 4)
            uncertain = "yes" if rng.random() < 0.08 else "no"
            wheelchair = "yes" if (age >= 70 and rng.random() < 0.25) else "no"
            rows.append([fam_name, f"{firsts[i]} {surname}", str(age), uncertain, wheelchair])

    # 112 Latin-script families -> 120 families total, ~400 members total
    remaining_families = 112
    target_remaining_members = 372
    sizes = [3] * remaining_families
    diff = target_remaining_members - sum(sizes)
    idx = 0
    while diff != 0:
        if diff > 0 and sizes[idx] < 6:
            sizes[idx] += 1
            diff -= 1
        elif diff < 0 and sizes[idx] > 2:
            sizes[idx] -= 1
            diff += 1
        idx = (idx + 1) % remaining_families

    used_combos: set[tuple[str, str, int]] = set()
    for f_idx, size in enumerate(sizes):
        surname = LATIN_SURNAMES[f_idx % len(LATIN_SURNAMES)]
        region_tag = ["North", "East", "West", "South"][f_idx // len(LATIN_SURNAMES)]
        family_name = f"{surname} ({region_tag})" if f_idx >= len(LATIN_SURNAMES) else surname

        for m_idx in range(size):
            for _ in range(20):
                first = rng.choice(FIRST_NAMES)
                age = _pick_age(rng, m_idx % 4)
                full_name = f"{first} {surname}"
                if (family_name, full_name, age) not in used_combos:
                    used_combos.add((family_name, full_name, age))
                    break
            uncertain = "yes" if rng.random() < 0.08 else "no"
            wheelchair = "yes" if (age >= 72 and rng.random() < 0.15) else "no"
            rows.append([family_name, full_name, str(age), uncertain, wheelchair])

    writer.writerows(rows)
    return buf.getvalue()


def generate_errors_csv() -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["family", "name", "age", "uncertain", "wheelchair"])

    # Row 2: valid baseline
    writer.writerow(["Sharma", "Ramesh Sharma", "72", "yes", "no"])
    # Row 3: duplicate name + age within same family (warning)
    writer.writerow(["Sharma", "Ramesh Sharma", "72", "yes", "no"])
    # Row 4: missing name (error)
    writer.writerow(["Verma", "", "40", "no", "no"])
    # Row 5: non-integer age (error)
    writer.writerow(["Verma", "Kavita Verma", "thirty", "no", "no"])
    # Row 6: out-of-range age < 0 (error)
    writer.writerow(["Kapoor", "Rohan Kapoor", "-1", "no", "no"])
    # Row 7: out-of-range age > 120 (error)
    writer.writerow(["Kapoor", "Meera Kapoor", "121", "no", "no"])
    # Row 8: unknown boolean for uncertain (error)
    writer.writerow(["Nair", "Suresh Nair", "50", "maybe", "no"])
    # Row 9: unknown boolean for wheelchair (error)
    writer.writerow(["Nair", "Lakshmi Nair", "48", "no", "sometimes"])
    # Row 10: member name > 80 chars (error)
    writer.writerow(["Patel", "A" * 81, "35", "no", "no"])
    # Row 11: family name > 80 chars (error)
    writer.writerow(["F" * 81, "Asha Patel", "32", "no", "no"])
    # Rows 12-42: 31 members in one family -> exceeds 30-member family limit on row 42 (error)
    for i in range(1, 32):
        writer.writerow(["Bhatia", f"Bhatia Member {i}", str(20 + i), "no", "no"])

    return buf.getvalue()


def generate_edge_cases_csv() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["Family", "NAME", "Age", "UnCeRtAiN", "WheelChair"])
    writer.writerow(["Sharma, South Delhi", "Ramesh, Jr.", "72", "yes", "no"])
    writer.writerow(["  verma  ", "Anita Verma", "68", "true", "false"])
    writer.writerow(["VERMA", "Deepak Verma", "38", "y", "n"])
    writer.writerow(["Verma", "Ritu Verma", "35", "1", "0"])
    writer.writerow(["Kapoor", "Meera Kapoor", "0", "", ""])
    writer.writerow(["", "Solo Guest", "29", "NO", "YES"])
    writer.writerow(["Patel", "Nikhil Patel", "120", "True", "False"])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "sample_guests_400.csv").write_bytes(generate_400_csv().encode("utf-8"))
    (DATA_DIR / "sample_guests_errors.csv").write_bytes(generate_errors_csv().encode("utf-8"))
    (DATA_DIR / "sample_guests_edge_cases.csv").write_bytes(generate_edge_cases_csv())
    print("Generated sample CSVs in", DATA_DIR)


if __name__ == "__main__":
    main()
