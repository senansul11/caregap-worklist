"""Build one-row DataFrames and run them through the real pipeline."""
from datetime import date, timedelta

import pandas as pd

from core import config, pipeline

AS_OF = config.AS_OF_DATE


def iso(days_ago):
    return "" if days_ago is None else (AS_OF - timedelta(days=days_ago)).isoformat()


def ahead(days):
    return (AS_OF + timedelta(days=days)).isoformat()


def patient(**kw):
    row = dict(patient_id="T1", first_name="Pat", age=62, ckd_stage="3b", has_diabetes="false",
               last_egfr_date=iso(300), last_uacr_date=iso(400), last_a1c_date="", phone="555-0110",
               consent_sms="true", preferred_language="English", status_flag="active",
               upcoming_appt_date="", last_outreach_date="", outreach_attempts_90d=0,
               missed_appts_12m=1, assigned_coordinator="Coordinator A")
    row.update(kw)
    return row


def run_rows(rows, cfg):
    return pipeline.run(pd.DataFrame(rows), cfg).all_df


def status_of(cfg, **kw):
    return run_rows([patient(**kw)], cfg).iloc[0]["status"]
