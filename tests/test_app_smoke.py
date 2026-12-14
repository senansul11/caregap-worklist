"""UI smoke tests using Streamlit's AppTest (no browser needed)."""
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["home.py"] + [f"pages/{p.name}" for p in sorted((ROOT / "pages").glob("*.py"))]


def app(path, tmp_db):
    at = AppTest.from_file(str(ROOT / path), default_timeout=60)
    at.session_state["_user"] = "Ann"
    return at


@pytest.mark.parametrize("path", PAGES)
def test_every_page_renders_without_exception(path, tmp_db):
    at = app(path, tmp_db).run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("synthetic data only" in m.value for m in at.markdown)


def load_sample(at):
    at.session_state["raw_df"] = pd.read_csv(ROOT / "data" / "sample_patients.csv", dtype=str, keep_default_na=False)
    at.session_state["source"] = "sample_patients.csv"
    at.session_state["raw_version"] = 1
    at.session_state["worklist_ready"] = True


def test_upload_page_load_sample_button(tmp_db):
    at = app("pages/1_Upload_and_Validate.py", tmp_db).run()
    next(b for b in at.button if b.label == "Load sample data").click().run()
    assert not at.exception
    vals = {m.label: m.value for m in at.metric}
    assert vals["Rows received"] == "299" and vals["Quarantined"] == "3"


def test_worklist_and_review_flow_tc1(tmp_db):
    at = app("pages/2_Worklist.py", tmp_db)
    load_sample(at)
    at.run()
    assert not at.exception
    assert len(at.metric) == 7
    rv = app("pages/3_Patient_Review.py", tmp_db)
    load_sample(rv)
    rv.run()
    assert not rv.exception
    approve = next(b for b in rv.button if b.label.startswith("Approve"))
    assert not approve.disabled
    approve.click().run()
    assert not rv.exception
    from core import audit
    assert list(audit.read()["action"]) == ["APPROVE"]


def test_review_excluded_patient_disabled_and_forced_blocked_tc2(tmp_db):
    rv = app("pages/3_Patient_Review.py", tmp_db)
    load_sample(rv)
    rv.run()
    rv.selectbox[0].select("P00288").run()      # deceased edge case
    assert not rv.exception
    approve = next(b for b in rv.button if b.label.startswith("Approve"))
    assert approve.disabled
    next(b for b in rv.button if b.label.startswith("Force approve")).click().run()
    from core import audit
    log = audit.read()
    assert list(log["action"]) == ["BLOCKED"] and "excluded" in log.iloc[0]["reason"].lower()


def test_paused_system_blocks_worklist_and_shows_banner_tc5(tmp_db):
    from core import state
    state.save_setting("SYSTEM_ENABLED", False, "Ann", "test")
    at = app("pages/2_Worklist.py", tmp_db)
    load_sample(at)
    at.run()
    assert any("System paused" in m.value for m in at.markdown)
    assert len(at.metric) == 0 and any("disabled" in e.value for e in at.error)
    rv = app("pages/3_Patient_Review.py", tmp_db)
    load_sample(rv)
    rv.run()
    assert next(b for b in rv.button if b.label.startswith("Approve")).disabled
    audit_page = app("pages/4_Audit_Log.py", tmp_db).run()
    assert not audit_page.exception


def test_evaluation_page_passes_by_default_then_stops_with_bad_interval_tc5(tmp_db):
    from core import state
    at = app("pages/5_Evaluation.py", tmp_db).run()
    assert not at.exception and any("PASS" in s.value for s in at.success)
    state.save_setting("LAB_INTERVALS", {"3a": 5000, "3b": 5000, "4": 5000, "5": 5000}, "Boss")
    state.save_setting("UACR_INTERVAL", 5000, "Boss")
    at = app("pages/5_Evaluation.py", tmp_db).run()
    assert any("STOP" in m.value for m in at.markdown)
    next(b for b in at.button if b.label.startswith("Re-run")).click().run()
    from core import audit
    assert "EVAL_RUN" in set(audit.read()["action"])


def test_settings_page_owner_only(tmp_db):
    at = app("pages/7_Settings_and_Handoff.py", tmp_db).run()
    assert not at.exception
    assert any("Read-only" in w.value for w in at.warning)
