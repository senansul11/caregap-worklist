import streamlit as st

from core import audit, ui

cfg, user = ui.setup("Audit Log", "📜")
st.caption("Append-only. Rows can be added but never edited or deleted (the database refuses it). "
           "Still viewable when the system is paused.")
log = audit.read()
if log.empty:
    st.info("No entries yet.")
    st.stop()
c1, c2, c3 = st.columns(3)
actions_sel = c1.multiselect("Action", sorted(log["action"].unique()))
users_sel = c2.multiselect("User", sorted(log["user"].unique()))
pid = c3.text_input("Patient ID contains")
view = log
if actions_sel:
    view = view[view["action"].isin(actions_sel)]
if users_sel:
    view = view[view["user"].isin(users_sel)]
if pid.strip():
    view = view[view["patient_id"].str.contains(pid.strip(), case=False)]
st.metric("Entries shown", len(view), delta=None)
st.dataframe(view.rename(columns={"config_hash": "config snapshot hash"}), hide_index=True, width="stretch")
st.download_button("Export CSV", view.to_csv(index=False), "caregap_audit_log.csv", "text/csv")
