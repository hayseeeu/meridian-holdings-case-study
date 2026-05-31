"""ACT stage — WeCom factory notification (mocked side-effect)."""

from __future__ import annotations

from strands import tool

from db import get_conn


@tool
def notify_factory(sku: str, sizing_note: str) -> dict:
    """Send a WeCom message to the factory contact about a sizing problem.

    In production this would call wecom.send_message(); here it appends a row
    to factory_notifications so the demo can show the side-effect happened.
    """
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO factory_notifications (sku, sizing_note)
            VALUES (%s, %s)
            RETURNING id
            """,
            (sku, sizing_note),
        )
        notification_id = cur.fetchone()["id"]
        conn.commit()
    return {"sku": sku, "status": "ok", "notification_id": notification_id}
