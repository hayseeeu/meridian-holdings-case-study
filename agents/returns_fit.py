"""Returns/Fit functional loop — orchestrated in Python.

Why this is structured as a Python state machine rather than an LLM-driven
agent: the loop's stages (Sense, Gate, Act, Learn) are deterministic — they
read/write tables, request approval, fan out tool calls. Letting an LLM
drive that orchestration adds nondeterminism without adding value, and Some LLMs
in particular (in this case Nova Pro) tends to stop early on long protocols.

The LLM does the one thing only an LLM can do: read a SKU's return-reason
text and pick the right callout from the approved list. That focused use is
what `decide_callouts` does below — and it uses Strands' structured output
so the LLM returns a typed Pydantic model rather than prose we have to parse.

Net effect: the four stages are reliable, auditable, and the LLM's blast
radius is bounded to "match a reason to a phrase from a fixed list."
"""

from __future__ import annotations

from pydantic import BaseModel, Field
from strands import Agent

from agents.model import build_model
from db import get_conn
from tools import (
    await_approval_decision,
    get_approved_callouts,
    get_policy,
    log_decision,
    notify_factory,
    query_fit_candidates,
    request_approval,
    update_pdp,
)


class CalloutProposal(BaseModel):
    sku: str = Field(description="The SKU identifier from the candidates list.")
    callout: str = Field(
        description="A callout chosen verbatim from APPROVED_CALLOUTS. Must match exactly."
    )
    factory_sizing_note: str | None = Field(
        default=None,
        description=(
            "A short instruction (<= 12 words) for the factory when the issue is "
            "sizing-related. Null when the dominant_reason is not a sizing problem."
        ),
    )


class CalloutDecision(BaseModel):
    proposals: list[CalloutProposal] = Field(
        description="One proposal per candidate SKU, in the same order."
    )


DECIDE_PROMPT = """\
You are the DECIDE stage of Northwind's Returns/Fit loop. Your only job is to
match each candidate SKU to exactly one callout from the approved list.

You will be given:
  - APPROVED_CALLOUTS: a list of brand-approved phrases. You MUST pick verbatim.
  - CANDIDATES: a list of {sku, dominant_reason, fit_return_rate} dicts.

Rules:
  - dominant_reason 'too small' / 'size off (small)' -> a "runs small / size up" style callout
  - dominant_reason 'too large' / 'size off (large)' -> a "runs large / size down" style callout
  - Pick a callout VERBATIM from APPROVED_CALLOUTS. Do not paraphrase.
  - One callout per SKU.
  - factory_sizing_note: short instruction for the factory when sizing-related; null otherwise.
"""


def _dominant_reason_per_sku(skus: list[str]) -> dict[str, str]:
    """For each SKU, find the most common return reason in the 14-day window."""
    if not skus:
        return {}
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT sku, reason, COUNT(*) AS n
            FROM return_lines
            WHERE sku = ANY(%s)
            GROUP BY sku, reason
            ORDER BY sku, n DESC
            """,
            (skus,),
        )
        rows = cur.fetchall()
    out: dict[str, str] = {}
    for r in rows:
        out.setdefault(r["sku"], r["reason"])
    return out


def _decide_callouts(candidates: list[dict], approved_callouts: list[str]) -> list[dict]:
    """LLM-driven mapping via Strands structured output."""
    if not candidates:
        return []

    matcher = Agent(
        model=build_model(),
        system_prompt=DECIDE_PROMPT,
        callback_handler=None,
    )

    user_msg = (
        "APPROVED_CALLOUTS:\n"
        + "\n".join(f"  - {c}" for c in approved_callouts)
        + "\n\nCANDIDATES:\n"
        + "\n".join(
            f"  - sku={c['sku']}, dominant_reason={c['dominant_reason']!r}, "
            f"fit_return_rate={c['fit_return_rate']:.3f}"
            for c in candidates
        )
    )

    decision = matcher.structured_output(CalloutDecision, user_msg)
    return [p.model_dump() for p in decision.proposals]


def _print_stage(label: str) -> None:
    print(f"\n── {label} " + "─" * (68 - len(label)))


def run_returns_fit_loop() -> None:
    actor = "returns-fit-loop"
    approved_callouts = get_approved_callouts()

    _print_stage("STAGE 1 · SENSE")
    threshold = float(get_policy("fit_threshold")["value"])
    window_days = int(get_policy("fit_window_days")["value"])
    print(f"  policy: fit_threshold={threshold}  fit_window_days={window_days}")

    candidates_raw = query_fit_candidates(threshold=threshold, window_days=window_days)
    print(f"  query_fit_candidates -> {len(candidates_raw)} candidate SKU(s)")
    if not candidates_raw:
        print("  Nothing to do this run. Exiting.")
        return

    reasons = _dominant_reason_per_sku([c["sku"] for c in candidates_raw])
    candidates = [
        {
            "sku": c["sku"],
            "dominant_reason": reasons.get(c["sku"], "unknown"),
            "fit_return_rate": c["fit_return_rate"],
        }
        for c in candidates_raw
    ]
    for c in candidates:
        print(f"    {c['sku']:<10}  rate={c['fit_return_rate']:.1%}  reason={c['dominant_reason']}")

    _print_stage("STAGE 2 · DECIDE  (LLM picks from approved callouts)")
    proposals = _decide_callouts(candidates, approved_callouts)
    rate_by_sku = {c["sku"]: c["fit_return_rate"] for c in candidates}
    reason_by_sku = {c["sku"]: c["dominant_reason"] for c in candidates}
    for p in proposals:
        p["fit_return_rate"] = rate_by_sku.get(p["sku"], 0.0)
        if p["callout"] not in approved_callouts:
            raise ValueError(
                f"DECIDE produced an off-list callout for {p['sku']}: {p['callout']!r}"
            )
        print(f"    {p['sku']:<10}  -> {p['callout']!r}")

    _print_stage("STAGE 3 · GATE  (merchandising-lead approval)")
    approval = request_approval(actor=actor, payload={"proposals": proposals})
    decision = await_approval_decision(approval_id=approval["approval_id"])
    print(f"  gate decision: {decision['status']}")
    print(f"  approved: {decision['approved_skus']}")
    print(f"  removed:  {decision['removed_skus']}")

    _print_stage("STAGE 4 · ACT  (deterministic tool calls)")
    pdp_results: list[dict] = []
    factory_results: list[dict] = []
    if decision["status"] == "approved":
        approved = set(decision["approved_skus"])
        for p in proposals:
            if p["sku"] not in approved:
                continue
            pdp_res = update_pdp(sku=p["sku"], callout=p["callout"])
            pdp_results.append(pdp_res)
            print(f"  update_pdp({p['sku']}) -> {pdp_res['status']}")

            reason = reason_by_sku.get(p["sku"], "")
            note = p.get("factory_sizing_note")
            is_sizing_issue = any(kw in reason for kw in ("small", "large", "size"))
            if is_sizing_issue:
                if not note:
                    note = (
                        f"Customers report runs {'large' if 'large' in reason else 'small'}; "
                        "please review sizing on next production run."
                    )
                fr = notify_factory(sku=p["sku"], sizing_note=note)
                factory_results.append(fr)
                print(f"  notify_factory({p['sku']}) -> {fr['status']}")
    else:
        print("  proposal rejected at gate; no actions taken.")

    _print_stage("STAGE 5 · LEARN  (write to decision_log)")
    log = log_decision(
        actor=actor,
        decision_type="pdp_fit_callout_update",
        evidence_refs={
            "sense_query": "returns_window_2w",
            "candidate_skus": [c["sku"] for c in candidates],
            "approval_id": approval["approval_id"],
        },
        rationale=(
            f"{len(decision['approved_skus'])} SKU(s) over fit_threshold={threshold}; "
            f"merchandising-lead approved updates."
        ),
        action_taken={
            "updated_pdp": [r["sku"] for r in pdp_results if r.get("status") == "ok"],
            "notified_factory": [r["sku"] for r in factory_results if r.get("status") == "ok"],
            "rejected": decision["removed_skus"],
        },
        predicted_outcome={
            "metric": "fit_return_rate",
            "change_pp": -2.0,
            "horizon_days": 60,
        },
        outcome_check_days=60,
    )
    print(f"  decision_id: {log['decision_id']}")
    print(f"  outcome_check_due: {log['outcome_check_due']}")

    print("\n" + "═" * 72)
    print(f"  Done. {len(decision['approved_skus'])} SKU(s) updated. decision_id={log['decision_id']}")
    print("═" * 72)
