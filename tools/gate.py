"""GATE stage — human approval modeled as a row in `approvals`.

In production this would post to Slack and wait on a callback. Here we use a
blocking input() so the demo can pause and show a human in the loop.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from strands import tool

from db import get_conn


@tool
def request_approval(actor: str, payload: dict) -> dict:
    """File a pending approval. Returns approval_id the agent should poll on."""
    approval_id = f"APR-{uuid.uuid4().hex[:8]}"
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO approvals (approval_id, actor, payload, status)
            VALUES (%s, %s, %s, 'pending')
            """,
            (approval_id, actor, json.dumps(payload)),
        )
        conn.commit()
    return {"approval_id": approval_id, "status": "pending"}


@tool
def await_approval_decision(approval_id: str) -> dict:
    """Block on a CLI prompt for the merchandising lead to approve/edit/reject.

    Returns: {status: 'approved'|'rejected', approved_skus: [...], removed_skus: [...]}.
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT actor, payload FROM approvals WHERE approval_id = %s",
            (approval_id,),
        )
        row = cur.fetchone()
        if not row:
            return {"status": "error", "reason": "approval not found"}

        payload = row["payload"]
        proposals = payload.get("proposals", [])

        print("\n" + "=" * 72)
        print(f"  GATE · {approval_id} · @merchandising-lead approval requested")
        print("=" * 72)
        print(f"  Actor: {row['actor']}")
        print(f"  {len(proposals)} SKU(s) proposed:\n")
        for p in proposals:
            print(f"    [{p['sku']:<10}]  {p['callout']}")
            print(f"                fit_return_rate = {p['fit_return_rate']:.1%}")
        print()
        print("  Enter SKUs to REMOVE (comma-separated), or blank to approve all.")
        print("  Type 'reject' to reject the entire proposal.")
        raw = input("  > ").strip()

        if raw.lower() == "reject":
            status = "rejected"
            approved = []
            removed = [p["sku"] for p in proposals]
        else:
            removed = [s.strip() for s in raw.split(",") if s.strip()]
            approved = [p["sku"] for p in proposals if p["sku"] not in removed]
            status = "approved"

        cur.execute(
            """
            UPDATE approvals
            SET status = %s, decided_by = 'merchandising-lead', decided_at = %s,
                payload = payload || %s::jsonb
            WHERE approval_id = %s
            """,
            (
                status,
                datetime.now(timezone.utc),
                json.dumps({"approved_skus": approved, "removed_skus": removed}),
                approval_id,
            ),
        )
        conn.commit()

    return {
        "approval_id": approval_id,
        "status": status,
        "approved_skus": approved,
        "removed_skus": removed,
    }
