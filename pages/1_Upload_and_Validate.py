import pandas as pd
import streamlit as st

from core import audit, pipeline, schema, state, ui
from pathlib import Path

cfg, user = ui.setup("Upload & Validate", "📥")
SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample_patients.csv"


def load(raw: pd.DataFrame, source: str) -> None:
    errors = schema.validate_columns(raw)
    if errors:
        st.session_state["load_errors"] = (source, errors)
        audit.log(user, "", "DATA_LOAD", "file rejected", f"{source}: " + "; ".join(errors), cfg)
        return
    st.session_state.pop("load_errors", None)
    st.session_state["raw_df"] = raw
    st.session_state["source"] = source
    st.session_state["raw_version"] = st.session_state.get("raw_version", 0) + 1
    st.session_state.pop("worklist_ready", None)
    valid, quarantine = pipeline.validate(raw, cfg, state.exclusion_registry())
    audit.log(user, "", "DATA_LOAD", f"{len(raw)} received / {len(valid)} valid / {len(quarantine)} quarantined",
              f"Loaded {source}", cfg)
    state.register_exclusions(valid, user, cfg)


c1, c2, c3 = st.columns([2, 1, 1])
with c1:
    up = st.file_uploader("Monthly patient extract (CSV)", type="csv")
with c2:
    st.write("")
    if st.button("Load sample data", type="primary", width="stretch"):
        load(pd.read_csv(SAMPLE, dtype=str, keep_default_na=False), "sample_patients.csv")
with c3:
    st.write("")
    st.download_button("Download template CSV", schema.template_csv(), "caregap_template.csv",
                       "text/csv", width="stretch")

if up is not None and st.session_state.get("_last_upload") != up.file_id:
    st.session_state["_last_upload"] = up.file_id
    try:
        load(pd.read_csv(up, dtype=str, keep_default_na=False), up.name)
    except Exception as e:  # unreadable file
        st.session_state["load_errors"] = (up.name, [f"Could not read the file as CSV: {e}"])

if "load_errors" in st.session_state:
    src, errs = st.session_state["load_errors"]
    st.error(f"**{src} was rejected.** Fix these and upload again:")
    for e in errs:
        st.markdown(f"- {e}")

raw = st.session_state.get("raw_df")
if raw is None:
    if "load_errors" not in st.session_state:
        st.info("Upload a CSV or click **Load sample data** to begin.")
    st.stop()

valid, quarantine = pipeline.validate(raw, cfg, state.exclusion_registry())
st.subheader(f"Loaded: {st.session_state['source']}")
m1, m2, m3 = st.columns(3)
m1.metric("Rows received", len(raw))
m2.metric("Valid", len(valid))
m3.metric("Quarantined", len(quarantine))
share = len(quarantine) / max(len(raw), 1)
if share > cfg["QUARANTINE_ALERT_SHARE"]:
    st.warning(f"{share:.0%} of rows are quarantined (alert level is {cfg['QUARANTINE_ALERT_SHARE']:.0%}). "
               "Tell the Population Health Manager before using this file.")

st.subheader("Quarantine (never reaches the worklist)")
if len(quarantine):
    st.dataframe(quarantine[["_row", "patient_id", "first_name", "ckd_stage", "reasons"]]
                 .rename(columns={"_row": "file row"}), hide_index=True, width="stretch")
else:
    st.success("No rows were quarantined.")

with st.expander("Valid rows (preview)"):
    show = valid.drop(columns=["_row"]).copy()
    for c in schema.DATE_COLS:
        show[c] = show[c].dt.date
    st.dataframe(show, hide_index=True, width="stretch")
st.caption("Next: open **Worklist** in the sidebar.")
