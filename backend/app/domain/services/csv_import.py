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
_AGE_GROUP_MAP: dict[str, int] = {
    "infant_toddler": 3,
    "infant": 2,
    "toddler": 3,
    "child": 10,
    "teen": 16,
    "young_adult": 26,
    "adult": 40,
    "elder": 65,
    "senior_elder": 75,
    "senior": 70,
}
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
    scanned_rows: list[tuple[int, list[str]]] = []
    header: list[str] | None = None
    header_map: dict[str, int] = {}
    first_non_empty_row: list[str] | None = None
    first_non_empty_map: dict[str, int] = {}
    start_row_num = 1

    try:
        for raw_row_num, candidate in enumerate(reader, start=1):
            if not any(col.strip() for col in candidate):
                continue
            cand_map: dict[str, int] = {}
            for idx, col in enumerate(candidate):
                key = re.sub(r"[\s_-]+", " ", col.strip().lower())
                if key and key not in cand_map:
                    cand_map[key] = idx
            if first_non_empty_row is None:
                first_non_empty_row = candidate
                first_non_empty_map = cand_map
            scanned_rows.append((raw_row_num, candidate))
            cand_classic = all(col in cand_map for col in _REQUIRED_COLUMNS)
            cand_extended = "full name" in cand_map or "guest id" in cand_map
            if cand_classic or cand_extended:
                header = candidate
                header_map = cand_map
                start_row_num = raw_row_num + 1
                break
            if len(scanned_rows) >= 10:
                break
    except csv.Error as exc:
        raise RequestFieldValidationError("csv", "Malformed CSV quoting.") from exc

    if header is None:
        if first_non_empty_row is None:
            raise RequestFieldValidationError("csv", "CSV header is required.")
        header = first_non_empty_row
        header_map = first_non_empty_map

    is_classic = all(col in header_map for col in _REQUIRED_COLUMNS)
    is_extended = "full name" in header_map or "guest id" in header_map

    if not is_classic and not is_extended:
        missing_cols = [col for col in _REQUIRED_COLUMNS if col not in header_map]
        raise RequestFieldValidationError(
            "csv",
            f"Missing required column(s): {', '.join(missing_cols)}.",
        )

    fam_idx = header_map.get("family")
    name_idx = header_map.get("name") if "name" in header_map else header_map.get("full name")
    age_idx = header_map.get("age")
    age_group_idx = header_map.get("age group")
    unc_idx = header_map.get("uncertain")
    rsvp_idx = header_map.get("rsvp status")
    wc_idx = header_map.get("wheelchair")
    mobility_idx = header_map.get("mobility need")
    side_idx = header_map.get("family side")
    community_idx = header_map.get("community")

    buckets: dict[tuple[str, str | int], _FamilyBucket] = {}
    errors: list[ImportIssue] = []
    warnings: list[ImportIssue] = []
    total_members = 0

    try:
        for row_num, row in enumerate(reader, start=start_row_num):
            if not any(cell.strip() for cell in row):
                continue

            def _cell(index: int, current_row: list[str] = row) -> str:
                return current_row[index] if index < len(current_row) else ""

            family_raw = _cell(fam_idx).strip() if fam_idx is not None else ""
            name_raw = _cell(name_idx).strip() if name_idx is not None else ""
            age_raw = _cell(age_idx).strip() if age_idx is not None else ""
            age_group_raw = _cell(age_group_idx).strip() if age_group_idx is not None else ""
            unc_raw = _cell(unc_idx) if unc_idx is not None else ""
            rsvp_raw = _cell(rsvp_idx).strip().lower() if rsvp_idx is not None else ""
            wc_raw = _cell(wc_idx) if wc_idx is not None else ""
            mobility_raw = _cell(mobility_idx).strip().lower() if mobility_idx is not None else ""
            side_raw = _cell(side_idx).strip() if side_idx is not None else ""
            community_raw = _cell(community_idx).strip() if community_idx is not None else ""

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
            if age_idx is not None and age_raw:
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
            elif not is_classic:
                norm_group = re.sub(r"[\s-]+", "_", age_group_raw.lower())
                if not norm_group:
                    age_val = 35
                elif norm_group in _AGE_GROUP_MAP:
                    age_val = _AGE_GROUP_MAP[norm_group]
                elif _INT_RE.fullmatch(norm_group) and 0 <= int(norm_group) <= 120:
                    age_val = int(norm_group)
                else:
                    errors.append(
                        ImportIssue(
                            row=row_num,
                            column="age group",
                            message=f'Unknown age group "{age_group_raw}".',
                        )
                    )
                    row_has_error = True
            else:
                errors.append(
                    ImportIssue(row=row_num, column="age", message="Age must be an integer.")
                )
                row_has_error = True

            if unc_idx is not None:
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
            else:
                uncertain_val = rsvp_raw in {"uncertain", "pending", "maybe", "tentative"}

            if wc_idx is not None:
                wheelchair_val = _parse_csv_bool(wc_raw)
                if wheelchair_val is None:
                    errors.append(
                        ImportIssue(
                            row=row_num,
                            column="wheelchair",
                            message="Invalid boolean value.",
                        )
                    )
                    row_has_error = True
            else:
                wheelchair_val = mobility_raw not in {"", "none", "no", "false"}

            if row_has_error or age_val is None or uncertain_val is None or wheelchair_val is None:
                continue

            if not family_raw and is_classic:
                bucket_key: tuple[str, str | int] = ("blank", row_num)
                display_family = name_raw
            elif family_raw:
                bucket_key = ("named", family_raw.lower())
                display_family = family_raw
            else:
                base_fam = (
                    f"{side_raw.capitalize()} · {community_raw or 'Core'}"
                    if side_raw
                    else (community_raw or name_raw)
                )[:80]
                chunk = 1
                while True:
                    cand_key: tuple[str, str | int] = ("ext", f"{base_fam.lower()}#{chunk}")
                    existing_bucket = buckets.get(cand_key)
                    if existing_bucket is None or len(existing_bucket.members) < MAX_MEMBERS_PER_FAMILY:
                        bucket_key = cand_key
                        display_family = base_fam if chunk == 1 else f"{base_fam} ({chunk})"[:80]
                        break
                    chunk += 1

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
