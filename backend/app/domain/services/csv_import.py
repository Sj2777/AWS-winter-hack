"""Lenient CSV import for individual guest records."""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import secrets

from app.domain.models import (
    Guest,
    GuestImportRow,
    ImportIssue,
    ImportPreviewResponse,
)
from app.domain.services.events import get_event_for_user
from app.errors import AppError, PayloadTooLargeError, RequestFieldValidationError
from app.repo.base import EventRepository

MAX_CSV_BYTES = 1_048_576
MAX_CSV_ROWS = 1000
_AGE_GROUP_MAP = {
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
_TRUE = {
    "1",
    "true",
    "yes",
    "y",
    "wheelchair",
    "wheelchair user",
    "mobility aid",
    "limited mobility",
    "walker",
}
_FALSE = {"", "0", "false", "no", "n", "none", "no mobility need"}


def _key(value: str) -> str:
    return re.sub(r"[\s_-]+", " ", value.strip().lower())


def _age_value(raw: str) -> int | None:
    value = raw.strip().lower()
    if not value:
        return None
    normalized = re.sub(r"[\s-]+", "_", value)
    if normalized in _AGE_GROUP_MAP:
        return _AGE_GROUP_MAP[normalized]
    if _INT_RE.fullmatch(value):
        return int(value)
    return -1


def parse_guests_csv(csv_text: str) -> ImportPreviewResponse:
    """Parse name + age CSV. Unknown columns are ignored."""
    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise PayloadTooLargeError("The CSV exceeds 1 MB.")
    if csv_text.startswith("\ufeff"):
        csv_text = csv_text[1:]

    try:
        reader = csv.reader(io.StringIO(csv_text, newline=""), strict=True)
        header: list[str] | None = None
        header_row = 0
        buffered: list[tuple[int, list[str]]] = []
        for row_number, candidate in enumerate(reader, start=1):
            if not any(cell.strip() for cell in candidate):
                continue
            normalized = {_key(value) for value in candidate}
            buffered.append((row_number, candidate))
            if "name" in normalized or "full name" in normalized:
                header = candidate
                header_row = row_number
                break
            if len(buffered) == 10:
                break
        if header is None:
            raise RequestFieldValidationError("csv", "Missing required name column.")

        indexes: dict[str, int] = {}
        for index, title in enumerate(header):
            key = _key(title)
            if key and key not in indexes:
                indexes[key] = index
        name_index = indexes.get("name", indexes.get("full name"))
        if name_index is None:
            raise RequestFieldValidationError("csv", "Missing required name column.")
        age_index = indexes.get("age")
        age_group_index = indexes.get("age group")
        side_index = indexes.get("family side")
        vip_index = indexes.get("vip tier")
        mobility_index = indexes.get("mobility need")
        wheelchair_index = indexes.get("wheelchair")

        rows: list[GuestImportRow] = []
        errors: list[ImportIssue] = []
        warnings: list[ImportIssue] = []
        imported_data: list[tuple[int, str, int, str | None, int, bool]] = []
        count = 0
        for row_number, row in enumerate(reader, start=header_row + 1):
            if not any(cell.strip() for cell in row):
                continue
            count += 1
            if count > MAX_CSV_ROWS:
                raise RequestFieldValidationError("csv", "CSV cannot exceed 1000 rows.")

            def cell(index: int | None, current_row: list[str] = row) -> str:
                return (
                    current_row[index].strip()
                    if index is not None and index < len(current_row)
                    else ""
                )

            name = cell(name_index)
            if not name:
                errors.append(
                    ImportIssue(row=row_number, column="name", message="Name is required.")
                )
                continue
            if len(name) > 80:
                errors.append(
                    ImportIssue(
                        row=row_number, column="name", message="Name must be at most 80 characters."
                    )
                )
                continue

            age_raw = cell(age_index)
            if not age_raw:
                age_raw = cell(age_group_index)
            age = _age_value(age_raw)
            if age is None:
                age = 35
                warnings.append(
                    ImportIssue(
                        row=row_number, column="age", message="Age is missing; defaulted to 35."
                    )
                )
            elif not 0 <= age <= 120:
                errors.append(
                    ImportIssue(
                        row=row_number,
                        column="age",
                        message="Age must be an integer from 0 to 120 or a recognised age group.",
                    )
                )
                continue

            side_raw = cell(side_index).lower()
            side = side_raw if side_raw in {"bride", "groom"} else None
            if side_raw and side is None:
                errors.append(
                    ImportIssue(
                        row=row_number,
                        column="family side",
                        message="Family side must be bride or groom.",
                    )
                )
                continue

            vip_raw = cell(vip_index)
            vip_tier = 0
            if vip_raw:
                if not _INT_RE.fullmatch(vip_raw) or not 0 <= int(vip_raw) <= 5:
                    errors.append(
                        ImportIssue(
                            row=row_number,
                            column="vip tier",
                            message="VIP tier must be an integer from 0 to 5.",
                        )
                    )
                    continue
                vip_tier = int(vip_raw)

            mobility_raw = _key(cell(mobility_index) or cell(wheelchair_index))
            if mobility_raw in _TRUE:
                wheelchair = True
            elif mobility_raw in _FALSE:
                wheelchair = False
            else:
                errors.append(
                    ImportIssue(
                        row=row_number,
                        column="mobility need",
                        message="Use wheelchair, yes, or none.",
                    )
                )
                continue
            imported_data.append((row_number, name, age, side, vip_tier, wheelchair))
    except csv.Error as exc:
        raise RequestFieldValidationError("csv", "Malformed CSV quoting.") from exc

    seen: set[tuple[str, int]] = set()
    for row_number, name, age, side, vip_tier, wheelchair in imported_data:
        key = (name.casefold(), age)
        if key in seen:
            warnings.append(
                ImportIssue(row=row_number, column="name", message="Duplicate name and age row.")
            )
        seen.add(key)
        rows.append(
            GuestImportRow(
                row=row_number,
                name=name,
                age=age,
                familySide=side,
                vipTier=vip_tier,
                wheelchair=wheelchair,
            )
        )
    return ImportPreviewResponse(rows=rows, errors=errors, warnings=warnings)


def preview_guest_import(
    repo: EventRepository, user_id: str, event_id: str, csv_text: str
) -> ImportPreviewResponse:
    """Verify event ownership and parse CSV without modifying stored data."""
    get_event_for_user(repo, user_id, event_id)
    return parse_guests_csv(csv_text)


def commit_guest_import(
    repo: EventRepository,
    user_id: str,
    event_id: str,
    csv_text: str,
    *,
    replace: bool = False,
) -> list[Guest]:
    """Validate and write individual guest items, with explicit replacement."""
    event = get_event_for_user(repo, user_id, event_id)
    preview = parse_guests_csv(csv_text)
    if preview.errors:
        raise AppError(
            "CSV contains invalid rows.",
            code="validation_error",
            status_code=422,
            details={
                "errors": [
                    issue.model_dump(mode="json", by_alias=True) for issue in preview.errors
                ],
                "warnings": [
                    issue.model_dump(mode="json", by_alias=True) for issue in preview.warnings
                ],
            },
        )
    existing = repo.list_guests(event_id)
    if existing and not replace:
        raise AppError(
            "Guests already exist; pass replace=true to replace the guest list.",
            code="guest_import_requires_replace",
            status_code=409,
        )
    if replace:
        stamp = dt.datetime.now(dt.UTC)
        for guest in existing:
            if guest.cluster_id:
                repo.leave_cluster(event_id, guest.id)
        for invite in repo.list_invites(event_id, status="pending"):
            repo.update_invite(event_id, invite.id, {"status": "cancelled", "respondedAt": stamp})
        for guest in existing:
            repo.delete_guest(event_id, guest.id)

    now = dt.datetime.now(dt.UTC)
    guests = [
        Guest(
            id=f"g_{secrets.token_hex(6)}",
            name=row.name,
            age=row.age,
            source="csv",
            status="invited",
            familySide=row.family_side,
            vipTier=row.vip_tier,
            wheelchair=row.wheelchair,
            createdAt=now,
            updatedAt=now,
        )
        for row in preview.rows
    ]
    repo.put_guests(event_id, guests)
    updated = event.model_copy(update={"updated_at": now})
    repo.save_inputs(updated, event.revision)
    return guests
