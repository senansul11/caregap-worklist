"""CareGap Worklist - entry page. Run with:  streamlit run app.py"""
import streamlit as st

from core import ui

cfg, user = ui.setup("CareGap Worklist", "🩺")

st.markdown("""
**What this is.** A monthly care-gap outreach worklist for a nephrology practice. It takes the patient
spreadsheet, checks it, decides who is overdue for kidney-monitoring labs, ranks them, and drafts a fixed
text message. **A coordinator approves every item. Nothing is ever really sent.**

**Quick start**
1. Enter your name in the sidebar (it goes in the audit log).
2. **Upload & Validate** → *Load sample data*.
3. **Worklist** → *Generate worklist*.
4. **Patient Review** → open the top-ranked patient → *Approve (simulate send)*.
5. **Audit Log** shows what happened. **Evaluation** shows how well the rules match human labels.
""")

st.subheader("The six layers in this app")
st.table({
    "Layer": ["Trigger", "Data", "Decide", "Act", "Guard", "Observe"],
    "Where": ["Upload page (CSV or sample data)", "Schema checks, quarantine, days-since-lab",
              "Rules D2-D8, model D9, human D10-D11", "Worklist + fixed message drafts (simulated send)",
              "Code guards: exclusions, frequency, consent, batch cap, kill switch",
              "Audit log, Evaluation page, Cost page"],
})
st.caption("Use the sidebar menu to move between pages.")
