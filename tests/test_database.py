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
