import streamlit as st

from core import ui

cfg, user = ui.setup("Cost Calculator", "💲")
st.latex(r"\text{cost per decision} = \text{calls per decision} \times \text{price per call} "
         r"+ \frac{\text{hosting}}{\text{volume}} + \text{review minutes} \times \text{approval share} \times \frac{\text{wage}}{60}")
st.caption("Monthly cost = volume × cost per decision. A 'decision' is one patient processed in the monthly run.")

c1, c2 = st.columns(2)
with c1:
    st.subheader("Automated system")
    volume = st.number_input("Patients processed per month", 1, 1_000_000, 300, 10)
    llm_calls = st.number_input("LLM calls per decision", 0.0, 50.0, 0.0, 0.5,
                                help="This app makes no LLM calls: messages are fixed templates.")
    price = st.number_input("Price per LLM call ($)", 0.0, 10.0, 0.01, 0.005, format="%.4f",
                            help="Only matters if calls per decision > 0.")
    inf_calls = st.number_input("Local model inferences per decision", 0, 10, 1,
                                help="One logistic-regression score per patient; runs on the server CPU.")
    inf_price = st.number_input("Cost per local inference ($)", 0.0, 1.0, 0.0, 0.000001, format="%.6f",
                                help="Effectively zero: microseconds of CPU.")
    hosting = st.number_input("Hosting cost per month ($)", 0.0, 10_000.0, 0.0, 5.0,
                              help="Streamlit Community Cloud is free.")
    share = st.slider("Share of patients that need a coordinator review (ready + escalate)", 0.0, 1.0, 0.65, 0.05)
    minutes = st.number_input("Coordinator minutes per approved item", 0.0, 120.0, 2.0, 0.5)
with c2:
    st.subheader("Manual baseline (today)")
    manual_min = st.number_input("Minutes per patient to filter, check and decide by hand", 0.0, 120.0, 5.0, 0.5)
    wage = st.number_input("Coordinator hourly wage, loaded ($)", 0.0, 500.0, 30.0, 1.0)

llm_cost = llm_calls * price
local_cost = inf_calls * inf_price
human_cost = minutes * share * wage / 60
per_decision = llm_cost + local_cost + hosting / volume + human_cost
manual_per = manual_min * wage / 60
monthly, manual_monthly = per_decision * volume, manual_per * volume

st.subheader("Result")
m = st.columns(4)
m[0].metric("Cost per decision (automated)", f"${per_decision:.3f}")
m[1].metric("Cost per month (automated)", f"${monthly:,.2f}")
m[2].metric("Cost per decision (manual)", f"${manual_per:.3f}")
m[3].metric("Cost per month (manual)", f"${manual_monthly:,.2f}", delta=f"${monthly - manual_monthly:,.2f} vs manual",
            delta_color="inverse")
st.table({
    "Component": ["LLM calls", "Local model inference", "Hosting (per decision)", "Human review (per decision)", "Total"],
    "Formula": [f"{llm_calls} × ${price:.4f}", f"{inf_calls} × ${inf_price:.6f}", f"${hosting:,.2f} ÷ {volume}",
                f"{minutes} min × {share:.0%} × ${wage:.0f}/60", ""],
    "$ per decision": [f"{llm_cost:.4f}", f"{local_cost:.6f}", f"{hosting / volume:.4f}", f"{human_cost:.4f}",
                       f"{per_decision:.4f}"],
})
st.caption("The model call is not the cost driver: human review time is. Raising LLM calls per decision to 1 at $0.01 "
           f"would add ${0.01 * volume:,.2f} per month at this volume.")
