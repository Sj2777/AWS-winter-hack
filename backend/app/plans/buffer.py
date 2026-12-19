"""Buffer-seat distribution helper for the cluster seating solver.

PROVISIONAL formula (shared contract with RS-1's ``plan_checker.buffer_share``):
    base = buffer_seats // num_tables
    rem  = buffer_seats % num_tables
    first ``rem`` tables in problem order get ``base + 1``, the rest get ``base``.

Normal-priority guests may occupy at most ``seats - buffer_share[table_id]``
seats at a table; low-priority guests may use the full ``seats`` capacity.
"""

from __future__ import annotations

from typing import Any


def buffer_share(tables: list[dict[str, Any]], buffer_seats: int) -> dict[str, int]:
    """Spread ``buffer_seats`` evenly across ``tables`` in problem order."""
    n = len(tables)
    if n == 0 or buffer_seats <= 0:
        return {str(t["id"]): 0 for t in tables}
    base, rem = divmod(buffer_seats, n)
    return {
        str(t["id"]): base + (1 if idx < rem else 0)
        for idx, t in enumerate(tables)
    }
