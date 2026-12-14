import plotly.graph_objects as go
import streamlit as st

from core import audit, evaluation, ui

cfg, user = ui.setup("Evaluation", "✅")
st.write("Runs the 50 hand-labelled cases in `data/eval_set.csv` through the pipeline **with the current settings** "
         "and compares each result with the human label. Labels were written independently of the rules code.")

ev = evaluation.run_eval(cfg)
thr = ev["threshold"]
if ev["stop"]:
    st.markdown(f"<div style='background:#c62828;color:#fff;padding:12px 16px;border-radius:6px;font-weight:700'>"
                f"🛑 STOP: accuracy is below the stop threshold ({thr:.0%}). Pause the system and call the "
                f"Population Health Manager. Exclusion accuracy {ev['exclusion_accuracy']:.1%}, overall "
                f"{ev['overall_accuracy']:.1%}.</div>", unsafe_allow_html=True)
else:
    st.success(f"PASS: exclusion accuracy and overall accuracy are both at or above {thr:.0%}.")

c = st.columns(5)
c[0].metric("Cases", ev["n"])
c[1].metric("Overall accuracy", f"{ev['overall_accuracy']:.1%}")
c[2].metric("Exclusion accuracy (stop metric)", f"{ev['exclusion_accuracy']:.1%}",
            help="Of cases whose human label is 'excluded', the share the system also excluded.")
c[3].metric("Wrongful outreach cases", ev["wrongful_outreach"],
            help="System says ready to contact, human label says do not contact.")
c[4].metric("Model AUC (holdout)", f"{ev['auc']:.3f}")
if ev["excluded_contacted"]:
    st.error(f"{ev['excluded_contacted']} excluded patient(s) would have been contacted. This is the worst error.")

cm = ev["confusion"]
fig = go.Figure(go.Heatmap(z=cm.values, x=list(cm.columns), y=list(cm.index), text=cm.values,
                           texttemplate="%{text}", colorscale="Greens", showscale=False))
fig.update_layout(title="Confusion matrix of worklist status", xaxis_title="System result",
                  yaxis_title="Human label", yaxis_autorange="reversed", height=520, margin=dict(l=10, r=10, t=50, b=10))
st.plotly_chart(fig, width="stretch")
if len(ev["mismatches"]):
    st.subheader("Cases the system got wrong")
    st.dataframe(ev["mismatches"], hide_index=True, width="stretch")

st.caption("Stop rule: exclusion accuracy below, or overall accuracy below, the threshold on the Settings page "
           f"(now {thr:.0%}). Model AUC is computed on a 25% holdout of synthetic history.")
if st.button("Re-run evaluation (logged)", type="primary"):
    audit.log(user, "", "EVAL_RUN",
              f"overall={ev['overall_accuracy']:.3f}; exclusion={ev['exclusion_accuracy']:.3f}; "
              f"{'STOP' if ev['stop'] else 'PASS'}",
              f"{ev['n']} cases; threshold {thr:.2f}; AUC {ev['auc']:.3f}", cfg)
    st.success("Evaluation re-run and logged.")
