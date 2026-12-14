"""D9: non-response risk model (logistic regression on synthetic history).

Trained at startup (deterministic, random_state=42) and cached. The score is
P(patient does NOT respond to outreach). It only orders the worklist; it never
decides who is contacted.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import train_test_split

from core.config import RANDOM_STATE

FEATURES = ["age", "missed_appts_12m", "outreach_attempts_90d", "consent_sms",
            "days_since_last_lab", "lang_spanish", "lang_other"]
FEATURE_LABELS = {
    "age": "age", "missed_appts_12m": "missed appointments (12 mo)",
    "outreach_attempts_90d": "outreach attempts (90 d)", "consent_sms": "SMS consent",
    "days_since_last_lab": "days since most recent lab",
    "lang_spanish": "Spanish-speaking", "lang_other": "language: Other",
}
NO_LAB_DAYS = 730  # used when every lab date is blank


def make_features(df: pd.DataFrame) -> pd.DataFrame:
    """Build the model matrix from validated patient rows."""
    days = df[["days_since_egfr", "days_since_uacr", "days_since_a1c"]].min(axis=1)
    days = days.fillna(NO_LAB_DAYS).clip(upper=NO_LAB_DAYS)
    return pd.DataFrame({
        "age": df["age"].astype(float),
        "missed_appts_12m": df["missed_appts_12m"].astype(float),
        "outreach_attempts_90d": df["outreach_attempts_90d"].astype(float),
        "consent_sms": df["consent_sms"].astype(float),
        "days_since_last_lab": days.astype(float),
        "lang_spanish": (df["preferred_language"] == "Spanish").astype(float),
        "lang_other": (df["preferred_language"] == "Other").astype(float),
    }, index=df.index)[FEATURES]


def synthetic_history(n: int = 2000, seed: int = RANDOM_STATE) -> pd.DataFrame:
    """Synthetic outreach history; label from a KNOWN formula plus noise."""
    rng = np.random.default_rng(seed)
    age = np.clip(rng.normal(65, 12, n), 18, 95)
    missed = np.clip(rng.poisson(0.8, n), 0, 6)
    attempts = rng.integers(0, 5, n)
    consent = rng.binomial(1, 0.7, n)
    days = rng.uniform(0, NO_LAB_DAYS, n)
    lang = rng.choice(["English", "Spanish", "Other"], n, p=[0.7, 0.2, 0.1])
    logit = (1.0 - 0.02 * (age - 65) - 0.5 * missed - 0.35 * attempts + 0.8 * consent
             - 0.0015 * days + 0.2 * (lang == "Spanish") - 0.6 * (lang == "Other")
             + rng.normal(0, 0.5, n))
    responded = rng.binomial(1, 1 / (1 + np.exp(-logit)))
    return pd.DataFrame({
        "age": age, "missed_appts_12m": missed, "outreach_attempts_90d": attempts,
        "consent_sms": consent.astype(float), "days_since_last_lab": days,
        "lang_spanish": (lang == "Spanish").astype(float),
        "lang_other": (lang == "Other").astype(float),
        "responded_to_last_outreach": responded,
    })


@dataclass
class ModelBundle:
    model: LogisticRegression
    mean: np.ndarray
    std: np.ndarray
    auc: float
    n_train: int
    n_test: int


@lru_cache(maxsize=1)
def train() -> ModelBundle:
    """Train once per process. 75/25 split, returns model + holdout AUC."""
    hist = synthetic_history()
    X = hist[FEATURES].to_numpy(dtype=float)
    y = hist["responded_to_last_outreach"].to_numpy()
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.25, random_state=RANDOM_STATE, stratify=y)
    mean, std = Xtr.mean(axis=0), Xtr.std(axis=0)
    std[std == 0] = 1.0
    model = LogisticRegression(random_state=RANDOM_STATE, max_iter=1000)
    model.fit((Xtr - mean) / std, ytr)
    auc = float(roc_auc_score(yte, model.predict_proba((Xte - mean) / std)[:, 1]))
    return ModelBundle(model, mean, std, auc, len(ytr), len(yte))


def score(df: pd.DataFrame) -> pd.Series:
    """P(non-response) for each validated patient row."""
    if len(df) == 0:
        return pd.Series(dtype=float)
    b = train()
    Z = (make_features(df).to_numpy(dtype=float) - b.mean) / b.std
    return pd.Series(b.model.predict_proba(Z)[:, 0], index=df.index)  # class 0 = did not respond


def top_features(row_features: pd.Series, k: int = 2) -> list[str]:
    """Top-k contributors to the non-response score: |coef x standardized value|."""
    b = train()
    z = (row_features[FEATURES].to_numpy(dtype=float) - b.mean) / b.std
    contrib = -b.model.coef_[0] * z  # sign flipped: positive = pushes toward non-response
    order = np.argsort(-np.abs(contrib))[:k]
    return [f"{FEATURE_LABELS[FEATURES[i]]} ({'raises' if contrib[i] > 0 else 'lowers'} risk)" for i in order]
