"""ACT stage — Shopify PDP update (mocked side-effect, real substrate write)."""

from __future__ import annotations

from datetime import datetime, timezone

from strands import tool

from config import APPROVED_CALLOUTS
from db import get_conn


@tool
def update_pdp(sku: str, callout: str) -> dict:
    """Update the PDP fit callout for a SKU.

    The callout MUST be exactly one of the approved callouts — anything else
    is rejected. This is the structural guardrail that keeps the loop on-brand.

    In production this would call shopify.update_pdp(); here it writes to the
    `pdp` table that mocks Shopify state.
    """
    if callout not in APPROVED_CALLOUTS:
        return {
            "sku": sku,
            "status": "rejected",
            "reason": "callout not in APPROVED_CALLOUTS",
        }

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE pdp
            SET callout = %s, updated_at = %s
            WHERE sku = %s
            """,
            (callout, datetime.now(timezone.utc), sku),
        )
        if cur.rowcount == 0:
            return {"sku": sku, "status": "rejected", "reason": "sku not found"}
        conn.commit()

    return {"sku": sku, "status": "ok", "callout": callout, "latency_ms": 380}
