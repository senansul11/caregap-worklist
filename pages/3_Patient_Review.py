import pandas as pd
import streamlit as st

from core import actions, guards, pipeline, state, ui
from core.guards import GuardViolation

cfg, user = ui.setup("Patient Review", "🔎")
ui.flash()

raw = st.session_state.get("raw_df")
if raw is None or not st.session_state.get("worklist_ready"):
    st.info("Generate the worklist first (Upload & Validate, then Worklist).")
    st.stop()

res = ui.current_result(cfg)
df = actions.overlay_status(res.all_df)
ordered = df.sort_values(["rank", "patient_id"], na_position="last")
ids = list(ordered["patient_id"].drop_duplicates())
labels = {r.patient_id: f"{r.patient_id} · {r.first_name} · "
          f"{'rank ' + str(int(r['rank'])) if pd.notna(r['rank']) else 'not ranked'} · {ui.STATUS_LABEL[r.status]}"
          for _, r in ordered.drop_duplicates("patient_id").iterrows()}
pid = st.selectbox("Patient (type to search)", ids, format_func=labels.get)
row = df[df["patient_id"] == pid].iloc[0]

st.markdown(f"### {row['first_name']} ({pid}), stage {row['ckd_stage']}")
status_msg = f"**Status: {ui.STATUS_LABEL[row['status']]}.** {row['reason']}"
(st.success if row["pipeline_status"] in ("ready_sms", "ready_call") and row["status"] == row["pipeline_status"]
 else st.error if row["pipeline_status"] in ("excluded", "quarantine") else st.warning)(status_msg)
if row["clinician_flag"]:
    st.info("**Clinician review.** The data carries a clinician-review flag. The app shows it and does nothing more.")

st.subheader("Decision trace (D1-D11)")
trace = pd.DataFrame(row["trace"])
trace["Outcome"] = trace["passed"].map({True: "✅ pass", False: "⛔ stop"})
trace["Type"] = trace["id"].map(ui.DECISION_TYPE)
st.dataframe(trace[["id", "name", "Type", "Outcome", "result", "reason"]].rename(
    columns={"id": "#", "name": "Decision", "result": "Result", "reason": "Reason"}),
    hide_index=True, width="stretch")

st.subheader("Message preview")
if isinstance(row["message"], str) and row["message"]:
    st.code(row["message"], language=None)
    st.caption("Fixed template. Only first name, lab names and the clinic phone are filled in. No lab values, no clinical advice.")
elif row["pipeline_status"] in ("ready_call", "escalate"):
    st.info("No SMS draft. A coordinator will call this patient (no consent or no template for the language).")
else:
    st.info("No message: this patient is not ready for outreach.")

st.subheader("Guard checks (re-run on every click)")
valid_row = None
m = res.valid_df[res.valid_df["patient_id"] == pid]
if len(m):
    valid_row = m.iloc[0]
already = state.last_actions().get(pid)
checks = actions.approval_checks(user, valid_row, cfg, state.approvals_today(), already)
st.dataframe(pd.DataFrame({"Guard": [c[0] for c in checks],
                           "Result": ["✅ allowed" if c[1] else "⛔ blocked" for c in checks],
                           "Reason": [c[2] for c in checks]}), hide_index=True, width="stretch")
can_approve = all(c[1] for c in checks)
actionable = row["pipeline_status"] in pipeline.ACTIONABLE
base_ok = cfg["SYSTEM_ENABLED"] and bool(user) and actionable and already is None

st.subheader("Your decision (D10, human)")
if not user:
    st.warning("Enter your name in the sidebar to act.")
if already:
    st.info(f"Already actioned: {ui.STATUS_LABEL[actions.ACTION_STATUS[already]]}.")
if not can_approve:
    failing = [f"{c[0]}: {c[2]}" for c in checks if not c[1]]
    st.caption("Approve is disabled. " + " | ".join(failing))


def run(fn, *a):
    try:
        ui.queue_flash("success", fn(*a))
    except GuardViolation as e:
        ui.queue_flash("error", f"Refused: {e}")
    st.rerun()


b1, b2, b3 = st.columns(3)
if b1.button("Approve (simulate send)", type="primary", disabled=not can_approve, width="stretch"):
    run(actions.approve, user, pid, res.valid_df, cfg)
with b2:
    reason = st.text_input("Reason for skipping (required)", key=f"skip_{pid}")
    if st.button("Skip", disabled=not base_ok, width="stretch"):
        run(actions.skip, user, pid, res.valid_df, cfg, reason)
if b3.button("Escalate", disabled=not base_ok, width="stretch"):
    run(actions.escalate, user, pid, res.valid_df, cfg, "")

with st.expander("Guard test: force an approval even though the button is disabled"):
    st.write("This calls the same approve function with the UI check bypassed. A guard must refuse it and write a "
             "`BLOCKED` row to the audit log.")
    if st.button("Force approve (should be BLOCKED if not allowed)", key=f"force_{pid}"):
        run(actions.approve, user, pid, res.valid_df, cfg)
