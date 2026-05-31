# Bonvale Substrate · Prototype

Working prototype of one loop from the architecture: **Northwind's Returns/Fit
functional loop**. Demonstrates Sense → Decide → Gate → Act → Learn against a
real Postgres substrate (NeonDB), with a typed Strands agent driving named
tools.

## What's real vs mocked

| Concern | Real | Mocked |
|---|---|---|
| Substrate (Postgres) | ✅ NeonDB, real DDL, real queries | — |
| Decision log | ✅ written to `decisions` table | — |
| Identity resolution | — | data is pre-canonicalized at seed |
| Agent + tool calls | ✅ Strands + Bedrock Nova Pro | — |
| Shopify PDP write | — | writes to `pdp` table instead of Shopify API |
| WeCom factory message | — | writes to `factory_notifications` table |
| Slack approval gate | — | blocking CLI prompt; row written to `approvals` |
| Meta-loop drift detection | ✅ logic + policy update | outcomes are not yet backfilled in this single demo run |

## Layout

```
prototype/
├─ config.py              # MODEL_ID, REGION_NAME, MAX_TOKENS, policies
├─ db.py                  # psycopg connection helper
├─ main.py                # entrypoint
├─ schema/
│   ├─ ddl.py             # CREATE TABLE statements
│   └─ init_db.py         # seed deterministic demo data
├─ tools/                 # the loop's typed toolbox
│   ├─ substrate.py       # SENSE: query_fit_candidates, get_policy, get_approved_callouts
│   ├─ shopify.py         # ACT:   update_pdp
│   ├─ wecom.py           # ACT:   notify_factory
│   ├─ gate.py            # GATE:  request_approval, await_approval_decision
│   └─ decision_log.py    # LEARN: log_decision
└─ agents/
    ├─ model.py           # BedrockModel factory
    ├─ returns_fit.py     # the functional loop agent
    └─ meta.py            # the meta-loop agent
```

## Setup

```bash
# 1. install deps
uv sync

# 2. paste AWS credentials in the terminal (Bedrock Nova Pro, us-east-2)
export AWS_ACCESS_KEY_ID=...
export AWS_SECRET_ACCESS_KEY=...
export AWS_SESSION_TOKEN=...   # if using temp creds

# 3. create tables + seed deterministic demo data
uv run python -m schema.init_db
```

## Run the loop

```bash
uv run python main.py
```

The agent will:

1. **Sense** — read `fit_threshold` from the `policies` table, query the
   `returns_window_2w` view, find SKUs with high fit-return rates.
2. **Decide** — for each candidate, pick a callout verbatim from
   `APPROVED_CALLOUTS` (never paraphrases).
3. **Gate** — prints proposals to the terminal and waits for you to play
   merchandising lead. Type SKUs to remove, blank to approve all, `reject`
   to reject everything.
4. **Act** — calls `update_pdp(...)` and `notify_factory(...)` for approved
   SKUs.
5. **Learn** — writes one row to `decisions` with predicted outcome and a
   60-day check date.

## Run the meta-loop

```bash
uv run python main.py meta
```

Reads the `decisions` table, computes drift between predicted and actual
outcomes (when present), and proposes policy tunings via `update_policy`.

## Inspect the substrate

```sql
SELECT * FROM decisions ORDER BY created_at DESC LIMIT 5;
SELECT * FROM approvals ORDER BY requested_at DESC LIMIT 5;
SELECT sku, title, callout, updated_at FROM pdp WHERE callout IS NOT NULL;
SELECT * FROM factory_notifications ORDER BY sent_at DESC;
SELECT key, value, updated_by, updated_at FROM policies;
```

## Design notes

- **Policy is data, not code.** `fit_threshold` is read at runtime from the
  `policies` table. The meta-loop tunes it without a deploy.
- **Callouts are pre-approved.** The agent picks from `APPROVED_CALLOUTS`;
  `update_pdp` rejects anything else. This is the structural guardrail that
  keeps the loop on-brand.
- **One decision row per loop run.** The fan-out (N PDP updates + M factory
  notifications) is captured as `action_taken` on a single decision — so the
  meta-loop evaluates the *pattern recognition*, not each side-effect.
- **Tools are typed and small.** The agent's freedom is bounded by the tool
  surface; it cannot call arbitrary Shopify endpoints, send arbitrary text,
  or act without going through the gate.
