"""Deterministic, typed tools the agent can call.

The point of this module is to bound the loop's freedom: the agent can ONLY
do what's exposed here. Each tool returns a typed status and writes to the
substrate (or a mocked side-effect table).
"""

from tools.substrate import (
    query_fit_candidates,
    get_policy,
    get_approved_callouts,
)
from tools.shopify import update_pdp
from tools.wecom import notify_factory
from tools.gate import request_approval, await_approval_decision
from tools.decision_log import log_decision

__all__ = [
    "query_fit_candidates",
    "get_policy",
    "get_approved_callouts",
    "update_pdp",
    "notify_factory",
    "request_approval",
    "await_approval_decision",
    "log_decision",
]
