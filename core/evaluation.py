"""Run the 50-case eval set through the pipeline and score it against the human labels."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from core import model, pipeline

EVAL_PATH = Path(__file__).resolve().parents[1] / "data" / "eval_set.csv"
READY = ("ready_sms", "ready_call")


def load_eval() -> pd.DataFrame:
    return pd.read_csv(EVAL_PATH, dtype=str, keep_default_na=False)


def run_eval(cfg: dict) -> dict:
    ev = load_eval()
    res = pipeline.run(ev, cfg).all_df
    pred = res["status"].reset_index(drop=True)
    exp = ev["expected_status"].reset_index(drop=True)
    correct = pred == exp
    excl = exp == "excluded"
    exclusion_acc = float((pred[excl] == "excluded").mean()) if excl.any() else 1.0
    wrongful = int(((pred.isin(READY)) & (~exp.isin(READY))).sum())
    excluded_contacted = int((excl & pred.isin(READY)).sum())
    order = pipeline.STATUSES
    cm = pd.crosstab(exp, pred).reindex(index=order, columns=order, fill_value=0)
    threshold = cfg["EVAL_STOP_THRESHOLD"]
    overall = float(correct.mean())
    return {
        "n": len(ev), "overall_accuracy": overall, "exclusion_accuracy": exclusion_acc,
        "wrongful_outreach": wrongful, "excluded_contacted": excluded_contacted,
        "auc": model.train().auc, "confusion": cm, "threshold": threshold,
        "stop": exclusion_acc < threshold or overall < threshold,
        "mismatches": ev.assign(predicted=pred.values)[~correct.values][["patient_id", "expected_status", "predicted"]],
    }
