"""SQLite persistence. Everything needed to reproduce a past evaluation is stored:
job versions, scoring config versions, documents, task outputs, rankings and
reports, plus the run event stream and the agent message log."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, title TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS job_versions (
  job_id TEXT, version INTEGER, title TEXT, description TEXT, requirements_json TEXT,
  reason TEXT, created_at TEXT, PRIMARY KEY (job_id, version));
CREATE TABLE IF NOT EXISTS configs (job_id TEXT, version INTEGER, json TEXT, created_at TEXT, PRIMARY KEY (job_id, version));
CREATE TABLE IF NOT EXISTS documents (
  candidate_id TEXT PRIMARY KEY, job_id TEXT, document_id TEXT, file_name TEXT, media_type TEXT,
  sha256 TEXT, size_bytes INTEGER, path TEXT, uploaded_at TEXT, name TEXT, status TEXT, deleted INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS task_cache (key TEXT PRIMARY KEY, output_type TEXT, json TEXT);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, job_id TEXT, kind TEXT, status TEXT, job_version INTEGER, config_version INTEGER,
  created_at TEXT, summary_json TEXT, docset TEXT);
CREATE TABLE IF NOT EXISTS run_events (run_id TEXT, seq INTEGER, json TEXT, PRIMARY KEY (run_id, seq));
CREATE TABLE IF NOT EXISTS messages (run_id TEXT, idx INTEGER, json TEXT, PRIMARY KEY (run_id, idx));
CREATE TABLE IF NOT EXISTS outputs (run_id TEXT, task_id TEXT, output_type TEXT, json TEXT, PRIMARY KEY (run_id, task_id));
CREATE TABLE IF NOT EXISTS rankings (
  ranking_id TEXT PRIMARY KEY, job_id TEXT, run_id TEXT, job_version INTEGER, config_version INTEGER,
  created_at TEXT, docset TEXT, json TEXT);
"""


class Store:
    def __init__(self, path: Path):
        self.path = path
        self.conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)

    # ------------------------------------------------------------ primitives
    def x(self, sql: str, args: tuple = ()) -> None:
        with self.lock:
            self.conn.execute(sql, args)

    def q(self, sql: str, args: tuple = ()) -> List[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple = ()) -> Optional[sqlite3.Row]:
        rows = self.q(sql, args)
        return rows[0] if rows else None

    # ------------------------------------------------------------------ jobs
    def create_job(self, job_id: str, title: str, description: str, now: str, config_json: str) -> None:
        self.x("INSERT INTO jobs VALUES (?,?,?)", (job_id, title, now))
        self.x("INSERT INTO job_versions VALUES (?,?,?,?,?,?,?)", (job_id, 1, title, description, None, "created", now))
        self.x("INSERT INTO configs VALUES (?,?,?,?)", (job_id, 1, config_json, now))

    def jobs(self) -> List[sqlite3.Row]:
        return self.q("SELECT * FROM jobs ORDER BY created_at DESC")

    def job(self, job_id: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM jobs WHERE job_id=?", (job_id,))

    def delete_job(self, job_id: str) -> None:
        for t in ("jobs", "job_versions", "configs", "documents", "rankings"):
            self.x(f"DELETE FROM {t} WHERE job_id=?", (job_id,))

    def job_version(self, job_id: str, version: Optional[int] = None) -> Optional[sqlite3.Row]:
        if version is None:
            return self.one("SELECT * FROM job_versions WHERE job_id=? ORDER BY version DESC LIMIT 1", (job_id,))
        return self.one("SELECT * FROM job_versions WHERE job_id=? AND version=?", (job_id, version))

    def add_job_version(self, job_id: str, title: str, description: str, requirements_json: Optional[str], reason: str, now: str) -> int:
        cur = self.job_version(job_id)
        v = (cur["version"] if cur else 0) + 1
        self.x("INSERT INTO job_versions VALUES (?,?,?,?,?,?,?)", (job_id, v, title, description, requirements_json, reason, now))
        self.x("UPDATE jobs SET title=? WHERE job_id=?", (title, job_id))
        return v

    def config(self, job_id: str, version: Optional[int] = None) -> Optional[sqlite3.Row]:
        if version is None:
            return self.one("SELECT * FROM configs WHERE job_id=? ORDER BY version DESC LIMIT 1", (job_id,))
        return self.one("SELECT * FROM configs WHERE job_id=? AND version=?", (job_id, version))

    def add_config(self, job_id: str, config_json_fn, now: str) -> int:
        cur = self.config(job_id)
        v = (cur["version"] if cur else 0) + 1
        self.x("INSERT INTO configs VALUES (?,?,?,?)", (job_id, v, config_json_fn(v), now))
        return v

    # ------------------------------------------------------------- documents
    def add_document(self, row: Dict[str, Any]) -> None:
        cols = ",".join(row)
        self.x(f"INSERT INTO documents ({cols}) VALUES ({','.join('?' * len(row))})", tuple(row.values()))

    def documents(self, job_id: str) -> List[sqlite3.Row]:
        return self.q("SELECT * FROM documents WHERE job_id=? AND deleted=0 ORDER BY uploaded_at, file_name", (job_id,))

    def document(self, candidate_id: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM documents WHERE candidate_id=?", (candidate_id,))

    def update_document(self, candidate_id: str, **fields: Any) -> None:
        sets = ",".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE documents SET {sets} WHERE candidate_id=?", (*fields.values(), candidate_id))

    # ----------------------------------------------------------------- cache
    def cache_get(self, key: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM task_cache WHERE key=?", (key,))

    def cache_put(self, key: str, output_type: str, js: str) -> None:
        self.x("INSERT OR REPLACE INTO task_cache VALUES (?,?,?)", (key, output_type, js))

    # ------------------------------------------------------------------ runs
    def save_run(self, run: Dict[str, Any], docset: str) -> None:
        self.x(
            "INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?)",
            (
                run["run_id"],
                run["job_id"],
                run["kind"],
                run["status"],
                run["job_version"],
                run["config_version"],
                run["created_at"],
                json.dumps(run),
                docset,
            ),
        )

    def run(self, run_id: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM runs WHERE run_id=?", (run_id,))

    def latest_run(self, job_id: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM runs WHERE job_id=? ORDER BY created_at DESC LIMIT 1", (job_id,))

    def add_event(self, run_id: str, seq: int, js: str) -> None:
        self.x("INSERT OR REPLACE INTO run_events VALUES (?,?,?)", (run_id, seq, js))

    def events(self, run_id: str, after: int = 0) -> List[str]:
        return [r["json"] for r in self.q("SELECT json FROM run_events WHERE run_id=? AND seq>? ORDER BY seq", (run_id, after))]

    def save_messages(self, run_id: str, msgs: List[str]) -> None:
        for i, m in enumerate(msgs):
            self.x("INSERT OR REPLACE INTO messages VALUES (?,?,?)", (run_id, i, m))

    def messages(self, run_id: str) -> List[str]:
        return [r["json"] for r in self.q("SELECT json FROM messages WHERE run_id=? ORDER BY idx", (run_id,))]

    def save_output(self, run_id: str, task_id: str, output_type: str, js: str) -> None:
        self.x("INSERT OR REPLACE INTO outputs VALUES (?,?,?,?)", (run_id, task_id, output_type, js))

    def output(self, run_id: str, task_id: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM outputs WHERE run_id=? AND task_id=?", (run_id, task_id))

    # -------------------------------------------------------------- rankings
    def save_ranking(self, ranking_id: str, job_id: str, run_id: str, jv: int, cv: int, now: str, docset: str, js: str) -> None:
        self.x("INSERT OR REPLACE INTO rankings VALUES (?,?,?,?,?,?,?,?)", (ranking_id, job_id, run_id, jv, cv, now, docset, js))

    def rankings(self, job_id: str) -> List[sqlite3.Row]:
        return self.q("SELECT * FROM rankings WHERE job_id=? ORDER BY created_at DESC", (job_id,))

    def ranking(self, ranking_id: str) -> Optional[sqlite3.Row]:
        return self.one("SELECT * FROM rankings WHERE ranking_id=?", (ranking_id,))


_store: Optional[Store] = None


def get_store() -> Store:
    global _store
    if _store is None:
        from ..config import get_settings

        _store = Store(get_settings().db_path)
    return _store


def set_store(s: Store) -> None:
    global _store
    _store = s
