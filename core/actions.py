"""Approve / Skip / Escalate. Every guard is re-checked at the moment of the click."""
from __future__ import annotations

import pandas as pd

from core import audit, guards, pipeline, state
from core.guards import GuardViolation

ACTION_STATUS = {"APPROVE": "sent_simulated", "SKIP": "skipped", "ESCALATE": "escalated_by_human"}


def approval_checks(user: str, valid_row, cfg: dict, approvals_today: int, already: str | None) -> list[tuple[str, bool, str]]:
    """Fresh evaluation of every guard. Returns [(guard name, allowed, reason)]."""
    out: list[tuple[str, bool, str]] = []
    out.append(("Kill switch", *guards.kill_switch_guard(cfg)))
    out.append(("Name entered", bool(user.strip()), "Enter your name in the sidebar first." if not user.strip()
                else f"Acting as {user.strip()}."))
    if valid_row is None:
        out.append(("Valid row", False, "Row is quarantined (D1). It cannot be actioned."))
        return out
    ev = pipeline.evaluate_row(valid_row, cfg)
    out.append(("Excluded patient", *guards.excluded_guard(valid_row)))
    out.append(("Eligibility", *guards.eligibility_guard(ev["status"])))
    out.append(("Contact frequency", *guards.frequency_guard(valid_row, cfg, pipeline.as_of_date(cfg))))
    out.append(("Attempt limit", *guards.attempts_guard(valid_row, cfg)))
    out.append(("SMS consent", *guards.consent_guard(valid_row, ev["channel"])))
    out.append(("Daily batch cap", *guards.batch_cap_guard(approvals_today, cfg)))
    out.append(("Not already actioned", already is None,
                "No earlier action on this patient." if already is None else f"Already actioned ({already})."))
    return out


def _row(valid_df: pd.DataFrame, patient_id: str):
    m = valid_df[valid_df["patient_id"] == patient_id]
    return m.iloc[0] if len(m) else None


def approve(user: str, patient_id: str, valid_df: pd.DataFrame, cfg: dict) -> str:
    """Simulated send. Raises GuardViolation (and logs BLOCKED) if any guard fails."""
    row = _row(valid_df, patient_id)
    checks = approval_checks(user, row, cfg, state.approvals_today(), state.last_actions().get(patient_id))
    failed = [f"{n}: {why}" for n, ok, why in checks if not ok]
    if failed:
        audit.log(user, patient_id, "BLOCKED", "approval refused", " | ".join(failed), cfg)
        raise GuardViolation(" | ".join(failed))
    channel = pipeline.evaluate_row(row, cfg)["channel"]
    audit.log(user, patient_id, "APPROVE", f"sent (simulated) via {channel}",
              "All guards passed at click time. Nothing was actually sent.", cfg)
    return f"Approved: simulated {channel} outreach to {patient_id}."


def _human_action(user, patient_id, valid_df, cfg, action, decision, reason):
    row = _row(valid_df, patient_id)
    checks = approval_checks(user, row, cfg, 0, state.last_actions().get(patient_id))
    must = {"Kill switch", "Name entered", "Valid row", "Excluded patient", "Not already actioned"}
    failed = [f"{n}: {why}" for n, ok, why in checks if not ok and n in must]
    status = pipeline.evaluate_row(row, cfg)["status"] if row is not None else "quarantine"
    if status not in pipeline.ACTIONABLE:
        failed.append(f"Eligibility: status is '{status}', so there is nothing to {action.lower()}.")
    if failed:
        audit.log(user, patient_id, "BLOCKED", f"{action.lower()} refused", " | ".join(failed), cfg)
        raise GuardViolation(" | ".join(failed))
    audit.log(user, patient_id, action, decision, reason, cfg)
    return f"{action.title()} recorded for {patient_id}."


def skip(user: str, patient_id: str, valid_df: pd.DataFrame, cfg: dict, reason: str) -> str:
    if not reason.strip():
        raise GuardViolation("A reason is required to skip.")
    return _human_action(user, patient_id, valid_df, cfg, "SKIP", "skipped by coordinator", reason.strip())


def escalate(user: str, patient_id: str, valid_df: pd.DataFrame, cfg: dict, reason: str = "") -> str:
    return _human_action(user, patient_id, valid_df, cfg, "ESCALATE", "escalated to a human",
                         reason.strip() or "Escalated by coordinator.")


def overlay_status(df: pd.DataFrame) -> pd.DataFrame:
    """Replace status for patients a human has already actioned."""
    acts = state.last_actions()
    out = df.copy()
    out["pipeline_status"] = out["status"]
    mask = out["patient_id"].isin(acts) & out["status"].isin(pipeline.ACTIONABLE)
    out.loc[mask, "status"] = out.loc[mask, "patient_id"].map(lambda p: ACTION_STATUS[acts[p]])
    return out
