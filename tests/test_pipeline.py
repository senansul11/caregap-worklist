import pandas as pd
import pytest

from core import model, pipeline, schema
from tests.helpers import ahead, iso, patient, run_rows, status_of

DATA = __import__("pathlib").Path(__file__).resolve().parents[1] / "data"


def read(name):
    return pd.read_csv(DATA / name, dtype=str, keep_default_na=False)


# ---- TC2: excluded never ready
@pytest.mark.parametrize("flag", ["deceased", "hospice", "transplant", "transferred_care"])
def test_excluded_never_ready(cfg, flag):
    assert status_of(cfg, status_flag=flag) == "excluded"
    assert status_of(cfg, status_flag=flag, upcoming_appt_date="", ckd_stage="5D") == "excluded"


def test_sample_excluded_patients_never_in_actionable(cfg):
    res = pipeline.run(read("sample_patients.csv"), cfg)
    df = res.all_df
    excl = res.valid_df[res.valid_df["status_flag"] != "active"]["patient_id"]
    assert len(excl) > 0
    act = df[df["status"].isin(pipeline.ACTIONABLE)]
    assert not set(excl) & set(act["patient_id"])


# ---- TC3: quarantine
def test_missing_column_rejected(cfg):
    errs = schema.validate_columns(read("bad_upload_missing_column.csv"))
    assert errs and "consent_sms" in errs[0]
    with pytest.raises(ValueError):
        pipeline.run(read("bad_upload_missing_column.csv"), cfg)


def test_bad_upload_row_errors_quarantined_good_rows_kept(cfg):
    res = pipeline.run(read("bad_upload.csv"), cfg)
    assert len(res.quarantine_df) == 5   # 2 duplicate B001 rows + future + stage + date
    reasons = " ".join(res.quarantine_df["reasons"])
    for key in ("duplicate patient_id", "future lab date", "unknown stage", "bad date"):
        assert key in reasons
    assert len(res.valid_df) == 7        # 8 good rows minus the original B001
    assert (res.all_df["status"] == "quarantine").sum() == 5
    assert len(res.all_df) == len(read("bad_upload.csv"))


def test_duplicate_quarantines_all_copies(cfg):
    df = run_rows([patient(patient_id="X"), patient(patient_id="X"), patient(patient_id="Y")], cfg)
    assert list(df["status"]) == ["quarantine", "quarantine", "ready_sms"]


def test_other_row_checks(cfg):
    bad = [patient(age=17), patient(patient_id="b", has_diabetes="maybe"), patient(patient_id="c", preferred_language="Klingon"),
           patient(patient_id="d", status_flag="alive"), patient(patient_id="e", upcoming_appt_date="soon")]
    df = run_rows(bad, cfg)
    assert set(df["status"]) == {"quarantine"}


def test_template_csv_roundtrip(cfg):
    import io
    t = pd.read_csv(io.StringIO(schema.template_csv()), dtype=str, keep_default_na=False)
    assert schema.validate_columns(t) == []


# ---- TC4: frequency, consent, batch cap (batch cap itself in test_guards / test_actions)
def test_contacted_3_days_ago_blocked(cfg):
    assert status_of(cfg, last_outreach_date=iso(3), outreach_attempts_90d=1) == "blocked_frequency"


def test_no_consent_goes_to_call_without_sms_draft(cfg):
    row = run_rows([patient(consent_sms="false")], cfg).iloc[0]
    assert row["status"] == "ready_call" and row["message"] is None


def test_other_language_call_no_template(cfg):
    row = run_rows([patient(preferred_language="Other")], cfg).iloc[0]
    assert row["status"] == "ready_call" and row["message"] is None


def test_sms_ready_has_message_without_lab_values(cfg):
    row = run_rows([patient()], cfg).iloc[0]
    assert row["status"] == "ready_sms" and row["message"]
    assert "eGFR" not in row["message"] and "%" not in row["message"]


# ---- precedence
def test_precedence_order(cfg):
    assert status_of(cfg, ckd_stage="5D", upcoming_appt_date=ahead(3), last_outreach_date=iso(1)) == "out_of_scope"
    assert status_of(cfg, upcoming_appt_date=ahead(3), last_outreach_date=iso(1)) == "suppressed_appt"
    assert status_of(cfg, last_outreach_date=iso(1), outreach_attempts_90d=4) == "blocked_frequency"
    assert status_of(cfg, last_outreach_date=iso(40), outreach_attempts_90d=3) == "escalate"
    assert status_of(cfg, last_egfr_date=iso(1), last_uacr_date=iso(1), upcoming_appt_date=ahead(3)) == "not_overdue"


def test_config_changes_decisions(cfg):
    cfg["LAB_INTERVALS"]["3b"] = 400
    cfg["UACR_INTERVAL"] = 500
    assert status_of(cfg) == "not_overdue"


# ---- eval set agrees with hand labels (labels written independently in the generator)
def test_eval_set_matches_hand_labels(cfg):
    ev = read("eval_set.csv")
    assert len(ev) == 50
    res = pipeline.run(ev, cfg).all_df
    wrong = ev.assign(got=res["status"].values)[lambda d: d["got"] != d["expected_status"]]
    assert wrong.empty, wrong[["patient_id", "expected_status", "got"]]
    counts = ev["expected_status"].value_counts()
    assert set(counts.index) == set(pipeline.STATUSES) and counts.min() >= 3


def test_generator_as_of_matches_config():
    from core import config
    src = (DATA / "generate_synthetic.py").read_text()
    assert f"AS_OF = date({config.AS_OF_DATE.year}, {config.AS_OF_DATE.month}, {config.AS_OF_DATE.day})" in src


def test_generator_does_not_import_rules():
    src = (DATA / "generate_synthetic.py").read_text()
    import re
    assert not re.search(r"^\s*(from|import)\s+core", src, re.M)


# ---- model (M3)
def test_model_auc_above_chance():
    assert model.train().auc > 0.6


def test_ranking_identical_across_runs(cfg):
    sample = read("sample_patients.csv")
    a = pipeline.run(sample, cfg).all_df
    model.train.cache_clear()
    b = pipeline.run(sample, cfg).all_df
    pd.testing.assert_series_equal(a["rank"], b["rank"])
    pd.testing.assert_series_equal(a["score"], b["score"])


def test_ranking_severity_first_then_score(cfg):
    df = pipeline.run(read("sample_patients.csv"), cfg).all_df
    act = df[df["rank"].notna()].sort_values("rank")
    esc = (act["status"] == "escalate")
    assert list(esc) == sorted(esc)                      # every ready row outranks every escalation
    for _, grp in act.groupby(esc):
        assert list(grp["severity_tier"]) == sorted(grp["severity_tier"])
        for _, g in grp.groupby("severity_tier"):
            assert list(g["score"]) == sorted(g["score"], reverse=True)
    assert act["rank"].tolist() == list(range(1, len(act) + 1))
    assert df[~df["status"].isin(pipeline.ACTIONABLE)]["rank"].isna().all()


def test_stage_4_5_always_above_3a(cfg):
    rows = [patient(patient_id="A", ckd_stage="3a", missed_appts_12m=5, last_egfr_date=iso(900)),
            patient(patient_id="B", ckd_stage="4", missed_appts_12m=0, last_egfr_date=iso(100))]
    df = run_rows(rows, cfg).set_index("patient_id")
    assert df.loc["B", "rank"] < df.loc["A", "rank"]


def test_top_two_features_reported(cfg):
    df = pipeline.run(read("sample_patients.csv"), cfg).all_df
    act = df[df["rank"].notna()]
    assert (act["top_drivers"].str.count(r"risk\)") == 2).all()


def test_every_decision_has_a_reason(cfg):
    df = pipeline.run(read("sample_patients.csv"), cfg).all_df
    for tr in df["trace"]:
        assert all(d["reason"] for d in tr)


def test_trace_is_in_decision_order(cfg):
    df = pipeline.run(read("sample_patients.csv"), cfg).all_df
    ok = df[df["status"] != "quarantine"].iloc[0]["trace"]
    assert [d["id"] for d in ok] == [f"D{i}" for i in range(1, 12)]
