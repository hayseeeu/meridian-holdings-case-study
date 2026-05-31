"""Central configuration. Edit MODEL_ID / REGION_NAME / MAX_TOKENS here."""

import os

from dotenv import load_dotenv

load_dotenv()

MODEL_ID = "us.amazon.nova-pro-v1:0"
REGION_NAME = "us-east-2"
MAX_TOKENS = 10000

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL not set in .env")

APPROVED_CALLOUTS: list[str] = [
    "Runs small — size up",
    "Runs large — size down",
    "Runs slim — size up for a relaxed fit",
    "Boxy fit — size down for a tailored look",
    "Best for athletic build",
    "Best for narrow shoulders",
    "True to size — see size guide for measurements",
]

DEFAULT_POLICIES: dict[str, dict] = {
    "fit_threshold": {"value": 0.18},
    "fit_window_days": {"value": 14},
    "fit_reasons": {"value": ["too small", "too large", "size off"]},
    "outcome_check_days": {"value": 60},
    "meta_drift_pct": {"value": 0.40},
}
