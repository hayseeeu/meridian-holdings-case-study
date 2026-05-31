"""Schema for the prototype substrate. Tables map 1:1 to the Loop Internals view.

- orders / order_lines / returns / return_lines  -> ingested operational data
- policies                                        -> policy-as-data (Decide stage reads this)
- pdp                                             -> mocked Shopify PDP state (Act writes here)
- factory_notifications                           -> mocked WeCom side-effect log
- approvals                                       -> Gate state (Slack approval modeled as a row)
- decisions                                       -> the decision_log (Learn writes here)
"""

DDL = """
CREATE TABLE IF NOT EXISTS policies (
    key          TEXT PRIMARY KEY,
    value        JSONB       NOT NULL,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by   TEXT        NOT NULL DEFAULT 'seed'
);

CREATE TABLE IF NOT EXISTS orders (
    order_id     TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL,
    placed_at    TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS order_lines (
    order_line_id TEXT PRIMARY KEY,
    order_id     TEXT NOT NULL REFERENCES orders(order_id),
    sku          TEXT NOT NULL,
    qty          INT  NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS returns (
    return_id    TEXT PRIMARY KEY,
    order_id     TEXT NOT NULL REFERENCES orders(order_id),
    received_at  TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS return_lines (
    return_line_id TEXT PRIMARY KEY,
    return_id    TEXT NOT NULL REFERENCES returns(return_id),
    sku          TEXT NOT NULL,
    qty          INT  NOT NULL DEFAULT 1,
    reason       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pdp (
    sku          TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    callout      TEXT,
    updated_at   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS factory_notifications (
    id           BIGSERIAL PRIMARY KEY,
    sku          TEXT NOT NULL,
    sizing_note  TEXT NOT NULL,
    sent_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS approvals (
    approval_id  TEXT PRIMARY KEY,
    actor        TEXT NOT NULL,
    payload      JSONB NOT NULL,
    status       TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected
    decided_by   TEXT,
    decided_at   TIMESTAMPTZ,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS decisions (
    decision_id        TEXT PRIMARY KEY,
    actor              TEXT NOT NULL,
    decision_type      TEXT NOT NULL,
    evidence_refs      JSONB NOT NULL,
    rationale          TEXT NOT NULL,
    action_taken       JSONB NOT NULL,
    predicted_outcome  JSONB NOT NULL,
    outcome_check_due  TIMESTAMPTZ NOT NULL,
    outcome_actual     JSONB,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE VIEW returns_window_2w AS
SELECT
    ol.sku,
    COUNT(DISTINCT ol.order_line_id)                              AS units_sold,
    COUNT(DISTINCT rl.return_line_id)                             AS units_returned,
    COUNT(DISTINCT rl.return_line_id)::float
        / NULLIF(COUNT(DISTINCT ol.order_line_id), 0)             AS return_rate,
    COUNT(DISTINCT rl.return_line_id) FILTER (
        WHERE rl.reason IN ('too small', 'too large', 'size off')
    )::float
        / NULLIF(COUNT(DISTINCT ol.order_line_id), 0)             AS fit_return_rate
FROM order_lines ol
JOIN orders o ON o.order_id = ol.order_id
LEFT JOIN return_lines rl ON rl.sku = ol.sku
LEFT JOIN returns r ON r.return_id = rl.return_id
WHERE o.placed_at > now() - interval '14 days'
GROUP BY ol.sku;
"""
