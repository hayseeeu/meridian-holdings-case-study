"""Backfill historical decision_log rows for the meta-loop demo.

Seeds 5 closed `returns-fit-loop` decisions whose actual outcomes drifted
materially from their predictions — so the meta-loop has real evidence to
react to. Each row predicted -2.0pp on fit_return_rate; actuals average
~-0.7pp, i.e. the loop over-flagged.

Run via:  uv run python -m schema.backfill_history
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from db import get_conn


HISTORICAL_RUNS = [
    {"days_ago": 75, "actual_change_pp": -0.5, "n_skus": 4},
    {"days_ago": 60, "actual_change_pp": -0.6, "n_skus": 5},
    {"days_ago": 45, "actual_change_pp": -0.8, "n_skus": 3},
    {"days_ago": 30, "actual_change_pp": -0.4, "n_skus": 6},
    {"days_ago": 15, "actual_change_pp": -1.1, "n_skus": 4},
]


def backfill() -> None:
    now = datetime.now(timezone.utc)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM decisions WHERE actor = 'returns-fit-loop'")

        for run in HISTORICAL_RUNS:
            decision_id = f"DEC-{uuid.uuid4().hex[:8]}"
            created_at = now - timedelta(days=run["days_ago"])
            check_due = created_at + timedelta(days=60)

            cur.execute(
                """
                INSERT INTO decisions (
                    decision_id, actor, decision_type, evidence_refs, rationale,
                    action_taken, predicted_outcome, outcome_check_due,
                    outcome_actual, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    decision_id,
                    "returns-fit-loop",
                    "pdp_fit_callout_update",
                    json.dumps({"sense_query": "returns_window_2w", "n_skus": run["n_skus"]}),
                    f"{run['n_skus']} SKU(s) over fit_threshold; merchandising-lead approved updates.",
                    json.dumps({"updated_pdp": run["n_skus"], "notified_factory": run["n_skus"]}),
                    json.dumps({"metric": "fit_return_rate", "change_pp": -2.0, "horizon_days": 60}),
                    check_due,
                    json.dumps({"metric": "fit_return_rate", "change_pp": run["actual_change_pp"]}),
                    created_at,
                ),
            )
        conn.commit()
    print(f"Backfilled {len(HISTORICAL_RUNS)} historical returns-fit-loop decisions.")
    print("Predicted: -2.0pp each. Actual: -0.5, -0.6, -0.8, -0.4, -1.1 pp.")
    print("Average drift: ~66% — above the 40% meta-loop tuning threshold.")


if __name__ == "__main__":
    backfill()
