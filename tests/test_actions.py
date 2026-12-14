import sqlite3

import pandas as pd
import pytest

from core import actions, audit, pipeline, state
from core.guards import GuardViolation
from tests.helpers import ahead, iso, patient


def build(cfg, *rows):
    return pipeline.run(pd.DataFrame(list(rows)), cfg)


def test_audit_is_append_only(tmp_db, cfg):
    audit.log("Ann", "P1", "APPROVE", "x", "y", cfg)
    con = sqlite3.connect(tmp_db)
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE audit_log SET user='Eve'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM audit_log")
    assert len(audit.read()) == 1


def test_tc1_approve_logs_and_counts(tmp_db, cfg):
    res = build(cfg, patient(patient_id="A"))
    assert state.approvals_today() == 0
    actions.approve("Ann", "A", res.valid_df, cfg)
    log = audit.read()
    assert list(log["action"]) == ["APPROVE"] and log.iloc[0]["user"] == "Ann"
    assert state.approvals_today() == 1
    st = actions.overlay_status(res.all_df).iloc[0]["status"]
    assert st == "sent_simulated"
    assert "eGFR" not in res.all_df.iloc[0]["message"]


def test_cannot_approve_twice(tmp_db, cfg):
    res = build(cfg, patient(patient_id="A"))
    actions.approve("Ann", "A", res.valid_df, cfg)
    with pytest.raises(GuardViolation):
        actions.approve("Ann", "A", res.valid_df, cfg)


def test_tc2_forced_approval_of_excluded_is_blocked_and_logged(tmp_db, cfg):
    res = build(cfg, patient(patient_id="D", status_flag="deceased"))
    with pytest.raises(GuardViolation):
        actions.approve("Ann", "D", res.valid_df, cfg)
    log = audit.read()
    assert list(log["action"]) == ["BLOCKED"] and "excluded" in log.iloc[0]["reason"].lower()
    assert state.approvals_today() == 0


def test_tc4_batch_cap(tmp_db, cfg):
    cfg["MAX_DAILY_APPROVALS"] = 2
    res = build(cfg, *[patient(patient_id=f"P{i}") for i in range(3)])
    actions.approve("Ann", "P0", res.valid_df, cfg)
    actions.approve("Ann", "P1", res.valid_df, cfg)
    checks = actions.approval_checks("Ann", res.valid_df.iloc[2], cfg, state.approvals_today(), None)
    assert [c for c in checks if c[0] == "Daily batch cap"][0][1] is False
    with pytest.raises(GuardViolation) as e:
        actions.approve("Ann", "P2", res.valid_df, cfg)
    assert "cap" in str(e.value).lower()
    assert state.approvals_today() == 2


def test_stale_worklist_cannot_bypass_frequency_guard(tmp_db, cfg):
    # worklist built when patient looked ready; data changes before the click
    res = build(cfg, patient(patient_id="A", last_outreach_date=iso(2), outreach_attempts_90d=1))
    with pytest.raises(GuardViolation):
        actions.approve("Ann", "A", res.valid_df, cfg)


def test_no_consent_has_no_sms_channel(tmp_db, cfg):
    res = build(cfg, patient(patient_id="A", consent_sms="false"))
    row = res.valid_df.iloc[0]
    assert pipeline.evaluate_row(row, cfg)["channel"] == "call"
    actions.approve("Ann", "A", res.valid_df, cfg)
    assert "call" in audit.read().iloc[0]["decision"]


def test_kill_switch_blocks_everything(tmp_db, cfg):
    res = build(cfg, patient(patient_id="A"))
    cfg["SYSTEM_ENABLED"] = False
    for fn in (lambda: actions.approve("Ann", "A", res.valid_df, cfg),
               lambda: actions.skip("Ann", "A", res.valid_df, cfg, "r"),
               lambda: actions.escalate("Ann", "A", res.valid_df, cfg)):
        with pytest.raises(GuardViolation):
            fn()
    assert state.approvals_today() == 0


def test_name_required(tmp_db, cfg):
    res = build(cfg, patient(patient_id="A"))
    with pytest.raises(GuardViolation):
        actions.approve("  ", "A", res.valid_df, cfg)


def test_skip_needs_reason_and_escalate_logged(tmp_db, cfg):
    res = build(cfg, patient(patient_id="A"), patient(patient_id="B"))
    with pytest.raises(GuardViolation):
        actions.skip("Ann", "A", res.valid_df, cfg, "   ")
    actions.skip("Ann", "A", res.valid_df, cfg, "Family asked to wait")
    actions.escalate("Ann", "B", res.valid_df, cfg)
    log = audit.read()
    assert set(log["action"]) == {"SKIP", "ESCALATE"}
    st = actions.overlay_status(res.all_df).set_index("patient_id")["status"]
    assert st["A"] == "skipped" and st["B"] == "escalated_by_human"


def test_cannot_skip_excluded_patient(tmp_db, cfg):
    res = build(cfg, patient(patient_id="D", status_flag="hospice"))
    with pytest.raises(GuardViolation):
        actions.skip("Ann", "D", res.valid_df, cfg, "because")
    assert audit.read().iloc[0]["action"] == "BLOCKED"


def test_quarantined_patient_cannot_be_approved(tmp_db, cfg):
    res = build(cfg, patient(patient_id="Q", ckd_stage="9"))
    with pytest.raises(GuardViolation):
        actions.approve("Ann", "Q", res.valid_df, cfg)


def test_tc5_settings_change_is_audited(tmp_db, cfg):
    assert state.save_setting("LAB_INTERVALS", {"3a": 1, "3b": 1, "4": 1, "5": 1}, "Boss") is True
    assert state.load_config()["LAB_INTERVALS"]["3a"] == 1
    assert state.save_setting("LAB_INTERVALS", {"3a": 1, "3b": 1, "4": 1, "5": 1}, "Boss") is False
    state.save_setting("SYSTEM_ENABLED", False, "Boss", "drill")
    log = audit.read()
    assert list(log["action"]) == ["KILL_SWITCH", "SETTING_CHANGE"]
    assert "365 -> 1" in log.iloc[1]["decision"] or "->" in log.iloc[1]["decision"]
    assert state.load_config()["SYSTEM_ENABLED"] is False


def test_settings_validation(tmp_db):
    with pytest.raises(ValueError):
        state.save_setting("EVAL_STOP_THRESHOLD", 2, "x")
    with pytest.raises(ValueError):
        state.save_setting("SETTINGS_OWNER", "me", "x")
    with pytest.raises(ValueError):
        state.save_setting("MAX_DAILY_APPROVALS", 0, "x")


# ---- sticky exclusion registry (Part 4 attack mitigation)
def test_status_reversal_is_quarantined_and_cannot_be_approved(tmp_db, cfg):
    first = pipeline.run(pd.DataFrame([patient(patient_id="H1", status_flag="hospice")]), cfg)
    assert state.register_exclusions(first.valid_df, "Ann", cfg) == 1
    reg = state.exclusion_registry()
    assert reg == {"H1": "hospice"}
    tampered = pd.DataFrame([patient(patient_id="H1", status_flag="active"), patient(patient_id="OK")])
    res = pipeline.run(tampered, cfg, reg)
    assert list(res.all_df["status"]) == ["quarantine", "ready_sms"]
    assert "status reversal" in res.quarantine_df.iloc[0]["reasons"]
    with pytest.raises(GuardViolation):
        actions.approve("Ann", "H1", res.valid_df, cfg)


def test_registry_release_is_owner_audited_and_needs_reason(tmp_db, cfg):
    first = pipeline.run(pd.DataFrame([patient(patient_id="T9", status_flag="transferred_care")]), cfg)
    state.register_exclusions(first.valid_df, "Ann", cfg)
    with pytest.raises(ValueError):
        state.release_exclusion("T9", "Boss", " ", cfg)
    assert state.release_exclusion("T9", "Boss", "Patient returned to our care", cfg) is True
    assert state.exclusion_registry() == {}
    assert "REGISTRY_RELEASE" in set(audit.read()["action"])
    res = pipeline.run(pd.DataFrame([patient(patient_id="T9")]), cfg, state.exclusion_registry())
    assert res.all_df.iloc[0]["status"] == "ready_sms"
