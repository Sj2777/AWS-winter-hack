"""Buffer-seat distribution helper for the cluster seating solver.

Formula (shared contract with RS-1's ``plan_checker.buffer_share``):
    base = buffer_seats // num_tables
    rem  = buffer_seats % num_tables
    The first ``rem`` tables in PROBLEM order receive ``base + 1`` buffer seats;
    the remaining ``num_tables - rem`` tables receive ``base``.

Worked example:
    ``buffer_seats = 10`` across ``25`` tables (``t1..t25``):
        base = 10 // 25 = 0, rem = 10 % 25 = 10
        ``t1..t10`` each reserve 1 buffer seat (normal cap = seats - 1).
        ``t11..t25`` each reserve 0 buffer seats (normal cap = seats).

This sequential split is acceptable for MVP; revisit if buffer should be spread
spatially across the floor plan.

Normal-priority (non-pinned) guests may occupy at most
``seats - buffer_share[table_id]`` seats at a table; low-priority guests may use
the full ``seats`` capacity. Pinned guests are exempt from the buffer cap (they
still consume physical table capacity).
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
