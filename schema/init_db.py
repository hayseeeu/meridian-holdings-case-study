"""Create tables and seed deterministic demo data.

Run via:  uv run python -m schema.init_db
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

from config import APPROVED_CALLOUTS, DEFAULT_POLICIES
from db import get_conn
from schema.ddl import DDL

random.seed(42)


SKUS = [
    ("SKU-3782", "Mountain Trail Pant",  "fit_problem_small"),
    ("SKU-4108", "Studio Tee",           "fit_problem_large"),
    ("SKU-4231", "Riverside Hoodie",     "fit_problem_small"),
    ("SKU-4502", "Coastal Crew",         "clean"),
    ("SKU-4711", "Highland Jacket",      "fit_problem_small"),
    ("SKU-4882", "Marina Shorts",        "clean"),
    ("SKU-4910", "Ridge Pullover",       "fit_problem_large"),
    ("SKU-5044", "Summit Beanie",        "clean"),
    ("SKU-5188", "Atlas Vest",           "fit_problem_small"),
    ("SKU-5290", "Quay Polo",            "clean"),
]

PROFILE_RATES = {
    "clean":               {"orders": 100, "fit_returns": 0.03, "other_returns": 0.05},
    "fit_problem_small":   {"orders": 100, "fit_returns": 0.28, "other_returns": 0.04},
    "fit_problem_large":   {"orders": 100, "fit_returns": 0.22, "other_returns": 0.04},
}


def _seed_policies(cur) -> None:
    for k, v in DEFAULT_POLICIES.items():
        cur.execute(
            """
            INSERT INTO policies (key, value, updated_by)
            VALUES (%s, %s, 'seed')
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
            """,
            (k, json.dumps(v)),
        )
    cur.execute(
        """
        INSERT INTO policies (key, value, updated_by)
        VALUES ('approved_callouts', %s, 'seed')
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
        """,
        (json.dumps({"value": APPROVED_CALLOUTS}),),
    )


def _reset_state(cur) -> None:
    """Wipe everything written by previous runs so the demo starts clean.

    Order matters: child tables before parents (FK constraints).
    """
    cur.execute("DELETE FROM decisions")
    cur.execute("DELETE FROM approvals")
    cur.execute("DELETE FROM factory_notifications")
    cur.execute("DELETE FROM return_lines")
    cur.execute("DELETE FROM returns")
    cur.execute("DELETE FROM order_lines")
    cur.execute("DELETE FROM orders")
    cur.execute("DELETE FROM pdp")


def _seed_pdp(cur) -> None:
    for sku, title, _ in SKUS:
        cur.execute(
            "INSERT INTO pdp (sku, title, callout) VALUES (%s, %s, NULL)",
            (sku, title),
        )


def _seed_orders_and_returns(cur) -> None:

    now = datetime.now(timezone.utc)
    order_seq = 0
    return_seq = 0

    for sku, _, profile in SKUS:
        rates = PROFILE_RATES[profile]
        for i in range(rates["orders"]):
            order_seq += 1
            order_id = f"ORD-{order_seq:06d}"
            customer_id = f"CUST-{(order_seq % 350):04d}"
            placed_at = now - timedelta(days=random.uniform(0.1, 13.5))

            cur.execute(
                "INSERT INTO orders (order_id, customer_id, placed_at) VALUES (%s, %s, %s)",
                (order_id, customer_id, placed_at),
            )
            cur.execute(
                "INSERT INTO order_lines (order_line_id, order_id, sku, qty) VALUES (%s, %s, %s, 1)",
                (f"OL-{order_seq:06d}", order_id, sku),
            )

            roll = random.random()
            if roll < rates["fit_returns"]:
                return_seq += 1
                return_id = f"RET-{return_seq:06d}"
                received_at = placed_at + timedelta(days=random.uniform(2, 9))
                reason = "too small" if profile == "fit_problem_small" else "too large"
                cur.execute(
                    "INSERT INTO returns (return_id, order_id, received_at) VALUES (%s, %s, %s)",
                    (return_id, order_id, received_at),
                )
                cur.execute(
                    "INSERT INTO return_lines (return_line_id, return_id, sku, qty, reason) VALUES (%s, %s, %s, 1, %s)",
                    (f"RL-{return_seq:06d}", return_id, sku, reason),
                )
            elif roll < rates["fit_returns"] + rates["other_returns"]:
                return_seq += 1
                return_id = f"RET-{return_seq:06d}"
                received_at = placed_at + timedelta(days=random.uniform(2, 9))
                reason = random.choice(["color mismatch", "changed mind", "defect"])
                cur.execute(
                    "INSERT INTO returns (return_id, order_id, received_at) VALUES (%s, %s, %s)",
                    (return_id, order_id, received_at),
                )
                cur.execute(
                    "INSERT INTO return_lines (return_line_id, return_id, sku, qty, reason) VALUES (%s, %s, %s, 1, %s)",
                    (f"RL-{return_seq:06d}", return_id, sku, reason),
                )


def init() -> None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            for stmt in DDL.split(";"):
                stmt = stmt.strip()
                if stmt:
                    cur.execute(stmt)
            _reset_state(cur)
            _seed_policies(cur)
            _seed_pdp(cur)
            _seed_orders_and_returns(cur)
        conn.commit()
    print("Schema initialized + seeded.")
    print("Cleared: decisions, approvals, factory_notifications, return_lines, returns, order_lines, orders, pdp.")


if __name__ == "__main__":
    init()
