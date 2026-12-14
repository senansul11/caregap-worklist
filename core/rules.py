"""Deterministic decision functions (pure, unit-tested).

Every function returns a Decision(id, name, passed, result, reason).
`passed=True` means "this check lets the patient keep moving toward outreach".
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import date

import pandas as pd

EXCLUDED_STATUSES = ("deceased", "hospice", "transplant", "transferred_care")
IN_SCOPE_STAGES = ("3a", "3b", "4", "5")
LAB_LABELS = {"egfr": "kidney function (eGFR)", "uacr": "urine albumin test (UACR)",
              "a1c": "blood sugar (A1c)"}


@dataclass
class Decision:
    id: str
    name: str
    passed: bool
    result: str
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def _isnull(v) -> bool:
    return v is None or (not isinstance(v, str) and pd.isna(v))


def d1_valid() -> Decision:
    return Decision("D1", "Row is valid", True, "valid", "All required fields parsed and passed row checks.")


def d1_invalid(reasons: str) -> Decision:
    return Decision("D1", "Row is valid", False, "quarantined", f"Quarantined: {reasons}")


def d2_in_scope(row) -> Decision:
    stage = row["ckd_stage"]
    if stage == "5D":
        return Decision("D2", "In scope (CKD 3a-5, not dialysis)", False, "out of scope",
                        "Stage 5D = on dialysis. The dialysis unit monitors these patients, so they are out of scope.")
    if stage in IN_SCOPE_STAGES:
        return Decision("D2", "In scope (CKD 3a-5, not dialysis)", True, "in scope", f"CKD stage {stage} is in scope.")
    return Decision("D2", "In scope (CKD 3a-5, not dialysis)", False, "out of scope", f"Stage '{stage}' is not a monitored stage.")


def d3_excluded(row) -> Decision:
    s = row["status_flag"]
    if s in EXCLUDED_STATUSES:
        return Decision("D3", "Not excluded", False, "Excluded",
                        f"Status is '{s}'. Hard exclusion: never contacted, cannot be overridden in the UI.")
    return Decision("D3", "Not excluded", True, "not excluded", "Status is 'active'.")


def overdue_labs(row, cfg: dict) -> list[tuple[str, str]]:
    """List of (lab_key, why) that are overdue. A blank date counts as overdue."""
    out = []
    egfr_int = cfg["LAB_INTERVALS"].get(row["ckd_stage"])
    checks = [("egfr", row.get("days_since_egfr"), egfr_int),
              ("uacr", row.get("days_since_uacr"), cfg["UACR_INTERVAL"])]
    if row.get("has_diabetes") is True or row.get("has_diabetes") == True:  # noqa: E712
        checks.append(("a1c", row.get("days_since_a1c"), cfg["A1C_INTERVAL"]))
    for key, days, interval in checks:
        if interval is None:
            continue
        if _isnull(days):
            out.append((key, "no date on file"))
        elif days > interval:
            out.append((key, f"{int(days)} days since last test (limit {interval})"))
    return out


def d4_overdue_labs(row, cfg: dict) -> Decision:
    labs = overdue_labs(row, cfg)
    if labs:
        txt = "; ".join(f"{LAB_LABELS[k]}: {why}" for k, why in labs)
        return Decision("D4", "Labs overdue", True, ", ".join(k.upper() for k, _ in labs), txt)
    return Decision("D4", "Labs overdue", False, "none overdue", "Every required lab is within its interval.")


def d5_appt_suppresses(row, cfg: dict, as_of: date) -> Decision:
    appt = row.get("upcoming_appt_date")
    if _isnull(appt):
        return Decision("D5", "No appointment covers it", True, "no appointment", "No upcoming appointment on file.")
    days = (pd.Timestamp(appt) - pd.Timestamp(as_of)).days
    if 0 <= days <= cfg["APPT_SUPPRESS_DAYS"]:
        return Decision("D5", "No appointment covers it", False, "suppressed",
                        f"Visit in {days} days (within {cfg['APPT_SUPPRESS_DAYS']}): labs can be drawn then.")
    return Decision("D5", "No appointment covers it", True, "not suppressed",
                    f"Appointment is {days} days away (outside the {cfg['APPT_SUPPRESS_DAYS']}-day window)." if days > 0
                    else "Appointment date is in the past, so it does not cover the labs.")


def d8_channel(row) -> Decision:
    lang = row["preferred_language"]
    if lang not in ("English", "Spanish"):
        return Decision("D8", "Channel", True, "call",
                        f"Language is '{lang}': no template exists, so a coordinator calls (no SMS draft).")
    if not row["consent_sms"]:
        return Decision("D8", "Channel", True, "call", "No SMS consent on file: call only, no SMS draft.")
    return Decision("D8", "Channel", True, "sms", f"SMS consent on file and language is {lang}: SMS template allowed.")


def d11_clinician_review(row) -> Decision:
    if bool(row.get("clinician_flag", False)):
        return Decision("D11", "Clinician review", False, "Clinician review",
                        "The data carries a clinician-review flag. The app shows it and does nothing more.")
    return Decision("D11", "Clinician review", True, "no flag", "No flag in the data. The app never interprets lab values.")
