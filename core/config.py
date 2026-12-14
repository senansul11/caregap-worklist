"""All thresholds in ONE place (spec section 4).

Defaults live here. Runtime changes made on the Settings page are stored in
SQLite (core/state.py) and layered on top of these defaults.
"""
from datetime import date

# --- Editable on the Settings page -------------------------------------------
SYSTEM_ENABLED = True            # KILL SWITCH: the setting that matters most
MAX_DAILY_APPROVALS = 40         # batch cap per day
MIN_DAYS_BETWEEN_OUTREACH = 14
MAX_ATTEMPTS_90D = 3
APPT_SUPPRESS_DAYS = 30
LAB_INTERVALS = {"3a": 365, "3b": 180, "4": 90, "5": 90}
UACR_INTERVAL = 365
A1C_INTERVAL = 180
EVAL_STOP_THRESHOLD = 0.95       # stop if exclusion-accuracy drops below this
SETTINGS_OWNER = "Population Health Manager"

# --- Fixed (not editable in the UI) ------------------------------------------
# "Today" for all date math. Fixed so sample data, tests and eval stay stable.
AS_OF_DATE = date(2026, 12, 1)
CLINIC_PHONE = "555-0100"
RANDOM_STATE = 42
QUARANTINE_ALERT_SHARE = 0.10    # alert owner if more than 10% of rows quarantined

EDITABLE_KEYS = [
    "MAX_DAILY_APPROVALS", "MIN_DAYS_BETWEEN_OUTREACH", "MAX_ATTEMPTS_90D",
    "APPT_SUPPRESS_DAYS", "LAB_INTERVALS", "UACR_INTERVAL", "A1C_INTERVAL",
    "EVAL_STOP_THRESHOLD",
]


def defaults() -> dict:
    """Return a fresh dict of every default setting."""
    return {
        "SYSTEM_ENABLED": SYSTEM_ENABLED,
        "MAX_DAILY_APPROVALS": MAX_DAILY_APPROVALS,
        "MIN_DAYS_BETWEEN_OUTREACH": MIN_DAYS_BETWEEN_OUTREACH,
        "MAX_ATTEMPTS_90D": MAX_ATTEMPTS_90D,
        "APPT_SUPPRESS_DAYS": APPT_SUPPRESS_DAYS,
        "LAB_INTERVALS": dict(LAB_INTERVALS),
        "UACR_INTERVAL": UACR_INTERVAL,
        "A1C_INTERVAL": A1C_INTERVAL,
        "EVAL_STOP_THRESHOLD": EVAL_STOP_THRESHOLD,
        "SETTINGS_OWNER": SETTINGS_OWNER,
        "AS_OF_DATE": AS_OF_DATE.isoformat(),
        "CLINIC_PHONE": CLINIC_PHONE,
        "QUARANTINE_ALERT_SHARE": QUARANTINE_ALERT_SHARE,
    }
