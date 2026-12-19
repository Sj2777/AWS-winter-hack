"""Deterministically remap solver fixture IDs to real domain-model patterns."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def _number(value: str) -> int:
    match = re.search(r"(\d+)$", value)
    if match:
        return int(match.group(1))
    return 1


def _has_number(value: str) -> bool:
    return re.search(r"\d+$", value) is not None


def _event_id(value: str, index: int) -> str:
    return f"e_{index:06d}"


def _table_id(value: str, index: int) -> str:
    return f"t_{index:06d}"


def _guest_id(value: str, index: int) -> str:
    return f"g_{index:012d}"


def _constraint_id(value: str, index: int) -> str:
    return f"c_{index:06d}"


def _cluster_id(value: str, index: int, guest_map: dict[str, str]) -> str:
    if value.startswith("s_g_"):
        guest = value[2:]
        if guest in guest_map:
            return f"s_{guest_map[guest]}"
        return f"s_{_guest_id(guest, _number(guest))}"
    return f"c_{index:012d}"


def remap(data: dict[str, Any], *, event_index: int = 1) -> dict[str, Any]:
    tables = data.get("tables") or []
    guests = data.get("guests") or []
    clusters = data.get("clusters") or []
    constraints = data.get("constraints") or []
    pins = data.get("pinnedAssignments") or []

    assignment_ids = [
        str(a["memberId"])
        for a in data.get("assignments", [])
    ]
    unseated_ids = [str(g) for g in data.get("unseated", [])]
    reason_ids = [str(g) for g in data.get("unseatedReasons", {})]
    guest_values = [str(g["id"]) for g in guests]
    guest_values += [
        value
        for value in assignment_ids + unseated_ids + reason_ids
        if value not in guest_values
    ]
    table_values = [str(t["id"]) for t in tables]
    table_values += [
        str(a["tableId"])
        for a in data.get("assignments", [])
        if str(a["tableId"]) not in table_values
    ]
    table_map = {
        value: _table_id(value, _number(value) if _has_number(value) else i)
        for i, value in enumerate(table_values, 1)
    }
    guest_map = {
        value: _guest_id(value, _number(value) if _has_number(value) else i)
        for i, value in enumerate(guest_values, 1)
    }
    constraint_map = {
        str(c["id"]): _constraint_id(
            str(c["id"]),
            _number(str(c["id"])) if _has_number(str(c["id"])) else i,
        )
        for i, c in enumerate(constraints, 1)
    }
    cluster_values = [str(c["id"]) for c in clusters]
    cluster_values += [
        str(c)
        for c in (data.get("stats") or {}).get("clusterSplits", [])
        if str(c) not in cluster_values
    ]
    cluster_map = {
        value: _cluster_id(
            value,
            _number(value) if _has_number(value) else i,
            guest_map,
        )
        for i, value in enumerate(cluster_values, 1)
    }

    def remap_id(value: Any, mapping: dict[str, str]) -> Any:
        return mapping.get(str(value), value)

    if "eventId" in data:
        data["eventId"] = _event_id(str(data["eventId"]), event_index)
    for table in tables:
        table["id"] = remap_id(table["id"], table_map)
    for guest in guests:
        guest["id"] = remap_id(guest["id"], guest_map)
    for cluster in clusters:
        cluster["id"] = remap_id(cluster["id"], cluster_map)
        cluster["memberIds"] = [remap_id(m, guest_map) for m in cluster.get("memberIds", [])]
        if cluster.get("pinnedTableId") is not None:
            cluster["pinnedTableId"] = remap_id(cluster["pinnedTableId"], table_map)
    for constraint in constraints:
        constraint["id"] = remap_id(constraint["id"], constraint_map)
        constraint["memberIds"] = [
            remap_id(m, guest_map) for m in constraint.get("memberIds", [])
        ]
    for pin in pins:
        pin["guestId"] = remap_id(pin["guestId"], guest_map)
        pin["tableId"] = remap_id(pin["tableId"], table_map)

    if "assignments" in data:
        for assignment in data["assignments"]:
            assignment["memberId"] = remap_id(assignment["memberId"], guest_map)
            assignment["tableId"] = remap_id(assignment["tableId"], table_map)
    if "unseated" in data:
        data["unseated"] = [remap_id(g, guest_map) for g in data["unseated"]]
    if "unseatedReasons" in data:
        data["unseatedReasons"] = {
            remap_id(g, guest_map): reason
            for g, reason in data["unseatedReasons"].items()
        }
    stats = data.get("stats") or {}
    if "clusterSplits" in stats:
        stats["clusterSplits"] = [
            remap_id(c, cluster_map) for c in stats["clusterSplits"]
        ]
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="+", type=Path)
    args = parser.parse_args()
    for index, path in enumerate(args.paths, 1):
        data = json.loads(path.read_text(encoding="utf-8"))
        path.write_text(
            json.dumps(remap(data, event_index=index), indent=2) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
