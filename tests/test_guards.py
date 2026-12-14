import pytest

from core import guards, messages, pipeline
from tests.test_rules import valid_row
from tests.helpers import iso


def test_excluded_guard(cfg):
    ok, why = guards.excluded_guard(valid_row(cfg, status_flag="deceased"))
    assert ok is False and "excluded" in why.lower()
    assert guards.excluded_guard(valid_row(cfg))[0] is True


@pytest.mark.parametrize("days,allowed", [(0, False), (13, False), (14, True), (15, True)])
def test_frequency_guard_boundary(cfg, days, allowed):
    row = valid_row(cfg, last_outreach_date=iso(days))
    assert guards.frequency_guard(row, cfg, pipeline.as_of_date(cfg))[0] is allowed


def test_frequency_guard_no_previous_outreach(cfg):
    assert guards.frequency_guard(valid_row(cfg), cfg, pipeline.as_of_date(cfg))[0] is True


@pytest.mark.parametrize("n,allowed", [(0, True), (2, True), (3, False), (5, False)])
def test_attempts_guard(cfg, n, allowed):
    assert guards.attempts_guard(valid_row(cfg, outreach_attempts_90d=n), cfg)[0] is allowed


def test_consent_guard(cfg):
    row = valid_row(cfg, consent_sms="false")
    assert guards.consent_guard(row, "sms")[0] is False
    assert guards.consent_guard(row, "call")[0] is True


@pytest.mark.parametrize("n,allowed", [(0, True), (1, True), (2, False), (3, False)])
def test_batch_cap_guard(cfg, n, allowed):
    cfg["MAX_DAILY_APPROVALS"] = 2
    ok, why = guards.batch_cap_guard(n, cfg)
    assert ok is allowed
    if not allowed:
        assert "cap" in why.lower()


def test_kill_switch_guard(cfg):
    assert guards.kill_switch_guard(cfg)[0] is True
    cfg["SYSTEM_ENABLED"] = False
    ok, why = guards.kill_switch_guard(cfg)
    assert ok is False and "paused" in why.lower()


def test_eligibility_guard():
    assert guards.eligibility_guard("ready_sms")[0] and guards.eligibility_guard("ready_call")[0]
    for s in ("excluded", "escalate", "quarantine", "blocked_frequency"):
        assert guards.eligibility_guard(s)[0] is False


def test_message_templates_only_allowed_placeholders():
    for t in messages.TEMPLATES.values():
        assert messages.placeholders(t) <= messages.ALLOWED_PLACEHOLDERS


def test_message_render_refuses_extra_placeholder(monkeypatch):
    monkeypatch.setitem(messages.TEMPLATES, "English", "Hi {first_name}, your eGFR is {egfr_value}")
    with pytest.raises(ValueError):
        messages.render("English", "Pat", ["egfr"], "555-0100")


def test_message_has_no_lab_values_or_digits_except_phone():
    import re
    for lang in ("English", "Spanish"):
        msg = messages.render(lang, "Pat", ["egfr", "uacr", "a1c"], "555-0100")
        assert re.findall(r"\d+", msg.replace("555-0100", "").replace("A1c", "")) == []
        assert "Pat" in msg and "555-0100" in msg


def test_message_no_template_for_other_language():
    with pytest.raises(ValueError):
        messages.render("Other", "Pat", ["egfr"], "555-0100")
