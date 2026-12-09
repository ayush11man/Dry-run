"""Tiny SQLite store for interviews. One row per interview, JSON columns.

SQLite is plenty for a college deployment (hundreds of users). For a large
public launch, swap this file for PostgreSQL - nothing else needs to change.
"""
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from core import config

DB_PATH = Path(os.environ.get("DRYRUN_DB", config.DATA_DIR / "app.db"))
_lock = threading.RLock()
JSON_COLS = ("meta", "questions", "baseline", "answers", "result")


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    config.ensure_dirs()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock, _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS interviews (
            id TEXT PRIMARY KEY, client TEXT NOT NULL, created REAL NOT NULL,
            meta TEXT, questions TEXT, baseline TEXT, answers TEXT,
            status TEXT NOT NULL, result TEXT, error TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_client ON interviews(client, created)")


def _row(r):
    if r is None:
        return None
    d = dict(r)
    for k in JSON_COLS:
        d[k] = json.loads(d[k]) if d.get(k) else None
    return d


def create(id_, client, meta, questions):
    with _lock, _conn() as c:
        c.execute("INSERT INTO interviews (id, client, created, meta, questions, answers, status) "
                  "VALUES (?,?,?,?,?,?,?)",
                  (id_, client, time.time(), json.dumps(meta), json.dumps(questions),
                   json.dumps([None] * len(questions)), "in_progress"))


def get(id_):
    with _lock, _conn() as c:
        return _row(c.execute("SELECT * FROM interviews WHERE id=?", (id_,)).fetchone())


def update(id_, **fields):
    sets, vals = [], []
    for k, v in fields.items():
        sets.append(f"{k}=?")
        vals.append(json.dumps(v, default=str) if k in JSON_COLS else v)
    with _lock, _conn() as c:
        c.execute(f"UPDATE interviews SET {', '.join(sets)} WHERE id=?", (*vals, id_))


def set_answer(id_, index, answer):
    """Atomic read-modify-write of one answer slot."""
    with _lock:
        rec = get(id_)
        answers = rec["answers"]
        answers[index] = answer
        update(id_, answers=answers)


def list_for(client, limit=50):
    with _lock, _conn() as c:
        rows = c.execute("SELECT id, created, meta, status, result FROM interviews WHERE client=? "
                         "ORDER BY created DESC LIMIT ?", (client, limit)).fetchall()
    out = []
    for r in rows:
        meta = json.loads(r["meta"])
        result = json.loads(r["result"]) if r["result"] else None
        out.append({"id": r["id"], "created": r["created"], "role": meta["role"],
                    "interview_type": meta["interview_type"], "difficulty": meta["difficulty"],
                    "status": r["status"],
                    "scores": result["scores"] if result else None})
    return out


def count_since(client, since):
    with _lock, _conn() as c:
        return c.execute("SELECT COUNT(*) FROM interviews WHERE client=? AND created>=?",
                         (client, since)).fetchone()[0]


def count_all_since(since):
    with _lock, _conn() as c:
        return c.execute("SELECT COUNT(*) FROM interviews WHERE created>=?", (since,)).fetchone()[0]


def delete(id_):
    with _lock, _conn() as c:
        c.execute("DELETE FROM interviews WHERE id=?", (id_,))
