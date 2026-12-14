"""Append-only audit log in SQLite.

Insert-only API: there is no update or delete function, and database triggers
abort any UPDATE or DELETE on the table, even from raw SQL.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["id", "timestamp", "user", "patient_id", "action", "decision", "reason", "config_hash"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL, user TEXT NOT NULL, patient_id TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL, decision TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '',
  config_hash TEXT NOT NULL DEFAULT '');
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
  BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
  BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS exclusion_registry (
  patient_id TEXT PRIMARY KEY, status TEXT NOT NULL, first_seen TEXT NOT NULL);
"""


def db_path() -> str:
    return os.environ.get("CAREGAP_DB") or str(ROOT / "caregap.db")


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(db_path())
    con.executescript(SCHEMA)
    return con


def config_hash(cfg: dict) -> str:
    """SHA-256 of the current configuration (a snapshot fingerprint)."""
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, default=str).encode()).hexdigest()[:16]


def log(user: str, patient_id: str, action: str, decision: str, reason: str, cfg: dict,
        now: datetime | None = None) -> None:
    ts = (now or datetime.now()).isoformat(timespec="seconds")
    with connect() as con:
        con.execute("INSERT INTO audit_log (timestamp,user,patient_id,action,decision,reason,config_hash)"
                    " VALUES (?,?,?,?,?,?,?)",
                    (ts, user or "(no name)", patient_id or "", action, decision, reason, config_hash(cfg)))


def read() -> pd.DataFrame:
    with connect() as con:
        return pd.read_sql_query("SELECT * FROM audit_log ORDER BY id DESC", con)
