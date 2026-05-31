"""LEARN stage — write a row to the decision_log."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from strands import tool

from db import get_conn


@tool
def log_decision(
    actor: str,
    decision_type: str,
    evidence_refs: dict,
    rationale: str,
    action_taken: dict,
    predicted_outcome: dict,
    outcome_check_days: int,
) -> dict:
    """Append one row to the decisions table. This is the substrate's memory.

    Without this row, the loop is automation. With it, the meta-loop can later
    compare predicted_outcome to actual outcome and tune the loop.
    """
    decision_id = f"DEC-{uuid.uuid4().hex[:8]}"
    check_due = datetime.now(timezone.utc) + timedelta(days=outcome_check_days)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO decisions (
                decision_id, actor, decision_type, evidence_refs, rationale,
                action_taken, predicted_outcome, outcome_check_due
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                decision_id,
                actor,
                decision_type,
                json.dumps(evidence_refs),
                rationale,
                json.dumps(action_taken),
                json.dumps(predicted_outcome),
                check_due,
            ),
        )
        conn.commit()
    return {"decision_id": decision_id, "outcome_check_due": check_due.isoformat()}
