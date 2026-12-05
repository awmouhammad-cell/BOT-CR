"""Monster Hunter: World V0.1: knowledge base, HUD bar reading, observation page."""
import numpy as np
import pytest

from axiom.games.mhw import knowledge
from axiom.games.mhw.perception.hud import HudCalibration, HudTracker, read_bar
from axiom.games.mhw.perception.status import IMPLEMENTED, INFO_ITEMS

GREEN = (60, 200, 60)      # BGR
YELLOW = (40, 210, 230)    # BGR


def hud_frame(hp_px: int, st_px: int, w: int = 1920, h: int = 1080, noise: bool = True) -> np.ndarray:
    rng = np.random.default_rng(hp_px * 7 + st_px)
    f = (rng.integers(10, 50, (h, w, 3), dtype=np.uint8) if noise
         else np.zeros((h, w, 3), np.uint8))
    x0 = int(0.055 * w)
    if hp_px:
        f[int(0.040 * h):int(0.040 * h) + 12, x0:x0 + hp_px] = GREEN
    if st_px:
        f[int(0.060 * h):int(0.060 * h) + 8, x0:x0 + st_px] = YELLOW
    # A green tree far from the HUD must be ignored (outside the region).
    f[700:900, 900:1000] = GREEN
    return f


# -- knowledge -----------------------------------------------------------------
def test_knowledge_is_consistent():
    kb = knowledge.load()
    assert len(kb.weapons["weapons"]) == 14
    assert len({w["id"] for w in kb.weapons["weapons"]}) == 14
    mons = kb.monsters["monsters"]
    assert len(mons) == kb.monsters["count"] == 71
    assert len({m["id"] for m in mons}) == 71
    assert sum(m["expansion"] == "iceborne" for m in mons) == 35
    gj = kb.monster("great_jagras")["details"]
    assert gj["weakness_element"]["fire"] == 3 and gj["source"].startswith("https://")
    assert not kb.supported_weapons()          # no weapon claimed as playable yet
    sns = kb.movesets["sword_and_shield"]
    assert sns["source"].startswith("https://") and len(sns["moves"]) >= 10
    assert kb.unverified_points()              # unknowns are listed, not hidden


def test_info_items_honest():
    implemented = {i.key for i in INFO_ITEMS if i.status == IMPLEMENTED}
    assert implemented == {"health", "stamina"}
    assert all(i.needs for i in INFO_ITEMS)


# -- HUD -----------------------------------------------------------------------
def test_read_bar_finds_lengths():
    cal = HudCalibration()
    f = hud_frame(500, 380)
    hp = read_bar(f, "health", cal)
    st = read_bar(f, "stamina", cal)
    assert hp.found and abs(hp.length_px - 500) <= 2
    assert st.found and abs(st.length_px - 380) <= 2


def test_missing_bar_is_not_invented():
    r = read_bar(hud_frame(0, 0), "health", HudCalibration())
    assert not r.found and r.length_px == 0


def test_tracker_learns_reference_and_reports_percent(tmp_path):
    store = tmp_path / "refs.json"
    t = HudTracker(store=store)
    for _ in range(4):
        out = t.update(hud_frame(600, 400))
    assert out["health"].reference_px == pytest.approx(600, abs=2)
    for _ in range(4):
        out = t.update(hud_frame(300, 100))
    assert out["health"].percent == pytest.approx(50, abs=1)
    assert out["stamina"].percent == pytest.approx(25, abs=1)
    # Not calibrated: confidence is capped and the note says so.
    assert out["health"].confidence <= 0.75 and "non calibr" in out["health"].note
    # The reference is persisted.
    t2 = HudTracker(store=store)
    out = t2.update(hud_frame(150, 400))
    assert out["health"].percent == pytest.approx(25, abs=1)


def test_tracker_first_frame_has_no_percent():
    out = HudTracker().update(hud_frame(600, 400))
    assert out["health"].found and out["health"].percent is None and not out["health"].certain


def test_tracker_flags_moved_bar():
    t = HudTracker()
    for _ in range(4):
        t.update(hud_frame(600, 400))
    moved = np.roll(hud_frame(600, 400, noise=False), 200, axis=1)
    out = t.update(moved)
    assert out["health"].confidence < 0.5 and not out["health"].certain


def test_calibration_roundtrip(tmp_path):
    p = tmp_path / "cal.json"
    cal = HudCalibration()
    cal.verified = True
    cal.save(p)
    assert HudCalibration.load(p).verified
    p.write_text("{oops", encoding="utf-8")
    assert not HudCalibration.load(p).verified    # unreadable -> defaults, logged


def test_hud_read_is_fast():
    import time
    t = HudTracker()
    f = hud_frame(500, 300)
    t0 = time.perf_counter()
    for _ in range(10):
        t.update(f)
    assert (time.perf_counter() - t0) / 10 < 0.05


# -- page ----------------------------------------------------------------------
def test_mhw_hunt_page(qtbot, qapp, tmp_path):
    from axiom.app import build_context, parse_args
    from tests.test_ui import run_startup
    c = build_context(parse_args(["--home", str(tmp_path), "--test-source", "--game", "mhw"]))
    try:
        ctrl, _ = run_startup(qtbot, qapp, c, splash=False)
        w = ctrl.window
        assert c.profile.id == "mhw"
        assert "hunt" in w.pages and "automation" not in w.pages
        w.navigate("hunt", animate=False)
        page = w.pages["hunt"]
        page.on_frame(1, hud_frame(500, 300))
        assert page.tracker.last["health"].found
        assert page.info_table.rowCount() == len(INFO_ITEMS)
        page._reset()
        assert not page.tracker.refs
        w.emergency_stop()
        w.close()
    finally:
        if c.capture:
            c.capture.stop()
        if c.db:
            c.db.close()
