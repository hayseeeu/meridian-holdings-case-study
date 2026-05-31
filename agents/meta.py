"""Meta-loop — hybrid orchestration.

Python pre-computes the deterministic parts (read decisions, compute drift,
do the policy write). The LLM does the part that genuinely benefits from
reasoning: looking at the drift evidence, deciding whether to tune, in
which direction, and writing the operator-facing rationale.

This split is the same one used in the functional loop:
  - deterministic plumbing in Python (reliable, auditable, free)
  - LLM where judgment is needed (focused, bounded, structured output)
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field
from strands import Agent

from agents.model import build_model
from db import get_conn


MIN_CLOSED_DECISIONS = 3


class MetaVerdict(BaseModel):
    tune: bool = Field(description="True if the loop should be tuned, false otherwise.")
    direction: Literal["over_flagging", "under_flagging"] | None = Field(
        default=None,
        description=(
            "over_flagging when |actual| < |predicted| (raise threshold); "
            "under_flagging when |actual| > |predicted| (lower threshold). "
            "Null when tune is false."
        ),
    )
    new_fit_threshold: float | None = Field(
        default=None,
        description=(
            "Proposed fit_threshold value. ~0.04 above current if over_flagging "
            "(cap 0.40); ~0.04 below current if under_flagging (floor 0.05). "
            "Null when tune is false."
        ),
    )
    rationale: str = Field(
        description="One sentence an operator could read in Slack."
    )


META_PROMPT = """\
You are the meta-loop. You watch decision logs and tune the loops below you.

You will receive evidence: a list of closed decisions, each with predicted
and actual change_pp values, plus an average drift, the configured drift
ceiling, and the current fit_threshold.

Your job:
  1. Decide if the loop is over-flagging (predictions overshoot reality —
     meaning |actual| < |predicted|) or under-flagging.
  2. Decide whether tuning is warranted given the drift ceiling.
  3. If tuning: propose a new fit_threshold value. Raise it (by ~0.04, but
     never above 0.40) if over-flagging. Lower it (by ~0.04, but never below
     0.05) if under-flagging.
  4. Write a one-sentence rationale an operator could read in Slack.
"""


def _print_stage(label: str) -> None:
    print(f"\n── {label} " + "─" * (68 - len(label)))


def _read_policy(cur, key: str) -> dict | None:
    cur.execute("SELECT value FROM policies WHERE key = %s", (key,))
    row = cur.fetchone()
    return row["value"] if row else None


def _list_closed_decisions(cur, actor: str, limit: int = 20) -> list[dict]:
    cur.execute(
        """
        SELECT decision_id, predicted_outcome, outcome_actual, created_at
        FROM decisions
        WHERE actor = %s
          AND outcome_actual IS NOT NULL
        ORDER BY created_at DESC
        LIMIT %s
        """,
        (actor, limit),
    )
    return list(cur.fetchall())


def _drift_for(decision: dict) -> float | None:
    pred = decision["predicted_outcome"].get("change_pp")
    actual = decision["outcome_actual"].get("change_pp")
    if pred is None or actual is None or pred == 0:
        return None
    return abs(pred - actual) / abs(pred)


def _ask_llm_to_decide(evidence: dict) -> MetaVerdict:
    matcher = Agent(
        model=build_model(),
        system_prompt=META_PROMPT,
        callback_handler=None,
    )
    return matcher.structured_output(MetaVerdict, json.dumps(evidence, indent=2))


def build_meta_agent() -> Agent:
    """Returns a bare Agent with the meta-loop system prompt.

    Kept for backward compatibility / inspection. The real entry point is
    run_meta_loop() below, which wraps this Agent inside a Python harness.
    """
    return Agent(
        model=build_model(),
        system_prompt=META_PROMPT,
        callback_handler=None,
    )


def run_meta_loop(actor: str = "returns-fit-loop") -> None:
    with get_conn() as conn, conn.cursor() as cur:
        _print_stage("STAGE 1 · READ DECISION LOG")
        closed = _list_closed_decisions(cur, actor, limit=20)
        print(f"  closed decisions for actor={actor!r}: {len(closed)}")

        if len(closed) < MIN_CLOSED_DECISIONS:
            print(f"  fewer than {MIN_CLOSED_DECISIONS} closed decisions; not enough evidence.")
            print("\n  Operator summary: no policy adjustments. Will re-run when more")
            print("  decisions close their outcome window.")
            return

        _print_stage("STAGE 2 · COMPUTE DRIFT")
        drifts: list[tuple[str, float, float, float]] = []
        for d in closed:
            drift = _drift_for(d)
            if drift is None:
                continue
            pred = d["predicted_outcome"]["change_pp"]
            actual = d["outcome_actual"]["change_pp"]
            drifts.append((d["decision_id"], pred, actual, drift))
            print(
                f"    {d['decision_id']:<14}  predicted={pred:+.2f}pp  "
                f"actual={actual:+.2f}pp  drift={drift:.0%}"
            )
        avg_drift = sum(x[3] for x in drifts) / len(drifts)
        avg_predicted = sum(x[1] for x in drifts) / len(drifts)
        avg_actual = sum(x[2] for x in drifts) / len(drifts)
        print(f"  average drift across {len(drifts)} closed decisions: {avg_drift:.0%}")

        meta_drift_pct = float((_read_policy(cur, "meta_drift_pct") or {}).get("value", 0.40))
        current_threshold = float((_read_policy(cur, "fit_threshold") or {}).get("value", 0.18))
        print(f"  meta_drift_pct ceiling: {meta_drift_pct:.0%}")
        print(f"  current fit_threshold: {current_threshold}")

        _print_stage("STAGE 3 · DECIDE  (LLM analyzes drift)")
        evidence = {
            "watched_actor": actor,
            "closed_decisions": [
                {"decision_id": x[0], "predicted_pp": x[1], "actual_pp": x[2], "drift": round(x[3], 4)}
                for x in drifts
            ],
            "avg_drift": round(avg_drift, 4),
            "avg_predicted_pp": round(avg_predicted, 4),
            "avg_actual_pp": round(avg_actual, 4),
            "drift_ceiling": meta_drift_pct,
            "current_fit_threshold": current_threshold,
        }
        verdict = _ask_llm_to_decide(evidence)
        print(f"  LLM verdict: {verdict.model_dump_json(indent=2)}")

        if not verdict.tune or verdict.new_fit_threshold is None:
            print("\n  Operator summary: " + verdict.rationale)
            return

        new_threshold = round(max(0.05, min(0.40, float(verdict.new_fit_threshold))), 4)
        rationale = verdict.rationale

        _print_stage("STAGE 4 · ACT  (apply policy + log meta decision)")
        cur.execute(
            """
            INSERT INTO policies (key, value, updated_by)
            VALUES ('fit_threshold', %s, 'meta-loop')
            ON CONFLICT (key) DO UPDATE
                SET value = EXCLUDED.value,
                    updated_by = 'meta-loop',
                    updated_at = now()
            """,
            (json.dumps({"value": new_threshold, "rationale": rationale}),),
        )
        print(f"  update_policy(fit_threshold={new_threshold}) -> ok")

        decision_id = f"DEC-{uuid.uuid4().hex[:8]}"
        check_due = datetime.now(timezone.utc) + timedelta(days=21)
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
                "meta-loop",
                "policy_tune",
                json.dumps(
                    {
                        "watched_actor": actor,
                        "closed_decisions": [x[0] for x in drifts],
                        "avg_drift": avg_drift,
                        "llm_direction": verdict.direction,
                    }
                ),
                rationale,
                json.dumps(
                    {
                        "updated": "fit_threshold",
                        "from": current_threshold,
                        "to": new_threshold,
                    }
                ),
                json.dumps({"metric": "drift", "target_pct": meta_drift_pct, "horizon_days": 21}),
                check_due,
            ),
        )
        conn.commit()

        print(f"  meta-loop decision_id: {decision_id}")
        print("\n" + "═" * 72)
        print(
            f"  Done. fit_threshold {current_threshold} -> {new_threshold}. "
            f"Next run uses the new value automatically."
        )
        print("═" * 72)
