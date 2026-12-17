"""CSV guest import parser and preview service (saves nothing)."""

from __future__ import annotations

import csv
import io
import re
import secrets
from dataclasses import dataclass, field

from app.domain.models import (
    MAX_MEMBERS_PER_EVENT,
    MAX_MEMBERS_PER_FAMILY,
    Family,
    ImportIssue,
    ImportPreviewResponse,
    Member,
)
from app.domain.services.events import get_event_for_user
from app.errors import PayloadTooLargeError, RequestFieldValidationError
from app.repo.base import EventRepository

MAX_CSV_BYTES = 1_048_576
_REQUIRED_COLUMNS = ("family", "name", "age", "uncertain")
_INT_RE = re.compile(r"^[+-]?[0-9]+$")
_BOOL_MAP: dict[str, bool] = {
    "": False,
    "0": False,
    "false": False,
    "n": False,
    "no": False,
    "1": True,
    "true": True,
    "y": True,
    "yes": True,
}


@dataclass
class _FamilyBucket:
    display_name: str
    members: list[Member] = field(default_factory=list)
    seen_members: set[tuple[str, int]] = field(default_factory=set)


def _parse_csv_bool(raw: str) -> bool | None:
    return _BOOL_MAP.get(raw.strip().lower())


def parse_guests_csv(csv_text: str) -> ImportPreviewResponse:
    """Parse a CSV string into families, errors, and warnings without saving."""
    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise PayloadTooLargeError("The CSV exceeds 1 MB.")

    if csv_text.startswith("\ufeff"):
        csv_text = csv_text[1:]

    reader = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
    try:
        header = next(reader, None)
    except csv.Error as exc:
        raise RequestFieldValidationError("csv", "Malformed CSV quoting.") from exc

    if header is None or not any(col.strip() for col in header):
        raise RequestFieldValidationError("csv", "CSV header is required.")

    header_map: dict[str, int] = {}
    for idx, col in enumerate(header):
        key = col.strip().lower()
        if key and key not in header_map:
            header_map[key] = idx

    missing_cols = [col for col in _REQUIRED_COLUMNS if col not in header_map]
    if missing_cols:
        raise RequestFieldValidationError(
            "csv",
            f"Missing required column(s): {', '.join(missing_cols)}.",
        )

    fam_idx = header_map["family"]
    name_idx = header_map["name"]
    age_idx = header_map["age"]
    unc_idx = header_map["uncertain"]
    wc_idx = header_map.get("wheelchair")

    buckets: dict[tuple[str, str | int], _FamilyBucket] = {}
    errors: list[ImportIssue] = []
    warnings: list[ImportIssue] = []
    total_members = 0

    try:
        for row_num, row in enumerate(reader, start=2):
            if not any(cell.strip() for cell in row):
                continue

            def _cell(index: int, current_row: list[str] = row) -> str:
                return current_row[index] if index < len(current_row) else ""

            family_raw = _cell(fam_idx).strip()
            name_raw = _cell(name_idx).strip()
            age_raw = _cell(age_idx).strip()
            unc_raw = _cell(unc_idx)
            wc_raw = _cell(wc_idx) if wc_idx is not None else ""

            row_has_error = False

            if not name_raw:
                errors.append(ImportIssue(row=row_num, column="name", message="Name is required."))
                row_has_error = True
            elif len(name_raw) > 80:
                errors.append(
                    ImportIssue(
                        row=row_num,
                        column="name",
                        message="Name must be at most 80 characters.",
                    )
                )
                row_has_error = True

            if len(family_raw) > 80:
                errors.append(
                    ImportIssue(
                        row=row_num,
                        column="family",
                        message="Family name must be at most 80 characters.",
                    )
                )
                row_has_error = True

            age_val: int | None = None
            if not _INT_RE.fullmatch(age_raw):
                errors.append(
                    ImportIssue(row=row_num, column="age", message="Age must be an integer.")
                )
                row_has_error = True
            else:
                parsed_age = int(age_raw)
                if not 0 <= parsed_age <= 120:
                    errors.append(
                        ImportIssue(
                            row=row_num,
                            column="age",
                            message="Age must be between 0 and 120.",
                        )
                    )
                    row_has_error = True
                else:
                    age_val = parsed_age

            uncertain_val = _parse_csv_bool(unc_raw)
            if uncertain_val is None:
                errors.append(
                    ImportIssue(
                        row=row_num,
                        column="uncertain",
                        message="Invalid boolean value.",
                    )
                )
                row_has_error = True

            wheelchair_val = _parse_csv_bool(wc_raw) if wc_idx is not None else False
            if wheelchair_val is None:
                errors.append(
                    ImportIssue(
                        row=row_num,
                        column="wheelchair",
                        message="Invalid boolean value.",
                    )
                )
                row_has_error = True

            if row_has_error or age_val is None or uncertain_val is None or wheelchair_val is None:
                continue

            if not family_raw:
                bucket_key: tuple[str, str | int] = ("blank", row_num)
                display_family = name_raw
            else:
                bucket_key = ("named", family_raw.lower())
                display_family = family_raw

            bucket = buckets.get(bucket_key)
            if bucket is None:
                bucket = _FamilyBucket(display_name=display_family)
                buckets[bucket_key] = bucket

            if len(bucket.members) >= MAX_MEMBERS_PER_FAMILY:
                errors.append(
                    ImportIssue(
                        row=row_num,
                        column="family",
                        message=f"Family exceeds {MAX_MEMBERS_PER_FAMILY} members.",
                    )
                )
                continue

            if total_members >= MAX_MEMBERS_PER_EVENT:
                errors.append(
                    ImportIssue(
                        row=row_num,
                        message=f"Event exceeds {MAX_MEMBERS_PER_EVENT} members.",
                    )
                )
                continue

            dup_key = (name_raw.lower(), age_val)
            if dup_key in bucket.seen_members:
                warnings.append(
                    ImportIssue(
                        row=row_num,
                        column="name",
                        message="Duplicate name and age within the family.",
                    )
                )
            else:
                bucket.seen_members.add(dup_key)

            bucket.members.append(
                Member(
                    id=f"m_{secrets.token_hex(6)}",
                    name=name_raw,
                    age=age_val,
                    uncertain=uncertain_val,
                    wheelchair=wheelchair_val,
                )
            )
            total_members += 1
    except csv.Error as exc:
        raise RequestFieldValidationError("csv", "Malformed CSV quoting.") from exc

    families = [
        Family(
            id=f"f_{secrets.token_hex(6)}",
            name=bucket.display_name,
            members=bucket.members,
        )
        for bucket in buckets.values()
        if bucket.members
    ]
    return ImportPreviewResponse(families=families, errors=errors, warnings=warnings)


def preview_guest_import(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    csv_text: str,
) -> ImportPreviewResponse:
    """Verify event ownership and parse CSV without modifying stored data."""
    get_event_for_user(repo, user_id, event_id)
    return parse_guests_csv(csv_text)
