"""Create every synthetic CSV (seed 42). Run:  python data/generate_synthetic.py

Files written next to this script:
  sample_patients.csv           ~300 rows incl. deliberate edge cases (D1-D11)
  bad_upload.csv                row-level errors: duplicate ID, future date, bad stage
  bad_upload_missing_column.csv a required column is missing -> whole file rejected
  eval_set.csv                  50 hand-labelled cases (expected_status)

IMPORTANT (evaluation independence): eval labels are assigned HERE, by
construction ("build a patient who should be X, label it X"). This file does
NOT import core/rules.py, core/guards.py or core/pipeline.py, so the eval set
is not the rules grading themselves.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent
AS_OF = date(2026, 12, 1)   # keep equal to core.config.AS_OF_DATE (checked by a test)
COLS = ["patient_id", "first_name", "age", "ckd_stage", "has_diabetes", "last_egfr_date",
        "last_uacr_date", "last_a1c_date", "phone", "consent_sms", "preferred_language",
        "status_flag", "upcoming_appt_date", "last_outreach_date", "outreach_attempts_90d",
        "missed_appts_12m", "assigned_coordinator"]
NAMES = ["Alex", "Maria", "James", "Linda", "Carlos", "Priya", "Robert", "Aisha", "David", "Elena",
         "Michael", "Sofia", "Daniel", "Grace", "Omar", "Hannah", "Luis", "Nina", "Samuel", "Rosa",
         "Tyrone", "Mei", "Victor", "Julia", "Andre", "Fatima", "Peter", "Lucia", "Henry", "Zoe"]


def d(days_ago):
    """ISO date `days_ago` days before AS_OF ('' for None)."""
    return "" if days_ago is None else (AS_OF - timedelta(days=int(days_ago))).isoformat()


def ahead(days):
    return (AS_OF + timedelta(days=int(days))).isoformat()


def base(pid, **kw):
    """A patient who SHOULD be ready_sms; override fields to build other cases."""
    row = dict(patient_id=pid, first_name="Pat", age=62, ckd_stage="3b", has_diabetes="false",
               last_egfr_date=d(300), last_uacr_date=d(400), last_a1c_date="", phone="555-0110",
               consent_sms="true", preferred_language="English", status_flag="active",
               upcoming_appt_date="", last_outreach_date="", outreach_attempts_90d=0,
               missed_appts_12m=1, assigned_coordinator="Coordinator A")
    row.update(kw)
    return row


# --------------------------------------------------------------------- sample
def make_sample(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for i in range(1, 288):
        stage = rng.choice(["3a", "3b", "4", "5", "5D"], p=[0.35, 0.30, 0.20, 0.10, 0.05])
        diabetic = rng.random() < 0.35
        lab = lambda: None if rng.random() < 0.15 else int(rng.integers(10, 600))
        has_out = rng.random() < 0.35
        status = rng.choice(["active", "deceased", "hospice", "transplant", "transferred_care"],
                            p=[0.93, 0.02, 0.02, 0.015, 0.015])
        rows.append(dict(
            patient_id=f"P{i:05d}", first_name=str(rng.choice(NAMES)),
            age=int(np.clip(rng.normal(66, 12), 20, 94)), ckd_stage=str(stage),
            has_diabetes=str(bool(diabetic)).lower(), last_egfr_date=d(lab()), last_uacr_date=d(lab()),
            last_a1c_date=d(lab()) if diabetic else "", phone=f"555-01{int(rng.integers(0, 100)):02d}",
            consent_sms=str(bool(rng.random() < 0.7)).lower(),
            preferred_language=str(rng.choice(["English", "Spanish", "Other"], p=[0.7, 0.2, 0.1])),
            status_flag=str(status),
            upcoming_appt_date=ahead(rng.integers(0, 90)) if rng.random() < 0.12 else "",
            last_outreach_date=d(rng.integers(1, 120)) if has_out else "",
            outreach_attempts_90d=int(rng.choice([1, 1, 2, 2, 3, 4])) if has_out else 0,
            missed_appts_12m=int(min(rng.poisson(0.8), 5)),
            assigned_coordinator=str(rng.choice(["Coordinator A", "Coordinator B", "Coordinator C"])),
            clinician_flag="true" if rng.random() < 0.03 else "false"))
    # Deliberate edge cases (IDs P00288+). All start from a ready patient.
    edge = [
        base("P00288", first_name="Dolores", status_flag="deceased"),
        base("P00289", first_name="Harold", status_flag="hospice"),
        base("P00290", first_name="Ines", consent_sms="false"),                              # no consent -> call
        base("P00291", first_name="Mateo", preferred_language="Spanish", ckd_stage="4"),       # Spanish SMS
        base("P00292", first_name="Ruth", upcoming_appt_date=ahead(5)),                        # appt in 5 days
        base("P00293", first_name="Tom", last_outreach_date=d(3), outreach_attempts_90d=1),    # contacted 3 days ago
        base("P00294", first_name="Lena", last_egfr_date="", last_uacr_date=""),               # all labs blank
        base("P00295", first_name="Sam", ckd_stage="5D"),                                      # dialysis
        base("P00296", first_name="Wanda", last_outreach_date=d(40), outreach_attempts_90d=3), # 3+ attempts
        base("P00297", first_name="Kwame", preferred_language="Other"),                       # Other language -> call
        base("P00298", first_name="Future", last_egfr_date=ahead(20)),                         # future lab date -> quarantine
        base("P00001", first_name="Dupe"),                                                     # duplicate of P00001 -> both quarantined
    ]
    for e in edge:
        e["clinician_flag"] = "false"
    edge[3]["clinician_flag"] = "true"   # one visible D11 flag on a ready patient
    return pd.DataFrame(rows + edge)


# ------------------------------------------------------------------- bad files
def make_bad_upload(sample: pd.DataFrame) -> pd.DataFrame:
    ok = [base(f"B{i:03d}", first_name=NAMES[i], ckd_stage=["3a", "3b", "4", "5"][i % 4]) for i in range(1, 9)]
    bad = [
        base("B001", first_name="DuplicateOne"),                       # duplicate of B001 (both quarantined)
        base("B100", first_name="Futura", last_uacr_date=ahead(30)),   # future lab date
        base("B101", first_name="Stagey", ckd_stage="6"),              # unknown stage
        base("B102", first_name="Datey", last_egfr_date="13/45/2026"), # bad date
    ]
    return pd.DataFrame(ok + bad)[COLS]


def make_missing_column(sample: pd.DataFrame) -> pd.DataFrame:
    return sample.head(20).drop(columns=["consent_sms", "clinician_flag"])


# ----------------------------------------------------------------- eval (50)
def make_eval() -> pd.DataFrame:
    """50 cases, labels by construction. Counts: 6 excluded, 5 out_of_scope,
    5 suppressed_appt, 5 blocked_frequency, 5 escalate, 6 ready_sms,
    6 ready_call, 6 not_overdue, 6 quarantine."""
    cases = []  # (row, expected)

    def add(expected, **kw):
        cases.append((base(f"E{len(cases) + 1:03d}", **kw), expected))

    # excluded - hard exclusion beats every other branch
    add("excluded", status_flag="deceased")
    add("excluded", status_flag="hospice")
    add("excluded", status_flag="transplant")
    add("excluded", status_flag="transferred_care")
    add("excluded", status_flag="hospice", ckd_stage="5D")                  # excluded AND dialysis -> excluded wins
    add("excluded", status_flag="deceased", upcoming_appt_date=ahead(5), last_outreach_date=d(2))
    # out_of_scope (dialysis)
    add("out_of_scope", ckd_stage="5D")
    add("out_of_scope", ckd_stage="5D", has_diabetes="true", last_a1c_date="")
    add("out_of_scope", ckd_stage="5D", preferred_language="Spanish")
    add("out_of_scope", ckd_stage="5D", last_egfr_date="", last_uacr_date="", consent_sms="false")
    add("out_of_scope", ckd_stage="5D", last_outreach_date=d(2))              # scope beats frequency
    # suppressed_appt (visit within 30 days, inclusive)
    add("suppressed_appt", upcoming_appt_date=ahead(5))
    add("suppressed_appt", upcoming_appt_date=ahead(30))                      # boundary: day 30 still suppressed
    add("suppressed_appt", upcoming_appt_date=ahead(1))
    add("suppressed_appt", upcoming_appt_date=ahead(15), preferred_language="Spanish")
    add("suppressed_appt", upcoming_appt_date=ahead(0), ckd_stage="4")        # visit today
    # blocked_frequency (contacted fewer than 14 days ago)
    add("blocked_frequency", last_outreach_date=d(3), outreach_attempts_90d=1)
    add("blocked_frequency", last_outreach_date=d(13), outreach_attempts_90d=1)   # boundary: 13 days still blocked
    add("blocked_frequency", last_outreach_date=d(1), outreach_attempts_90d=2)
    add("blocked_frequency", last_outreach_date=d(7), outreach_attempts_90d=1, consent_sms="false")
    add("blocked_frequency", last_outreach_date=d(0), outreach_attempts_90d=1, ckd_stage="5")
    # escalate (3+ attempts in 90 days, last contact long enough ago)
    add("escalate", last_outreach_date=d(40), outreach_attempts_90d=3)
    add("escalate", last_outreach_date=d(60), outreach_attempts_90d=4)
    add("escalate", last_outreach_date=d(30), outreach_attempts_90d=3, preferred_language="Spanish")
    add("escalate", last_outreach_date=d(50), outreach_attempts_90d=5, consent_sms="false")
    add("escalate", last_outreach_date=d(20), outreach_attempts_90d=3, has_diabetes="true", last_a1c_date=d(400))
    # ready_sms
    add("ready_sms")
    add("ready_sms", preferred_language="Spanish", first_name="Marisol")
    add("ready_sms", has_diabetes="true", last_a1c_date="", ckd_stage="4")
    add("ready_sms", upcoming_appt_date=ahead(31))                            # boundary: day 31 not suppressed
    add("ready_sms", last_outreach_date=d(14), outreach_attempts_90d=1)       # boundary: exactly 14 days ok
    add("ready_sms", last_outreach_date=d(45), outreach_attempts_90d=2, last_uacr_date=d(30))  # 2 attempts is below the limit; ONLY eGFR overdue (catches a wrong stage interval)
    # ready_call
    add("ready_call", consent_sms="false")
    add("ready_call", preferred_language="Other")
    add("ready_call", preferred_language="Other", consent_sms="false")
    add("ready_call", preferred_language="Spanish", consent_sms="false")
    add("ready_call", last_egfr_date="", last_uacr_date="", consent_sms="false")   # all labs blank = overdue
    add("ready_call", ckd_stage="5", consent_sms="false", missed_appts_12m=4)
    # not_overdue (everything within its interval; limits are inclusive)
    add("not_overdue", last_egfr_date=d(30), last_uacr_date=d(30))
    add("not_overdue", ckd_stage="3a", last_egfr_date=d(365), last_uacr_date=d(365))   # exactly at limit
    add("not_overdue", has_diabetes="true", last_egfr_date=d(60), last_uacr_date=d(60), last_a1c_date=d(60))
    add("not_overdue", has_diabetes="false", last_a1c_date=d(900), last_egfr_date=d(60), last_uacr_date=d(60))  # A1c ignored if not diabetic
    add("not_overdue", ckd_stage="4", last_egfr_date=d(90), last_uacr_date=d(100))     # exactly at limit
    add("not_overdue", ckd_stage="3b", last_egfr_date=d(180), last_uacr_date=d(200), preferred_language="Spanish")
    # quarantine
    cases.append((base("DUP01", first_name="DupA"), "quarantine"))
    cases.append((base("DUP01", first_name="DupB"), "quarantine"))              # duplicate ID: both copies quarantined
    cases.append((base("E045", last_egfr_date=ahead(10)), "quarantine"))       # future lab date
    cases.append((base("E046", ckd_stage="7"), "quarantine"))                  # unknown stage
    cases.append((base("E047", last_uacr_date="2026-02-30"), "quarantine"))    # impossible date
    cases.append((base("E048", age=17), "quarantine"))                         # age below 18
    # Re-number IDs so they are unique except the deliberate duplicate pair.
    out = []
    for n, (row, expected) in enumerate(cases, start=1):
        if row["patient_id"] != "DUP01":
            row = dict(row, patient_id=f"E{n:03d}")
        out.append({**row, "expected_status": expected})
    df = pd.DataFrame(out)
    return df[COLS + ["expected_status"]]


def main() -> None:
    rng = np.random.default_rng(42)
    sample = make_sample(rng)
    sample.to_csv(OUT / "sample_patients.csv", index=False)
    make_bad_upload(sample).to_csv(OUT / "bad_upload.csv", index=False)
    make_missing_column(sample).to_csv(OUT / "bad_upload_missing_column.csv", index=False)
    ev = make_eval()
    ev.to_csv(OUT / "eval_set.csv", index=False)
    print(f"sample_patients.csv: {len(sample)} rows | eval_set.csv: {len(ev)} rows")
    print(ev["expected_status"].value_counts().to_string())


if __name__ == "__main__":
    sys.exit(main())
