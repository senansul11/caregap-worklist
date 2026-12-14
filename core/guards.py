"""Guards. Each is a pure function returning (allowed, reason).

They run inside the pipeline AND again at the moment of approval, so a
stale worklist can never bypass them. They live in code, never in a prompt.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from core.rules import EXCLUDED_STATUSES


class GuardViolation(Exception):
    """Raised when an action is attempted that a guard forbids."""


def _isnull(v) -> bool:
    return v is None or (not isinstance(v, str) and pd.isna(v))


def excluded_guard(row) -> tuple[bool, str]:
    s = row["status_flag"]
    if s in EXCLUDED_STATUSES:
        return False, f"Patient is excluded (status '{s}'). Outreach is never allowed."
    return True, "Patient is not excluded."


def days_since_outreach(row, as_of: date):
    d = row.get("last_outreach_date")
    if _isnull(d):
        return None
    return (pd.Timestamp(as_of) - pd.Timestamp(d)).days


def frequency_guard(row, cfg: dict, as_of: date) -> tuple[bool, str]:
    """D6: contacted within MIN_DAYS_BETWEEN_OUTREACH days -> blocked."""
    days = days_since_outreach(row, as_of)
    if days is not None and days < cfg["MIN_DAYS_BETWEEN_OUTREACH"]:
        return False, (f"Contacted {days} days ago; minimum gap is "
                       f"{cfg['MIN_DAYS_BETWEEN_OUTREACH']} days.")
    if days is None:
        return True, "No previous outreach on file."
    return True, f"Last contact was {days} days ago (minimum {cfg['MIN_DAYS_BETWEEN_OUTREACH']})."


def attempts_guard(row, cfg: dict) -> tuple[bool, str]:
    """D7: too many attempts -> escalate to a human, no auto-draft."""
    n = int(row["outreach_attempts_90d"])
    if n >= cfg["MAX_ATTEMPTS_90D"]:
        return False, f"{n} attempts in 90 days (limit {cfg['MAX_ATTEMPTS_90D']}): route to a human."
    return True, f"{n} attempts in 90 days (limit {cfg['MAX_ATTEMPTS_90D']})."


def consent_guard(row, channel: str) -> tuple[bool, str]:
    if channel == "sms" and not bool(row["consent_sms"]):
        return False, "No SMS consent: an SMS draft is not allowed."
    return True, "Channel is allowed for this patient's consent."


def batch_cap_guard(approvals_today: int, cfg: dict) -> tuple[bool, str]:
    if approvals_today >= cfg["MAX_DAILY_APPROVALS"]:
        return False, (f"Daily batch cap reached: {approvals_today} of "
                       f"{cfg['MAX_DAILY_APPROVALS']} approvals used today.")
    return True, f"{approvals_today} of {cfg['MAX_DAILY_APPROVALS']} approvals used today."


def kill_switch_guard(cfg: dict) -> tuple[bool, str]:
    if not cfg["SYSTEM_ENABLED"]:
        return False, "System paused (kill switch is OFF)."
    return True, "System enabled."


def eligibility_guard(status: str) -> tuple[bool, str]:
    if status in ("ready_sms", "ready_call"):
        return True, "Patient is ready for outreach."
    return False, f"Patient status is '{status}', not ready for outreach."
