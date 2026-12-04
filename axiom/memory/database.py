"""AXIOM Memory - versioned SQLite storage.

The schema version lives in ``PRAGMA user_version``. Migrations are applied in
order and only ever add structure; a copy of the database is taken before any
migration so an update never destroys user data.
"""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

log = logging.getLogger("axiom.memory.database")

# (version, description, SQL). Append new migrations; never edit a released one.
MIGRATIONS: list[tuple[int, str, str]] = [
    (1, "Schéma initial V0.1", """
        CREATE TABLE app_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at REAL NOT NULL,
            ended_at REAL,
            app_version TEXT NOT NULL,
            exit_status TEXT
        );
        CREATE TABLE capture_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_session_id INTEGER REFERENCES app_sessions(id) ON DELETE SET NULL,
            started_at REAL NOT NULL,
            ended_at REAL,
            game_id TEXT,
            backend TEXT,
            window_title TEXT,
            process_name TEXT,
            width INTEGER,
            height INTEGER,
            frames INTEGER DEFAULT 0,
            avg_fps REAL,
            end_reason TEXT
        );
        CREATE TABLE error_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            app_session_id INTEGER REFERENCES app_sessions(id) ON DELETE SET NULL,
            ts REAL NOT NULL,
            level TEXT NOT NULL,
            source TEXT,
            message TEXT NOT NULL
        );
        CREATE TABLE dataset_captures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            game_id TEXT,
            file_path TEXT NOT NULL,
            width INTEGER,
            height INTEGER,
            backend TEXT,
            kind TEXT NOT NULL DEFAULT 'dataset',
            label TEXT,
            split TEXT
        );
        CREATE INDEX idx_error_events_ts ON error_events(ts);
        CREATE INDEX idx_capture_sessions_started ON capture_sessions(started_at);
    """),
    (2, "Simulation, tâches V0.2", """
        CREATE TABLE sim_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            app_version TEXT,
            style TEXT NOT NULL,
            opponent TEXT NOT NULL,
            deck TEXT NOT NULL,
            opponent_deck TEXT NOT NULL,
            matches INTEGER NOT NULL,
            wins INTEGER NOT NULL,
            losses INTEGER NOT NULL,
            draws INTEGER NOT NULL,
            avg_duration_s REAL,
            avg_decision_ms REAL,
            max_decision_ms REAL
        );
        CREATE TABLE sim_matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL REFERENCES sim_runs(id) ON DELETE CASCADE,
            seed INTEGER NOT NULL,
            winner INTEGER,
            crowns_me INTEGER,
            crowns_opp INTEGER,
            duration_s REAL,
            plays TEXT
        );
        CREATE TABLE task_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL NOT NULL,
            task_id TEXT NOT NULL,
            environment TEXT NOT NULL,
            state TEXT NOT NULL,
            detail TEXT
        );
        CREATE INDEX idx_sim_matches_run ON sim_matches(run_id);
        CREATE INDEX idx_task_events_ts ON task_events(ts);
    """),
]

LATEST_VERSION = MIGRATIONS[-1][0]


class Database:
    """Small thread-safe wrapper around one SQLite connection."""

    def __init__(self, path: Path | str):
        self.path = Path(path) if str(path) != ":memory:" else None
        self._lock = threading.RLock()
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path) if self.path else ":memory:",
                                     check_same_thread=False, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            if self.path is not None:
                self._conn.execute("PRAGMA journal_mode = WAL")
        self.session_id: int | None = None

    # -- schema -----------------------------------------------------------
    @property
    def version(self) -> int:
        with self._lock:
            return int(self._conn.execute("PRAGMA user_version").fetchone()[0])

    def migrate(self) -> list[int]:
        """Apply pending migrations. Returns the versions applied."""
        current = self.version
        if current > LATEST_VERSION:
            raise RuntimeError(
                f"La base de données (v{current}) provient d'une version plus récente "
                f"d'AXIOM (cette version gère v{LATEST_VERSION}).")
        pending = [m for m in MIGRATIONS if m[0] > current]
        if not pending:
            return []
        if current > 0 and self.path is not None and self.path.exists():
            backup = self.path.with_name(f"{self.path.stem}.v{current}.bak")
            with self._lock:
                self._conn.execute("PRAGMA wal_checkpoint(FULL)")
            shutil.copy2(self.path, backup)
            log.info("Sauvegarde avant migration : %s", backup)
        applied = []
        with self._lock:
            for version, desc, sql in pending:
                try:
                    self._conn.executescript("BEGIN;" + sql + f"; PRAGMA user_version = {version}; COMMIT;")
                except Exception:
                    if self._conn.in_transaction:
                        self._conn.rollback()
                    raise
                applied.append(version)
                log.info("Migration de la base appliquée : v%d (%s)", version, desc)
        return applied

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except sqlite3.Error:
                pass

    # -- helpers ------------------------------------------------------------
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            self._conn.commit()
            return cur

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, tuple(params)).fetchall()]

    def scalar(self, sql: str, params: Iterable[Any] = ()) -> Any:
        with self._lock:
            row = self._conn.execute(sql, tuple(params)).fetchone()
            return row[0] if row else None

    # -- app sessions -------------------------------------------------------
    def start_app_session(self, version: str) -> int:
        # Sessions left open by a crash are closed with an explicit status.
        self.execute("UPDATE app_sessions SET exit_status = 'interrompue' "
                     "WHERE ended_at IS NULL AND exit_status IS NULL")
        cur = self.execute("INSERT INTO app_sessions(started_at, app_version) VALUES (?, ?)",
                           (time.time(), version))
        self.session_id = int(cur.lastrowid)
        return self.session_id

    def end_app_session(self, status: str = "normale") -> None:
        if self.session_id is None:
            return
        self.execute("UPDATE app_sessions SET ended_at = ?, exit_status = ? WHERE id = ?",
                     (time.time(), status, self.session_id))

    # -- capture sessions ---------------------------------------------------
    def start_capture_session(self, game_id: str | None, backend: str, window_title: str,
                              process_name: str, width: int, height: int) -> int:
        cur = self.execute(
            "INSERT INTO capture_sessions(app_session_id, started_at, game_id, backend, "
            "window_title, process_name, width, height) VALUES (?,?,?,?,?,?,?,?)",
            (self.session_id, time.time(), game_id, backend, window_title, process_name,
             width, height))
        return int(cur.lastrowid)

    def end_capture_session(self, capture_id: int, frames: int, avg_fps: float,
                            reason: str) -> None:
        self.execute("UPDATE capture_sessions SET ended_at = ?, frames = ?, avg_fps = ?, "
                     "end_reason = ? WHERE id = ?",
                     (time.time(), frames, avg_fps, reason, capture_id))

    # -- errors -------------------------------------------------------------
    def add_error(self, level: str, source: str, message: str, ts: float | None = None) -> None:
        self.execute("INSERT INTO error_events(app_session_id, ts, level, source, message) "
                     "VALUES (?,?,?,?,?)",
                     (self.session_id, ts or time.time(), level, source, message[:4000]))

    # -- dataset ------------------------------------------------------------
    def add_dataset_capture(self, game_id: str | None, file_path: str, width: int, height: int,
                            backend: str, kind: str = "dataset") -> int:
        cur = self.execute(
            "INSERT INTO dataset_captures(ts, game_id, file_path, width, height, backend, kind) "
            "VALUES (?,?,?,?,?,?,?)", (time.time(), game_id, file_path, width, height, backend, kind))
        return int(cur.lastrowid)

    # -- simulation -----------------------------------------------------------
    def add_sim_run(self, summary: dict, matches: list[dict]) -> int:
        cur = self.execute(
            "INSERT INTO sim_runs(ts, app_version, style, opponent, deck, opponent_deck, matches, "
            "wins, losses, draws, avg_duration_s, avg_decision_ms, max_decision_ms) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (time.time(), summary.get("app_version"), summary["style"], summary["opponent"],
             json.dumps(summary["deck"]), json.dumps(summary["opponent_deck"]), summary["matches"],
             summary["wins"], summary["losses"], summary["draws"], summary["avg_duration_s"],
             summary["avg_decision_ms"], summary["max_decision_ms"]))
        run_id = int(cur.lastrowid)
        with self._lock:
            self._conn.executemany(
                "INSERT INTO sim_matches(run_id, seed, winner, crowns_me, crowns_opp, duration_s, plays) "
                "VALUES (?,?,?,?,?,?,?)",
                [(run_id, m["seed"], m["winner"], m["crowns"][0], m["crowns"][1], m["duration_s"],
                  json.dumps(m["plays"])) for m in matches])
            self._conn.commit()
        return run_id

    def sim_summary(self) -> dict[str, Any]:
        row = self.query("SELECT COUNT(*) AS runs, COALESCE(SUM(matches),0) AS matches, "
                         "COALESCE(SUM(wins),0) AS wins, COALESCE(SUM(losses),0) AS losses, "
                         "COALESCE(SUM(draws),0) AS draws, AVG(avg_duration_s) AS avg_duration_s, "
                         "AVG(avg_decision_ms) AS avg_decision_ms, MAX(max_decision_ms) AS max_decision_ms "
                         "FROM sim_runs")[0]
        row["win_rate"] = (row["wins"] / row["matches"]) if row["matches"] else None
        return row

    def sim_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM sim_runs ORDER BY id DESC LIMIT ?", (limit,))

    def sim_card_stats(self) -> list[dict[str, Any]]:
        """Per card played by AXIOM in simulation: matches where played and win rate."""
        agg: dict[str, list[int]] = {}
        for r in self.query("SELECT winner, plays FROM sim_matches"):
            try:
                mine = set(json.loads(r["plays"] or "[]"))
            except ValueError:
                continue
            for c in mine:
                a = agg.setdefault(c, [0, 0])
                a[0] += 1
                a[1] += 1 if r["winner"] == 0 else 0
        return sorted(({"card": c, "matches": m, "wins": w, "win_rate": w / m} for c, (m, w) in agg.items()),
                      key=lambda d: -d["matches"])

    # -- tasks ----------------------------------------------------------------
    def add_task_event(self, task_id: str, environment: str, state: str, detail: str = "") -> None:
        self.execute("INSERT INTO task_events(ts, task_id, environment, state, detail) VALUES (?,?,?,?,?)",
                     (time.time(), task_id, environment, state, detail[:2000]))

    def task_events(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM task_events ORDER BY id DESC LIMIT ?", (limit,))

    def set_capture_label(self, capture_id: int, label: str | None) -> None:
        self.execute("UPDATE dataset_captures SET label = ? WHERE id = ?", (label or None, capture_id))

    def dataset_rows(self, limit: int = 500) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM dataset_captures WHERE kind = 'dataset' ORDER BY id DESC LIMIT ?",
                          (limit,))

    # -- statistics ---------------------------------------------------------
    def stats(self) -> dict[str, Any]:
        now = time.time()
        return {
            "app_sessions": self.scalar("SELECT COUNT(*) FROM app_sessions") or 0,
            "total_runtime_s": self.scalar(
                "SELECT COALESCE(SUM(COALESCE(ended_at, ?) - started_at), 0) FROM app_sessions",
                (now,)) or 0.0,
            "capture_sessions": self.scalar("SELECT COUNT(*) FROM capture_sessions") or 0,
            "frames_captured": self.scalar("SELECT COALESCE(SUM(frames), 0) FROM capture_sessions") or 0,
            "avg_capture_fps": self.scalar(
                "SELECT AVG(avg_fps) FROM capture_sessions WHERE avg_fps IS NOT NULL AND frames > 0"),
            "dataset_captures": self.scalar(
                "SELECT COUNT(*) FROM dataset_captures WHERE kind = 'dataset'") or 0,
            "manual_captures": self.scalar(
                "SELECT COUNT(*) FROM dataset_captures WHERE kind = 'manual'") or 0,
            "errors": self.scalar("SELECT COUNT(*) FROM error_events WHERE level = 'ERROR'") or 0,
            "warnings": self.scalar("SELECT COUNT(*) FROM error_events WHERE level = 'WARNING'") or 0,
        }

    # -- export / deletion --------------------------------------------------
    TABLES = ("app_sessions", "capture_sessions", "error_events", "dataset_captures",
              "sim_runs", "sim_matches", "task_events")

    def export_json(self, path: Path) -> None:
        payload = {"schema_version": self.version, "exported_at": time.time()}
        for t in self.TABLES:
            payload[t] = self.query(f"SELECT * FROM {t} ORDER BY id")
        Path(path).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def clear_table(self, table: str) -> int:
        if table not in self.TABLES:
            raise ValueError(f"Table inconnue : {table}")
        if table == "app_sessions":
            # Keep the running session row.
            cur = self.execute("DELETE FROM app_sessions WHERE id IS NOT ?", (self.session_id,))
        elif table == "sim_runs":
            self.execute("DELETE FROM sim_matches")
            cur = self.execute("DELETE FROM sim_runs")
        else:
            cur = self.execute(f"DELETE FROM {table}")
        return cur.rowcount


class DatabaseLogHandler(logging.Handler):
    """Persists WARNING and ERROR log records into ``error_events``."""

    def __init__(self, db: Database):
        super().__init__(level=logging.WARNING)
        self.db = db

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith("axiom.memory.database"):
            return  # avoid recursion if the database itself fails
        try:
            self.db.add_error(record.levelname, record.name, record.getMessage(), record.created)
        except Exception:
            pass
