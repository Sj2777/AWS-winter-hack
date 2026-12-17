#!/usr/bin/env python3
"""Validate the draft v1 shared API contract and examples."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate_spec


ROOT = Path(__file__).resolve().parents[1]
OPENAPI_PATH = ROOT / "contracts" / "openapi.yaml"
EXAMPLES_DIR = ROOT / "contracts" / "examples"
CSV_HEADER = ["family", "name", "age", "uncertain", "wheelchair"]


class ContractValidationError(Exception):
    pass


def load_yaml(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            document = yaml.safe_load(handle)
    except (OSError, yaml.YAMLError) as exc:
        raise ContractValidationError(f"Could not read {path}: {exc}") from exc
    if not isinstance(document, dict):
        raise ContractValidationError(f"{path} did not contain a YAML object.")
    return document


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractValidationError(f"Could not read {path}: {exc}") from exc


def validate_openapi(spec: dict[str, Any]) -> None:
    try:
        validate_spec(spec)
    except Exception as exc:
        raise ContractValidationError(f"OpenAPI validation failed: {exc}") from exc


def wrapper_schema(spec: dict[str, Any], schema_name: str) -> dict[str, Any]:
    return {
        "$ref": f"#/components/schemas/{schema_name}",
        "components": spec["components"],
    }


def validate_examples(spec: dict[str, Any]) -> None:
    schema_names = {
        "event.json": "Event",
        "event-full.json": "Event",
        "readiness.json": "Readiness",
        "import-preview.json": "ImportPreviewResponse",
        "blueprint-upload.json": "BlueprintUploadResponse",
        "blueprint-url.json": "BlueprintUrlResponse",
        "plan-latest-none.json": "LatestPlanResponse",
        "error-revision-conflict.json": "ErrorResponse",
        "error-validation.json": "ErrorResponse",
        "solver-input.example.json": "ProblemInput",
    }

    for filename, schema_name in schema_names.items():
        path = EXAMPLES_DIR / filename
        data = load_json(path)
        schema = wrapper_schema(spec, schema_name)
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(data), key=lambda error: list(error.path))
        if errors:
            rendered = "; ".join(
                f"{'/'.join(map(str, error.absolute_path))}: {error.message}"
                for error in errors
            )
            raise ContractValidationError(f"{filename} failed schema validation: {rendered}")

    events_path = EXAMPLES_DIR / "events-list.json"
    events = load_json(events_path)
    events_schema = {
        "type": "array",
        "items": {"$ref": "#/components/schemas/EventSummary"},
        "components": spec["components"],
    }
    errors = sorted(
        Draft202012Validator(events_schema).iter_errors(events),
        key=lambda error: list(error.path),
    )
    if errors:
        rendered = "; ".join(
            f"{'/'.join(map(str, error.absolute_path))}: {error.message}"
            for error in errors
        )
        raise ContractValidationError(
            f"events-list.json failed schema validation: {rendered}"
        )


def assert_readiness() -> None:
    event = load_json(EXAMPLES_DIR / "event-full.json")
    readiness = load_json(EXAMPLES_DIR / "readiness.json")

    members = [
        member
        for family in event["families"]
        for member in family["members"]
    ]
    tables = event["tables"]
    expected_counts = {
        "families": len(event["families"]),
        "members": len(members),
        "confirmed": sum(not member["uncertain"] for member in members),
        "uncertain": sum(member["uncertain"] for member in members),
        "seniors": sum(member["age"] >= 60 for member in members),
        "wheelchair": sum(member["wheelchair"] for member in members),
    }
    expected_capacity = {
        "tables": len(tables),
        "seats": sum(table["seats"] for table in tables),
        "warmTables": sum("warm" in table["tags"] for table in tables),
        "warmSeats": sum(
            table["seats"] for table in tables if "warm" in table["tags"]
        ),
        "accessibleTables": sum(
            "accessible" in table["tags"] for table in tables
        ),
        "accessibleSeats": sum(
            table["seats"] for table in tables if "accessible" in table["tags"]
        ),
    }

    if readiness["counts"] != expected_counts:
        raise ContractValidationError(
            f"readiness counts mismatch: expected {expected_counts}, "
            f"got {readiness['counts']}"
        )
    if readiness["capacity"] != expected_capacity:
        raise ContractValidationError(
            f"readiness capacity mismatch: expected {expected_capacity}, "
            f"got {readiness['capacity']}"
        )
    if readiness["revision"] != event["revision"]:
        raise ContractValidationError(
            "readiness revision does not match event-full.json."
        )
    if readiness["issues"] or not readiness["ready"]:
        raise ContractValidationError(
            "event-full.json should produce an empty issue list and ready=true."
        )


def validate_csv_header() -> None:
    path = EXAMPLES_DIR / "guests-template.csv"
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            header = next(csv.reader(handle))
    except (OSError, StopIteration, csv.Error) as exc:
        raise ContractValidationError(f"Could not parse {path}: {exc}") from exc
    if header != CSV_HEADER:
        raise ContractValidationError(
            f"guests-template.csv header mismatch: expected {CSV_HEADER}, got {header}"
        )


def main() -> int:
    try:
        spec = load_yaml(OPENAPI_PATH)
        validate_openapi(spec)
        validate_examples(spec)
        assert_readiness()
        validate_csv_header()
    except ContractValidationError as exc:
        print(f"FAIL: {exc}")
        return 1

    print("PASS: OpenAPI, examples, readiness, and CSV header are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
