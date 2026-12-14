import streamlit as st

from core import actions, audit, pipeline, state, ui

cfg, user = ui.setup("Worklist", "📋")
ui.flash()

raw = st.session_state.get("raw_df")
if raw is None:
    st.info("No data loaded yet. Go to **Upload & Validate** first.")
    st.stop()
if not cfg["SYSTEM_ENABLED"]:
    st.error("Worklist generation is disabled while the system is paused.")
    st.stop()

if st.button("Generate worklist", type="primary"):
    st.session_state["worklist_ready"] = True
    res = ui.current_result(cfg)
    audit.log(user, "", "WORKLIST_RUN", f"{len(res.all_df)} rows processed",
              f"Source: {st.session_state['source']}", cfg)
if not st.session_state.get("worklist_ready"):
    st.info("Click **Generate worklist** to run the pipeline on the loaded data.")
    st.stop()

res = ui.current_result(cfg)
df = actions.overlay_status(res.all_df)
ps = df["pipeline_status"]
in_scope = ~ps.isin(["quarantine", "excluded", "out_of_scope"])
k = st.columns(7)
k[0].metric("In scope", int(in_scope.sum()), help="Valid, not excluded, CKD 3a-5 (not dialysis)")
k[1].metric("Overdue", int((in_scope & (ps != "not_overdue")).sum()), help="In scope and at least one lab overdue")
k[2].metric("Excluded", int((ps == "excluded").sum()))
k[3].metric("Suppressed (appt)", int((ps == "suppressed_appt").sum()))
k[4].metric("Blocked (frequency)", int((ps == "blocked_frequency").sum()))
k[5].metric("To escalate", int((ps == "escalate").sum()))
k[6].metric("Ready for outreach", int(ps.isin(["ready_sms", "ready_call"]).sum()))
st.caption(f"{len(df)} rows received, {int((ps == 'quarantine').sum())} quarantined. "
           f"Approvals today: {state.approvals_today()} / {cfg['MAX_DAILY_APPROVALS']}.")

default_status = ["ready_sms", "ready_call", "escalate", "sent_simulated", "skipped", "escalated_by_human"]
all_status = list(ui.STATUS_LABEL)
f1, f2, f3 = st.columns([2, 2, 1])
sel_status = f1.multiselect("Status", all_status, default=default_status, format_func=ui.STATUS_LABEL.get,
                            help="The worklist shows patients who can be contacted. Add other statuses to see why "
                                 "someone is not on it.")
coords = sorted(df["coordinator"].dropna().unique())
sel_coord = f2.multiselect("Coordinator", coords, default=coords)
q = f3.text_input("Search patient ID")

view = df[df["status"].isin(sel_status) & df["coordinator"].isin(sel_coord)]
if q.strip():
    view = view[view["patient_id"].str.contains(q.strip(), case=False)]
view = view.sort_values(["rank", "patient_id"], na_position="last")
table = view.assign(
    status=view["status"].map(ui.STATUS_LABEL),
    score=view["score"].round(3),
    clinician_review=view["clinician_flag"].map({True: "Clinician review", False: ""}),
)[["rank", "patient_id", "first_name", "ckd_stage", "overdue_labs", "channel", "score",
   "top_drivers", "coordinator", "status", "clinician_review"]]
st.dataframe(table, hide_index=True, width="stretch",
             column_config={"rank": st.column_config.NumberColumn("Priority rank", format="%d"),
                            "score": st.column_config.NumberColumn("Non-response score")})
st.download_button("Export CSV", table.to_csv(index=False), "caregap_worklist.csv", "text/csv")
st.caption("Open **Patient Review** to see the decision trace and approve, skip or escalate.")
