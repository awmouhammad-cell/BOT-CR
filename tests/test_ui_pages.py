"""Exercises the V0.2 pages end to end (offscreen)."""
from PySide6.QtWidgets import QMessageBox

from tests.test_ui import ctx, run_startup  # noqa: F401  (fixture reuse)


def test_game_pages(qtbot, qapp, ctx, monkeypatch):  # noqa: F811
    ctrl, _ = run_startup(qtbot, qapp, ctx, splash=False)
    w = ctrl.window
    # Deck: change a card, save, analysis updates
    w.navigate("deck", animate=False)
    deck = w.pages["deck"]
    i = deck.combos[0].findData("giant")
    deck.combos[0].setCurrentIndex(i)
    deck.save_deck()
    assert ctx.config.strategy.deck[0] == "giant"
    assert deck.t_avg.findChildren(type(deck.status))  # tiles exist
    # Strategy: commented match runs in a thread and fills the table
    w.navigate("strategy", animate=False)
    st = w.pages["strategy"]
    st.start_evaluation(commented=True)
    qtbot.waitUntil(lambda: not st._busy, timeout=20000)
    assert st.table.rowCount() > 0
    assert ctx.db.sim_summary()["matches"] == 1
    # Tasks: simulated run with an automatic "yes" to the confirmation dialog
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    ctx.config.tasks.gold_budget = 100000
    w.navigate("tasks", animate=False)
    tp = w.pages["tasks"]
    tp.run_simulation()
    assert tp.sim_table.rowCount() == 6
    assert "dépensées : 0" in tp.sim_info.text()
    # Stats shows simulation data
    w.navigate("stats", animate=False)
    w.pages["stats"].on_shown()
    assert w.pages["stats"].runs_table.rowCount() == 1
    w.navigate("vision", animate=False)
    w.navigate("memory", animate=False)
    w.close()
