"""Shared Streamlit helpers: page setup, header, banner, status pill, data access."""
from __future__ import annotations

import streamlit as st

from core import audit, pipeline, state

STATUS_LABEL = {
    "quarantine": "Quarantined", "excluded": "Excluded", "out_of_scope": "Out of scope (dialysis)",
    "not_overdue": "Not overdue", "suppressed_appt": "Suppressed (appointment)",
    "blocked_frequency": "Blocked (contacted recently)", "escalate": "Escalate to human",
    "ready_sms": "Ready: SMS", "ready_call": "Ready: call", "sent_simulated": "Sent (simulated)",
    "skipped": "Skipped", "escalated_by_human": "Escalated (by coordinator)",
}
DECISION_TYPE = {"D1": "Rule", "D2": "Rule", "D3": "Rule + guard", "D4": "Rule", "D5": "Rule",
                 "D6": "Rule + guard", "D7": "Rule + guard", "D8": "Rule", "D9": "Model + rule",
                 "D10": "Human", "D11": "Human"}


def setup(title: str, icon: str = "🩺"):
    """First call on every page. Returns (cfg, user)."""
    st.set_page_config(page_title=f"CareGap - {title}", page_icon=icon, layout="wide")
    cfg = state.load_config()
    st.session_state.setdefault("_user", "")
    key = f"name_input_{title}"   # per-page widget key; the value itself lives in session_state['_user']
    with st.sidebar:
        st.markdown("### CareGap Worklist")
        st.text_input("Your name", value=st.session_state["_user"], key=key, placeholder="Required before any action",
                      help="Demo 'login': this name is written to the audit log.",
                      on_change=lambda: st.session_state.update(_user=st.session_state[key].strip()))
        if cfg["SYSTEM_ENABLED"]:
            st.markdown("<span style='background:#2e7d32;color:#fff;padding:3px 12px;border-radius:12px;"
                        "font-weight:600'>● System enabled</span>", unsafe_allow_html=True)
        else:
            st.markdown("<span style='background:#c62828;color:#fff;padding:3px 12px;border-radius:12px;"
                        "font-weight:600'>● System paused</span>", unsafe_allow_html=True)
        st.caption(f"Approvals today: {state.approvals_today()} / {cfg['MAX_DAILY_APPROVALS']}")
        st.caption(f"Demo date (as-of): {cfg['AS_OF_DATE']}")
    render_header(title, cfg)
    return cfg, st.session_state["_user"].strip()


def render_header(title: str, cfg: dict) -> None:
    st.markdown("<div style='background:#fff3cd;color:#664d03;padding:6px 14px;border-radius:6px;"
                "border:1px solid #ffe69c;font-weight:600;margin-bottom:8px'>"
                "Demo — synthetic data only. Nothing is ever actually sent.</div>", unsafe_allow_html=True)
    if not cfg["SYSTEM_ENABLED"]:
        st.markdown("<div style='background:#c62828;color:#fff;padding:12px 16px;border-radius:6px;"
                    "font-weight:700;font-size:1.05rem;margin-bottom:8px'>⛔ System paused (kill switch is OFF). "
                    "The worklist cannot be generated and approvals are disabled. "
                    "The audit log is still viewable.</div>", unsafe_allow_html=True)
    st.title(title)


def flash() -> None:
    """Show a one-time message queued before a rerun."""
    msg = st.session_state.pop("_flash", None)
    if msg:
        kind, text = msg
        getattr(st, kind)(text)


def queue_flash(kind: str, text: str) -> None:
    st.session_state["_flash"] = (kind, text)


def current_result(cfg: dict):
    """Pipeline result for the loaded data under the CURRENT config (recomputed when either changes)."""
    raw = st.session_state.get("raw_df")
    if raw is None:
        return None
    registry = state.exclusion_registry()
    key = (st.session_state.get("raw_version"), audit.config_hash(cfg), tuple(sorted(registry.items())))
    if st.session_state.get("_res_key") != key:
        st.session_state["_res"] = pipeline.run(raw, cfg, registry)
        st.session_state["_res_key"] = key
    return st.session_state["_res"]
