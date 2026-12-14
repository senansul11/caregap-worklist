"""Settings persistence (SQLite) and audit-derived state."""
from __future__ import annotations

import json
from datetime import date

from core import audit, config

INT_KEYS = ["MAX_DAILY_APPROVALS", "MIN_DAYS_BETWEEN_OUTREACH", "MAX_ATTEMPTS_90D",
            "APPT_SUPPRESS_DAYS", "UACR_INTERVAL", "A1C_INTERVAL"]


def load_config() -> dict:
    """Defaults from core/config.py, overridden by anything saved in SQLite."""
    cfg = config.defaults()
    with audit.connect() as con:
        for k, v in con.execute("SELECT key, value FROM settings"):
            if k in cfg:
                cfg[k] = json.loads(v)
    return cfg


def validate_setting(key: str, value):
    if key in INT_KEYS:
        v = int(value)
        if v < 0 or (key in ("MAX_DAILY_APPROVALS", "MAX_ATTEMPTS_90D") and v < 1):
            raise ValueError(f"{key} must be a positive whole number.")
        return v
    if key == "LAB_INTERVALS":
        out = {str(k): int(v) for k, v in dict(value).items()}
        if set(out) != {"3a", "3b", "4", "5"} or any(v < 1 for v in out.values()):
            raise ValueError("LAB_INTERVALS needs positive day counts for 3a, 3b, 4 and 5.")
        return out
    if key == "EVAL_STOP_THRESHOLD":
        v = float(value)
        if not 0 < v <= 1:
            raise ValueError("EVAL_STOP_THRESHOLD must be between 0 and 1.")
        return v
    if key == "SYSTEM_ENABLED":
        return bool(value)
    raise ValueError(f"Setting '{key}' cannot be changed.")


def save_setting(key: str, value, user: str, reason: str = "") -> bool:
    """Validate, store and audit one setting (old value, new value, who, when).
    Returns True if the value actually changed."""
    cfg = load_config()
    new = validate_setting(key, value)
    old = cfg[key]
    if new == old:
        return False
    with audit.connect() as con:
        con.execute("INSERT INTO settings (key,value) VALUES (?,?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(new)))
    new_cfg = {**cfg, key: new}
    action = "KILL_SWITCH" if key == "SYSTEM_ENABLED" else "SETTING_CHANGE"
    audit.log(user, "", action, f"{key}: {old} -> {new}", reason or "Changed on Settings page", new_cfg)
    return True


def approvals_today(today: date | None = None) -> int:
    day = (today or date.today()).isoformat()
    with audit.connect() as con:
        return con.execute("SELECT COUNT(*) FROM audit_log WHERE action='APPROVE' AND substr(timestamp,1,10)=?",
                           (day,)).fetchone()[0]


def last_actions() -> dict[str, str]:
    """patient_id -> most recent human action (APPROVE / SKIP / ESCALATE)."""
    with audit.connect() as con:
        rows = con.execute("SELECT patient_id, action FROM audit_log WHERE action IN "
                           "('APPROVE','SKIP','ESCALATE') ORDER BY id").fetchall()
    return dict(rows)


# ---- Sticky exclusion registry ---------------------------------------------
# Once a patient is seen as deceased/hospice/transplant/transferred, a later upload that says
# 'active' is NOT trusted (it is quarantined as a status reversal). Only the owner can release.
def exclusion_registry() -> dict[str, str]:
    with audit.connect() as con:
        return dict(con.execute("SELECT patient_id, status FROM exclusion_registry").fetchall())


def register_exclusions(valid_df, user: str, cfg: dict) -> int:
    """Remember every excluded patient in the loaded file. Returns how many were newly added."""
    from datetime import datetime
    known = exclusion_registry()
    new = [(r.patient_id, r.status_flag) for r in valid_df.itertuples() if r.status_flag != "active"
           and r.patient_id not in known]
    if new:
        with audit.connect() as con:
            con.executemany("INSERT OR IGNORE INTO exclusion_registry VALUES (?,?,?)",
                            [(p, st, datetime.now().isoformat(timespec="seconds")) for p, st in new])
        audit.log(user, "", "REGISTRY_ADD", f"{len(new)} patient(s) added to the exclusion registry",
                  "Excluded patients seen in the loaded file", cfg)
    return len(new)


def release_exclusion(patient_id: str, user: str, reason: str, cfg: dict) -> bool:
    if not reason.strip():
        raise ValueError("A reason is required to release a patient from the exclusion registry.")
    with audit.connect() as con:
        n = con.execute("DELETE FROM exclusion_registry WHERE patient_id=?", (patient_id.strip(),)).rowcount
    if n:
        audit.log(user, patient_id.strip(), "REGISTRY_RELEASE", "released from exclusion registry", reason.strip(), cfg)
    return bool(n)
