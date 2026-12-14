"""Data -> Decide -> Guard -> Worklist.

One final `status` per patient, with a FIXED precedence:
quarantine -> excluded -> out_of_scope -> not_overdue -> suppressed_appt
-> blocked_frequency -> escalate -> ready_sms / ready_call
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

from core import guards, messages, model, rules, schema
from core.rules import Decision

STATUSES = ["quarantine", "excluded", "out_of_scope", "not_overdue", "suppressed_appt",
            "blocked_frequency", "escalate", "ready_sms", "ready_call"]
ACTIONABLE = ("ready_sms", "ready_call", "escalate")
SEVERITY_TIER = {"4": 0, "5": 0, "3b": 1, "3a": 2}


def as_of_date(cfg: dict) -> date:
    v = cfg["AS_OF_DATE"]
    return v if isinstance(v, date) else date.fromisoformat(v)


def evaluate_row(row, cfg: dict) -> dict:
    """Run every decision for one validated patient row. Pure function."""
    as_of = as_of_date(cfg)
    d2, d3 = rules.d2_in_scope(row), rules.d3_excluded(row)
    d4, d5 = rules.d4_overdue_labs(row, cfg), rules.d5_appt_suppresses(row, cfg, as_of)
    ok6, why6 = guards.frequency_guard(row, cfg, as_of)
    d6 = Decision("D6", "Contacted recently?", ok6, "ok" if ok6 else "blocked", why6)
    ok7, why7 = guards.attempts_guard(row, cfg)
    d7 = Decision("D7", "Too many attempts?", ok7, "ok" if ok7 else "escalate", why7)
    d8, d11 = rules.d8_channel(row), rules.d11_clinician_review(row)

    if not d3.passed:
        status, why = "excluded", d3.reason
    elif not d2.passed:
        status, why = "out_of_scope", d2.reason
    elif not d4.passed:
        status, why = "not_overdue", d4.reason
    elif not d5.passed:
        status, why = "suppressed_appt", d5.reason
    elif not d6.passed:
        status, why = "blocked_frequency", d6.reason
    elif not d7.passed:
        status, why = "escalate", d7.reason
    else:
        status = "ready_sms" if d8.result == "sms" else "ready_call"
        why = d8.reason
    return {"status": status, "reason": why, "channel": d8.result,
            "overdue_keys": [k for k, _ in rules.overdue_labs(row, cfg)],
            "decisions": [d2, d3, d4, d5, d6, d7, d8, d11]}


def message_for(row, cfg: dict, overdue_keys: list[str]) -> str | None:
    """SMS draft, or None when the channel is a call / language has no template."""
    if row["preferred_language"] not in messages.TEMPLATES or not row["consent_sms"]:
        return None
    return messages.render(row["preferred_language"], row["first_name"], overdue_keys, cfg["CLINIC_PHONE"])


@dataclass
class PipelineResult:
    all_df: pd.DataFrame
    valid_df: pd.DataFrame
    quarantine_df: pd.DataFrame


def validate(raw: pd.DataFrame, cfg: dict, registry: dict | None = None):
    """Schema + row checks, plus the sticky-exclusion check: a patient earlier recorded as excluded
    who now appears as 'active' is quarantined as a status reversal (never trusted silently)."""
    errors = schema.validate_columns(raw)
    if errors:
        raise ValueError("; ".join(errors))
    valid, quarantine = schema.validate_rows(raw, as_of_date(cfg))
    if registry and len(valid):
        rev = valid["patient_id"].isin(registry) & (valid["status_flag"] == "active")
        if rev.any():
            raw_s = raw.copy().fillna("").astype(str)
            raw_s["_row"] = range(1, len(raw_s) + 1)
            moved = raw_s[raw_s["_row"].isin(valid.loc[rev, "_row"])].copy()
            moved["reasons"] = moved["patient_id"].str.strip().map(
                lambda p: f"status reversal: earlier recorded as '{registry[p]}', now 'active' "
                          "(owner must release the patient to accept this)")
            quarantine = pd.concat([quarantine, moved]).sort_values("_row").reset_index(drop=True)
            valid = valid[~rev].reset_index(drop=True)
    return valid, quarantine


def run(raw: pd.DataFrame, cfg: dict, registry: dict | None = None) -> PipelineResult:
    """Validate the raw upload and decide a status for every received row."""
    valid, quarantine = validate(raw, cfg, registry)

    records = []
    for _, row in quarantine.iterrows():
        d1 = rules.d1_invalid(row["reasons"])
        records.append({"_row": row["_row"], "patient_id": row["patient_id"], "first_name": row["first_name"],
                        "ckd_stage": row["ckd_stage"], "status": "quarantine", "reason": d1.reason,
                        "channel": "", "overdue_labs": "", "score": None, "rank": None, "top_drivers": "",
                        "coordinator": row["assigned_coordinator"], "clinician_flag": False,
                        "trace": [d1.to_dict()], "message": None})
    scores = model.score(valid) if len(valid) else pd.Series(dtype=float)
    feats = model.make_features(valid) if len(valid) else None
    for i, row in valid.iterrows():
        ev = evaluate_row(row, cfg)
        actionable = ev["status"] in ACTIONABLE
        trace = [rules.d1_valid()] + ev["decisions"]
        trace_dicts = [d.to_dict() for d in trace]
        records.append({
            "_row": row["_row"], "patient_id": row["patient_id"], "first_name": row["first_name"],
            "ckd_stage": row["ckd_stage"], "status": ev["status"], "reason": ev["reason"],
            "channel": ev["channel"] if actionable else "",
            "overdue_labs": ", ".join(k.upper() for k in ev["overdue_keys"]),
            "score": float(scores[i]), "rank": None,
            "top_drivers": "; ".join(model.top_features(feats.loc[i])) if actionable else "",
            "coordinator": row["assigned_coordinator"], "clinician_flag": bool(row["clinician_flag"]),
            "trace": trace_dicts,
            "message": message_for(row, cfg, ev["overdue_keys"]) if ev["status"] == "ready_sms" else None,
        })
    df = pd.DataFrame(records)
    df["severity_tier"] = df["ckd_stage"].map(SEVERITY_TIER).fillna(9).astype(int)
    # Ready patients rank first (they are what a coordinator approves); escalations follow because they
    # need a human decision, not an approval. Within each group: severity tier, then model score.
    df["_esc"] = (df["status"] == "escalate").astype(int)
    act = df[df["status"].isin(ACTIONABLE)].sort_values(
        ["_esc", "severity_tier", "score", "patient_id"], ascending=[True, True, False, True])
    df.loc[act.index, "rank"] = range(1, len(act) + 1)
    # D9 / D10 entries added to the trace now that rank is known
    for idx, r in df.iterrows():
        if r["status"] == "quarantine":
            continue
        if r["status"] in ACTIONABLE:
            d9 = Decision("D9", "Priority", True, f"rank {int(r['rank'])}",
                          f"Ready patients first, then escalations. Within each: severity tier {r['severity_tier']} (stage 4/5, then 3b, then 3a), then model "
                          f"non-response score {r['score']:.2f}. Top drivers: {r['top_drivers']}.")
            d10 = Decision("D10", "Approve / Skip / Escalate", True, "waiting for a human",
                           "A coordinator must click Approve, Skip (reason required) or Escalate. Nothing is sent automatically.")
        else:
            d9 = Decision("D9", "Priority", True, "not ranked", "Only patients ready for outreach or escalation are ranked.")
            d10 = Decision("D10", "Approve / Skip / Escalate", False, "no action",
                           f"Status is '{r['status']}', so there is nothing for a human to approve.")
        df.at[idx, "trace"] = sorted(r["trace"] + [d9.to_dict(), d10.to_dict()], key=lambda d: int(d["id"][1:]))
    df = df.drop(columns="_esc").sort_values("_row").reset_index(drop=True)
    return PipelineResult(df, valid, quarantine)
