import streamlit as st

from core import audit, evaluation, schema, state, ui

cfg, user = ui.setup("Settings & Handoff", "⚙️")
ui.flash()
owner = cfg["SETTINGS_OWNER"]
is_owner = user == owner

tab_settings, tab_handoff = st.tabs(["Settings", "Handoff"])

with tab_settings:
    st.markdown(f"Settings can be edited only by the owner: **{owner}**. "
                "(Demo: type that exact name in the sidebar. Real use needs real sign-in.)")
    if not is_owner:
        st.warning(f"Read-only. Your name is '{user or '(empty)'}', not '{owner}'.")

    st.subheader("Kill switch")
    st.write("Status: " + ("**ENABLED**" if cfg["SYSTEM_ENABLED"] else "**PAUSED**"))
    st.caption("Anyone with a name entered may pause the system (pausing is the safe direction). "
               f"Only {owner} can turn it back on.")
    confirm = st.checkbox("I understand: pausing blocks worklist generation and every approval for everyone.")
    if cfg["SYSTEM_ENABLED"]:
        if st.button("Pause system (turn kill switch OFF)", type="primary", disabled=not (confirm and user)):
            state.save_setting("SYSTEM_ENABLED", False, user, "Kill switch pressed")
            st.rerun()
    else:
        if st.button("Resume system", type="primary", disabled=not (confirm and is_owner)):
            state.save_setting("SYSTEM_ENABLED", True, user, "Kill switch released")
            st.rerun()

    st.subheader("Thresholds")
    with st.form("settings"):
        c = st.columns(3)
        new = {
            "MAX_DAILY_APPROVALS": c[0].number_input("Max approvals per day", 1, 10000, cfg["MAX_DAILY_APPROVALS"]),
            "MIN_DAYS_BETWEEN_OUTREACH": c[1].number_input("Min days between outreach", 0, 365, cfg["MIN_DAYS_BETWEEN_OUTREACH"]),
            "MAX_ATTEMPTS_90D": c[2].number_input("Attempts in 90 days that trigger escalation", 1, 50, cfg["MAX_ATTEMPTS_90D"]),
            "APPT_SUPPRESS_DAYS": c[0].number_input("Appointment suppression window (days)", 0, 365, cfg["APPT_SUPPRESS_DAYS"]),
            "UACR_INTERVAL": c[1].number_input("UACR interval (days)", 1, 3650, cfg["UACR_INTERVAL"]),
            "A1C_INTERVAL": c[2].number_input("A1c interval (days, diabetics)", 1, 3650, cfg["A1C_INTERVAL"]),
        }
        st.markdown("**eGFR interval by CKD stage (days)**")
        s = st.columns(4)
        intervals = {k: s[i].number_input(f"Stage {k}", 1, 3650, int(cfg["LAB_INTERVALS"][k]), key=f"int_{k}")
                     for i, k in enumerate(["3a", "3b", "4", "5"])}
        new["LAB_INTERVALS"] = intervals
        new["EVAL_STOP_THRESHOLD"] = st.slider("Evaluation stop threshold", 0.5, 1.0, float(cfg["EVAL_STOP_THRESHOLD"]), 0.01)
        why = st.text_input("Reason for change (goes in the audit log)")
        submitted = st.form_submit_button("Save changes", disabled=not is_owner)
    if submitted:
        changed = []
        try:
            for k, v in new.items():
                if state.save_setting(k, v, user, why or "Changed on Settings page"):
                    changed.append(k)
            ui.queue_flash("success" if changed else "info",
                           f"Saved and audited: {', '.join(changed)}." if changed else "Nothing changed.")
        except ValueError as e:
            ui.queue_flash("error", str(e))
        st.rerun()

    st.subheader("Exclusion registry (sticky exclusions)")
    reg = state.exclusion_registry()
    st.caption(f"{len(reg)} patient(s) were once recorded as deceased/hospice/transplant/transferred. If a later upload "
               "says 'active', the row is quarantined as a status reversal. Only the owner can release a patient.")
    r1, r2 = st.columns(2)
    rel_id = r1.text_input("Patient ID to release")
    rel_why = r2.text_input("Reason (required)")
    if st.button("Release from registry", disabled=not is_owner):
        try:
            ok = state.release_exclusion(rel_id, user, rel_why, cfg)
            ui.queue_flash("success" if ok else "warning",
                           f"{rel_id} released and audited." if ok else f"{rel_id} is not in the registry.")
        except ValueError as e:
            ui.queue_flash("error", str(e))
        st.rerun()

with tab_handoff:
    st.subheader("Handoff: read this if you are taking over on Friday")
    st.markdown(f"""
**What it does.** Each month it takes the patient spreadsheet, throws out rows it cannot trust, finds kidney patients who are
overdue for monitoring labs, removes anyone who must not be contacted, and puts the rest in priority order with a
fixed text message ready to review. A coordinator approves, skips or escalates each one. It never sends anything on its own.

**The setting that matters most.** The kill switch (`SYSTEM_ENABLED`), followed by the lab intervals. Owner: **{owner}**.

**What it cannot do.** It does not read lab values or judge clinical urgency. It does not know about anything that is not in
the spreadsheet (a death the practice has not recorded, a patient who changed their mind by phone). It has not been tested with
real data, real SMS delivery, more than a few hundred rows, two people approving at the same moment, or a different
time zone. The demo sign-in is only a typed name.

**How to turn it off.** Settings tab → Kill switch → tick the box → *Pause system*. Takes effect on the next click anywhere
in the app (seconds). To stop it completely, stop the Streamlit app. Only {owner} can turn it back on.

**Who gets woken up, and for what.**
""")
    ev = evaluation.run_eval(cfg)
    res = ui.current_result(cfg)
    q_share = (len(res.quarantine_df) / max(len(res.all_df), 1)) if res is not None else 0.0
    log = audit.read()
    blocked_excl = int(((log["action"] == "BLOCKED") & log["reason"].str.contains("excluded", case=False)).sum()) if len(log) else 0
    st.table({
        "Condition": ["1. Evaluation falls below the stop threshold", "2. More than 10% of rows are quarantined",
                      "3. Someone tries to approve an excluded patient"],
        "Who is alerted": [owner, f"{owner} (data owner is told to fix the extract)", f"{owner} and the privacy officer"],
        "Right now": [("🛑 TRIGGERED" if ev["stop"] else "✅ ok") + f" (exclusion {ev['exclusion_accuracy']:.0%}, overall {ev['overall_accuracy']:.0%})",
                      ("🛑 TRIGGERED" if q_share > cfg["QUARANTINE_ALERT_SHARE"] else "✅ ok") + f" ({q_share:.0%} of loaded rows)",
                      ("🛑 TRIGGERED" if blocked_excl else "✅ ok") + f" ({blocked_excl} blocked attempt(s) in the audit log)"],
    })
    st.caption("This demo shows the alert status on this page. A real deployment would send these to a pager or email.")
