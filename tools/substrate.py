"""SENSE stage tools — read from the substrate."""

from __future__ import annotations

from strands import tool

from db import get_conn


@tool
def query_fit_candidates(threshold: float, window_days: int) -> list[dict]:
    """Return SKUs whose fit-driven return rate exceeds `threshold` in the last `window_days`.

    Reads from the `returns_window_2w` materialized-style view in the substrate.
    Each row: {sku, units_sold, units_returned, fit_return_rate}.

    Args:
        threshold: Decimal between 0 and 1 (e.g. 0.18 for 18%).
        window_days: Lookback window in days (e.g. 14).
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT sku, units_sold, units_returned,
                   ROUND(fit_return_rate::numeric, 4) AS fit_return_rate
            FROM returns_window_2w
            WHERE fit_return_rate IS NOT NULL
              AND fit_return_rate >= %s
            ORDER BY fit_return_rate DESC
            """,
            (threshold,),
        )
        rows = cur.fetchall()
    return [
        {
            "sku": r["sku"],
            "units_sold": r["units_sold"],
            "units_returned": r["units_returned"],
            "fit_return_rate": float(r["fit_return_rate"]),
        }
        for r in rows
    ]


@tool
def get_policy(key: str) -> dict:
    """Read a policy value from the policies table. Policy is data, not code."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT value FROM policies WHERE key = %s", (key,))
        row = cur.fetchone()
    if not row:
        return {"key": key, "found": False}
    return {"key": key, "found": True, "value": row["value"].get("value")}


@tool
def get_approved_callouts() -> list[str]:
    """Return the approved-callouts list. The agent must pick from this; never write prose."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT value FROM policies WHERE key = 'approved_callouts'")
        row = cur.fetchone()
    if not row:
        return []
    return list(row["value"].get("value", []))
