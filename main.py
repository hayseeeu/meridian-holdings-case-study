"""Entry point. Runs the Returns/Fit functional loop end-to-end.

Usage:
    # one-time setup (creates tables + seeds demo data):
    uv run python -m schema.init_db

    # run the loop:
    uv run python main.py

    # run the meta-loop (after a few decisions exist):
    uv run python main.py meta
"""

from __future__ import annotations

import sys

from agents import run_meta_loop, run_returns_fit_loop


BANNER = """
╔══════════════════════════════════════════════════════════════════════╗
║  Meridian Holdings Substrate · Returns/Fit Functional Loop           ║
║  Sense → Decide → Gate → Act → Learn                                 ║
╚══════════════════════════════════════════════════════════════════════╝
"""


def run_returns_fit() -> None:
    print(BANNER)
    run_returns_fit_loop()


def run_meta() -> None:
    print("\n--- META-LOOP ---")
    run_meta_loop(actor="returns-fit-loop")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "loop"
    if mode == "meta":
        run_meta()
    else:
        run_returns_fit()
