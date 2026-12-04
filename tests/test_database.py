import sqlite3

from axiom.memory.database import LATEST_VERSION, Database


def test_migrate_and_sessions(tmp_path):
    db = Database(tmp_path / "a.db")
    assert db.migrate() == list(range(1, LATEST_VERSION + 1))
    assert db.migrate() == []
    sid = db.start_app_session("0.1.0")
    cid = db.start_capture_session("clash_royale", "wgc", "Clash Royale", "crosvm.exe", 540, 960)
    db.end_capture_session(cid, 300, 29.5, "arrêt")
    db.add_error("ERROR", "test", "boom")
    db.add_dataset_capture("clash_royale", "/x.png", 540, 960, "wgc")
    s = db.stats()
    assert s["app_sessions"] == 1 and s["capture_sessions"] == 1
    assert s["frames_captured"] == 300 and s["errors"] == 1 and s["dataset_captures"] == 1
    db.end_app_session()
    db.close()
    db2 = Database(tmp_path / "a.db")
    assert db2.version == LATEST_VERSION
    assert db2.query("SELECT exit_status FROM app_sessions WHERE id=?", (sid,))[0]["exit_status"] == "normale"
    db2.close()


def test_crashed_session_marked(tmp_path):
    db = Database(tmp_path / "a.db"); db.migrate(); db.start_app_session("0.1.0"); db.close()
    db = Database(tmp_path / "a.db"); db.migrate(); db.start_app_session("0.1.0")
    rows = db.query("SELECT exit_status FROM app_sessions ORDER BY id")
    assert rows[0]["exit_status"] == "interrompue"


def test_newer_db_refused(tmp_path):
    p = tmp_path / "a.db"
    c = sqlite3.connect(p); c.execute(f"PRAGMA user_version = {LATEST_VERSION + 5}"); c.close()
    db = Database(p)
    try:
        db.migrate()
        assert False, "should refuse"
    except RuntimeError:
        pass


def test_export_and_clear(tmp_path):
    db = Database(tmp_path / "a.db"); db.migrate(); db.start_app_session("0.1.0")
    db.add_error("WARNING", "x", "y")
    out = tmp_path / "e.json"
    db.export_json(out)
    assert "error_events" in out.read_text(encoding="utf-8")
    assert db.clear_table("error_events") == 1
    db.clear_table("app_sessions")
    assert db.stats()["app_sessions"] == 1  # current session kept


def test_upgrade_from_v1_keeps_data_and_backs_up(tmp_path, monkeypatch):
    import axiom.memory.database as m
    monkeypatch.setattr(m, "MIGRATIONS", m.MIGRATIONS[:1])
    monkeypatch.setattr(m, "LATEST_VERSION", 1)
    db = m.Database(tmp_path / "a.db")
    db.migrate()
    db.add_dataset_capture("clash_royale", "/x.png", 1, 1, "wgc")
    db.close()
    monkeypatch.undo()
    db = Database(tmp_path / "a.db")
    assert db.migrate() == list(range(2, LATEST_VERSION + 1))
    assert (tmp_path / "a.v1.bak").exists()
    assert db.stats()["dataset_captures"] == 1
    db.add_sim_run({"style": "balanced", "opponent": "random", "deck": [], "opponent_deck": [],
                    "matches": 1, "wins": 1, "losses": 0, "draws": 0, "avg_duration_s": 100,
                    "avg_decision_ms": 0.1, "max_decision_ms": 0.2},
                   [{"seed": 0, "winner": 0, "crowns": (1, 0), "duration_s": 100, "plays": ["knight"]}])
    assert db.sim_summary()["win_rate"] == 1.0
    assert db.sim_card_stats()[0]["card"] == "knight"
    assert db.clear_table("sim_runs") == 1
    assert db.query("SELECT COUNT(*) AS n FROM sim_matches")[0]["n"] == 0
    db.close()
