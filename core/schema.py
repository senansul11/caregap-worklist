"""Schema + validation (Decision D1: is the row valid enough to use?)."""
from __future__ import annotations

from datetime import date

import pandas as pd

REQUIRED_COLUMNS = {
    "patient_id": "str", "first_name": "str", "age": "int", "ckd_stage": "str",
    "has_diabetes": "bool", "last_egfr_date": "date", "last_uacr_date": "date",
    "last_a1c_date": "date", "phone": "str", "consent_sms": "bool",
    "preferred_language": "str", "status_flag": "str", "upcoming_appt_date": "date",
    "last_outreach_date": "date", "outreach_attempts_90d": "int",
    "missed_appts_12m": "int", "assigned_coordinator": "str",
}
OPTIONAL_COLUMNS = ["clinician_flag"]  # D11: shown only, never interpreted

VALID_STAGES = ["3a", "3b", "4", "5", "5D"]
VALID_LANGUAGES = ["English", "Spanish", "Other"]
VALID_STATUS = ["active", "deceased", "hospice", "transplant", "transferred_care"]
DATE_COLS = ["last_egfr_date", "last_uacr_date", "last_a1c_date",
             "upcoming_appt_date", "last_outreach_date"]
LAB_DATE_COLS = ["last_egfr_date", "last_uacr_date", "last_a1c_date"]
TRUE_WORDS = {"true", "t", "yes", "y", "1"}
FALSE_WORDS = {"false", "f", "no", "n", "0"}


def validate_columns(df: pd.DataFrame) -> list[str]:
    """File-level check. Returns a list of error messages (empty = OK)."""
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    errors = [f"Missing required column: '{c}'" for c in missing]
    if len(df) == 0:
        errors.append("File has no data rows.")
    return errors


def template_csv() -> str:
    """Header-only template with one example row."""
    cols = list(REQUIRED_COLUMNS)
    example = ["P00001", "Alex", "64", "3b", "true", "2026-01-15", "2026-01-15", "2026-03-01",
               "555-0101", "true", "English", "active", "", "", "0", "0", "Coordinator A"]
    return ",".join(cols) + "\n" + ",".join(example) + "\n"


def _parse_date(s: str):
    s = str(s).strip()
    if s == "":
        return None, None
    try:
        return pd.Timestamp(date.fromisoformat(s)), None
    except ValueError:
        return None, "bad"


def _parse_bool(s: str):
    t = str(s).strip().lower()
    if t in TRUE_WORDS:
        return True
    if t in FALSE_WORDS:
        return False
    return None


def _parse_int(s: str):
    try:
        return int(str(s).strip())
    except ValueError:
        return None


def validate_rows(df: pd.DataFrame, as_of: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Row-level checks. Returns (valid_df, quarantine_df).

    quarantine_df has the original text columns plus a 'reasons' column.
    valid_df has typed columns plus days_since_egfr / uacr / a1c.
    Every row keeps its original position in column '_row' (1-based file row).
    """
    raw = df.copy().fillna("").astype(str)
    raw["_row"] = range(1, len(raw) + 1)
    as_of_ts = pd.Timestamp(as_of)

    ids = raw["patient_id"].str.strip()
    dup_ids = set(ids[(ids != "") & ids.duplicated(keep=False)])

    typed_rows, reasons_all = [], []
    for _, r in raw.iterrows():
        reasons: list[str] = []
        pid = r["patient_id"].strip()
        if pid == "":
            reasons.append("blank patient_id")
        elif pid in dup_ids:
            reasons.append(f"duplicate patient_id ({pid})")
        age = _parse_int(r["age"])
        if age is None or not (18 <= age <= 95):
            reasons.append(f"bad age ('{r['age']}', must be 18-95)")
        stage = r["ckd_stage"].strip()
        if stage not in VALID_STAGES:
            reasons.append(f"unknown stage ('{stage}')")
        out = {"_row": r["_row"], "patient_id": pid, "first_name": r["first_name"].strip(),
               "age": age, "ckd_stage": stage, "phone": r["phone"].strip(),
               "assigned_coordinator": r["assigned_coordinator"].strip()}
        for col in ("has_diabetes", "consent_sms"):
            v = _parse_bool(r[col])
            if v is None:
                reasons.append(f"bad boolean in {col} ('{r[col]}')")
            out[col] = v
        for col in DATE_COLS:
            ts, err = _parse_date(r[col])
            if err:
                reasons.append(f"bad date in {col} ('{r[col]}')")
            elif ts is not None and col in LAB_DATE_COLS and ts > as_of_ts:
                reasons.append(f"future lab date in {col} ({r[col]})")
            out[col] = ts
        for col in ("outreach_attempts_90d", "missed_appts_12m"):
            v = _parse_int(r[col])
            if v is None or v < 0:
                reasons.append(f"bad count in {col} ('{r[col]}')")
            out[col] = v
        lang = r["preferred_language"].strip()
        if lang not in VALID_LANGUAGES:
            reasons.append(f"unknown language ('{lang}')")
        out["preferred_language"] = lang
        status = r["status_flag"].strip()
        if status not in VALID_STATUS:
            reasons.append(f"unknown status_flag ('{status}')")
        out["status_flag"] = status
        out["clinician_flag"] = (r["clinician_flag"].strip().lower() in TRUE_WORDS
                                 if "clinician_flag" in raw.columns else False)
        typed_rows.append(out)
        reasons_all.append("; ".join(reasons))

    typed = pd.DataFrame(typed_rows)
    reason_s = pd.Series(reasons_all, index=raw.index)
    bad = reason_s != ""
    quarantine = raw[bad].copy()
    quarantine["reasons"] = reason_s[bad]
    valid = typed[~bad.values].reset_index(drop=True)
    for col in DATE_COLS:
        valid[col] = pd.to_datetime(valid[col])  # all-blank columns would otherwise stay object dtype
    for col, lab in (("last_egfr_date", "egfr"), ("last_uacr_date", "uacr"), ("last_a1c_date", "a1c")):
        valid[f"days_since_{lab}"] = (as_of_ts - valid[col]).dt.days
    return valid, quarantine.reset_index(drop=True)
