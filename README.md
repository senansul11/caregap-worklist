# CareGap Worklist

A demo app that turns a monthly nephrology spreadsheet into a **checked, ranked, auditable outreach worklist**.
It finds CKD patients overdue for monitoring labs (eGFR, UACR, A1c for diabetics), removes anyone who must not be
contacted, ranks the rest, and drafts a fixed text message. **A human approves every item. Nothing is ever sent.**

> **Demo - synthetic data only.** Every patient in this repo and in the deployed app is fake. No real patient data,
> no API keys, no LLM calls. The only "model" is a small scikit-learn logistic regression trained at startup.

Built for BUAN 6385 (RPA) final assignment, "The Teardown". The six layers:

| Layer | In this app |
|---|---|
| Trigger | Upload a CSV, or click *Load sample data* |
| Data | Schema check, quarantine of bad rows, days-since-lab |
| Decide | Rules D2-D8, model D9 (non-response risk), humans D10-D11 |
| Act | Worklist + fixed templates; Approve/Skip/Escalate; send is *simulated* and logged |
| Guard | Code guards: exclusions, 14-day frequency, 3-attempt cap, SMS consent, daily batch cap, kill switch, template-only text |
| Observe | Append-only audit log, Evaluation page with a stop threshold, Cost page |

## Run locally

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python data/generate_synthetic.py   # optional: regenerates the CSVs (seed 42)
streamlit run app.py
pytest                              # 99 tests
```

Then: enter your name in the sidebar -> **Upload & Validate** -> *Load sample data* -> **Worklist** -> *Generate worklist*
-> **Patient Review** -> *Approve (simulate send)*.

## Deploy on Streamlit Community Cloud (free)

1. Push this repo to GitHub (public).
2. Go to <https://share.streamlit.io>, sign in with GitHub, click **Create app**.
3. Pick this repository, branch `main`, main file path `app.py`. Python 3.11-3.13. Click **Deploy**.
4. No secrets or environment variables are needed.

**Storage resets on restart.** Settings and the audit log live in a SQLite file (`caregap.db`). Streamlit Cloud wipes it
whenever the app restarts or goes to sleep. That is fine for a demo; a real deployment needs a persistent database.

## Pages

1. **Upload & Validate** - upload or load sample data; received / valid / quarantined counts; quarantine table with reasons; template CSV.
2. **Worklist** - 7 KPI tiles, sortable table, coordinator/status filters, CSV export.
3. **Patient Review** - decision trace D1-D11 with a reason for each, message preview, guard checks, Approve / Skip (reason required) / Escalate. Guards re-run on every click.
4. **Audit Log** - append-only (the database itself refuses UPDATE and DELETE); filters; CSV export.
5. **Evaluation** - 50 hand-labelled cases, accuracy, **exclusion accuracy (the stop metric)**, confusion matrix, model AUC.
6. **Cost Calculator** - cost per decision and per month vs the manual baseline, formula shown.
7. **Settings & Handoff** - owner-only settings (every change audited), kill switch, handoff panel with the three alert conditions.

## Sample files (`data/`)

| File | Purpose |
|---|---|
| `sample_patients.csv` | 299 rows with deliberate edge cases (below) |
| `bad_upload.csv` | Row errors: duplicate ID, future lab date, unknown stage, bad date -> quarantined; good rows kept |
| `bad_upload_missing_column.csv` | `consent_sms` column missing -> whole file rejected |
| `eval_set.csv` | 50 cases with `expected_status` |

Edge cases in the sample: `P00288` deceased, `P00289` hospice, `P00290` no SMS consent, `P00291` Spanish + clinician flag,
`P00292` appointment in 5 days, `P00293` contacted 3 days ago, `P00294` all labs blank, `P00295` stage 5D (dialysis),
`P00296` 3 attempts, `P00297` language "Other", `P00298` future-dated lab, `P00001` appears twice (both copies quarantined).

## How decisions are made

Fixed precedence for the final status:
`quarantine -> excluded -> out_of_scope -> not_overdue -> suppressed_appt -> blocked_frequency -> escalate -> ready_sms / ready_call`.
Ready patients are ranked first (severity tier: stage 4/5, then 3b, then 3a; then model non-response score), escalations after them.
Boundaries: a lab is overdue when days since the test is **greater than** its interval; an appointment suppresses outreach
when it is 0-30 days away (inclusive); outreach is blocked when the last contact was **fewer than** 14 days ago.
"Today" is the fixed date `AS_OF_DATE = 2026-12-01` in `core/config.py` so data and tests stay stable.

## Sticky exclusions

Every upload records patients seen as deceased/hospice/transplant/transferred in an exclusion registry. A later upload that
shows the same patient as `active` is **quarantined as a status reversal**; only the settings owner can release the patient
(reason required, audited). This stops a tampered spreadsheet from silently reviving an excluded patient.

## Evaluation independence

`data/eval_set.csv` labels are assigned **by construction inside `data/generate_synthetic.py`** ("build a patient who should
be excluded, label it excluded"). That file does not import `core/rules.py`, `core/guards.py` or `core/pipeline.py`
(a test enforces this), so the evaluation is not the rules grading themselves. The stop rule: the Evaluation page shows a red
STOP if exclusion accuracy **or** overall accuracy drops below `EVAL_STOP_THRESHOLD` (95%).

## Limits (read this)

Demo sign-in is only a typed name; settings "ownership" is a name match, which anyone can type. The app never reads lab values
or judges clinical urgency. It has not been tested on real data, real SMS delivery, or concurrent approvers.

## Layout

```
app.py, home.py            entry + navigation, home page
pages/                     the seven pages
core/                      config, schema, rules, guards, messages, model, pipeline, audit, state, actions, evaluation, ui
data/                      generator + CSVs
tests/                     pytest (rules, guards, pipeline, actions/audit, UI smoke tests)
```
