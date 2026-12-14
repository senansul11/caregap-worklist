"""CareGap Worklist - entry point. Run with:  streamlit run app.py

Defines the sidebar navigation. Every page calls core.ui.setup(), which draws the
sidebar name box, the status pill, the 'synthetic data only' banner and (when the
kill switch is off) the red 'System paused' banner.
"""
import streamlit as st

pages = [
    st.Page("home.py", title="Home", icon="🏠", default=True),
    st.Page("pages/1_Upload_and_Validate.py", title="Upload & Validate", icon="📥"),
    st.Page("pages/2_Worklist.py", title="Worklist", icon="📋"),
    st.Page("pages/3_Patient_Review.py", title="Patient Review", icon="🔎"),
    st.Page("pages/4_Audit_Log.py", title="Audit Log", icon="📜"),
    st.Page("pages/5_Evaluation.py", title="Evaluation", icon="✅"),
    st.Page("pages/6_Cost_Calculator.py", title="Cost Calculator", icon="💲"),
    st.Page("pages/7_Settings_and_Handoff.py", title="Settings & Handoff", icon="⚙️"),
]
st.navigation(pages).run()
