import pytest

from tests.helpers import ahead, iso, patient, run_rows, status_of
from core import rules


def valid_row(cfg, **kw):
    from core import pipeline, schema
    import pandas as pd
    v, q = schema.validate_rows(pd.DataFrame([patient(**kw)]), pipeline.as_of_date(cfg))
    assert len(q) == 0, q
    return v.iloc[0]


def test_d2_dialysis_out_of_scope(cfg):
    assert rules.d2_in_scope(valid_row(cfg, ckd_stage="5D")).passed is False
    for s in ("3a", "3b", "4", "5"):
        assert rules.d2_in_scope(valid_row(cfg, ckd_stage=s)).passed is True


@pytest.mark.parametrize("flag", ["deceased", "hospice", "transplant", "transferred_care"])
def test_d3_excluded(cfg, flag):
    d = rules.d3_excluded(valid_row(cfg, status_flag=flag))
    assert d.passed is False and flag in d.reason


@pytest.mark.parametrize("stage,days,overdue", [
    ("3a", 365, False), ("3a", 366, True), ("3b", 180, False), ("3b", 181, True),
    ("4", 90, False), ("4", 91, True), ("5", 90, False), ("5", 91, True)])
def test_d4_stage_intervals_boundary(cfg, stage, days, overdue):
    row = valid_row(cfg, ckd_stage=stage, last_egfr_date=iso(days), last_uacr_date=iso(1))
    assert ("egfr" in [k for k, _ in rules.overdue_labs(row, cfg)]) is overdue


def test_d4_uacr_and_a1c_boundaries(cfg):
    row = valid_row(cfg, last_egfr_date=iso(1), last_uacr_date=iso(366))
    assert [k for k, _ in rules.overdue_labs(row, cfg)] == ["uacr"]
    row = valid_row(cfg, has_diabetes="true", last_egfr_date=iso(1), last_uacr_date=iso(1), last_a1c_date=iso(181))
    assert [k for k, _ in rules.overdue_labs(row, cfg)] == ["a1c"]
    row = valid_row(cfg, has_diabetes="true", last_egfr_date=iso(1), last_uacr_date=iso(1), last_a1c_date=iso(180))
    assert rules.overdue_labs(row, cfg) == []


def test_d4_a1c_ignored_when_not_diabetic_and_blank_is_overdue(cfg):
    row = valid_row(cfg, has_diabetes="false", last_egfr_date=iso(1), last_uacr_date=iso(1), last_a1c_date=iso(900))
    assert rules.overdue_labs(row, cfg) == []
    row = valid_row(cfg, last_egfr_date="", last_uacr_date="")
    assert [k for k, _ in rules.overdue_labs(row, cfg)] == ["egfr", "uacr"]


@pytest.mark.parametrize("days,suppressed", [(0, True), (5, True), (30, True), (31, False)])
def test_d5_boundary(cfg, days, suppressed):
    from core import pipeline
    row = valid_row(cfg, upcoming_appt_date=ahead(days))
    assert (not rules.d5_appt_suppresses(row, cfg, pipeline.as_of_date(cfg)).passed) is suppressed


def test_d5_past_or_blank_appt_does_not_suppress(cfg):
    from core import pipeline
    for v in ("", iso(10)):
        row = valid_row(cfg, upcoming_appt_date=v)
        assert rules.d5_appt_suppresses(row, cfg, pipeline.as_of_date(cfg)).passed


def test_d8_channel(cfg):
    assert rules.d8_channel(valid_row(cfg)).result == "sms"
    assert rules.d8_channel(valid_row(cfg, preferred_language="Spanish")).result == "sms"
    assert rules.d8_channel(valid_row(cfg, consent_sms="false")).result == "call"
    other = rules.d8_channel(valid_row(cfg, preferred_language="Other"))
    assert other.result == "call" and "no SMS draft" in other.reason


def test_d11_only_shows_flag(cfg):
    from core import pipeline
    import pandas as pd
    from core import schema
    rows = patient(); rows["clinician_flag"] = "true"
    v, _ = schema.validate_rows(pd.DataFrame([rows]), pipeline.as_of_date(cfg))
    d = rules.d11_clinician_review(v.iloc[0])
    assert d.result == "Clinician review" and "never interprets" not in d.reason
