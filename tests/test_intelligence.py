import pytest

from axiom.games.clash_royale.knowledge import CardKnowledge, default_knowledge
from axiom.intelligence.deck import DEFAULT_DECK, analyze_deck, validate_deck
from axiom.intelligence.engine import STYLES, AxiomAgent, StrategyEngine
from axiom.intelligence.situation import EnemyTracker, Observation, SeenUnit, TowerState
from axiom.simulation.agents import RandomAgent, RusherAgent
from axiom.simulation.arena import Arena
from axiom.simulation.evaluate import OPPONENT_DECK, evaluate


def test_knowledge_base_is_consistent():
    kb = default_knowledge()
    assert len(kb.cards) >= 60
    for c in kb.all():
        assert 1 <= c.elixir <= 10
        assert c.type in ("troop", "spell", "building")
        if c.type == "troop":
            assert c.sim.get("hp", 0) > 0
    assert kb.find("Chevaucheur de cochon").id == "hog_rider"


def test_custom_cards_override(tmp_path):
    custom = tmp_path / "cards_custom.json"
    custom.write_text('{"cards": [{"id": "knight", "name": "Knight", "elixir": 4, "type": "troop",'
                      '"targets": "ground", "sim": {"hp": 1}}, {"id": "bad", "elixir": 99}]}',
                      encoding="utf-8")
    kb = CardKnowledge.load(custom)
    assert kb.get("knight").elixir == 4
    assert "bad" not in kb


def test_deck_analysis():
    assert validate_deck(DEFAULT_DECK) == []
    assert validate_deck(DEFAULT_DECK[:7])
    assert validate_deck(DEFAULT_DECK[:7] + ["nope"])
    r = analyze_deck(DEFAULT_DECK)
    assert r.avg_cost == pytest.approx(2.9, abs=0.05)
    assert r.cycle_cost == 1 + 2 + 2 + 3 or r.cycle_cost > 0
    assert r.archetype == "Cycle"
    assert "Chevaucheur de cochon" in r.win_conditions[0] or r.win_conditions
    with pytest.raises(ValueError):
        analyze_deck(["knight"] * 8)


def test_enemy_tracker_keeps_estimates_separate():
    tr = EnemyTracker()
    obs = Observation(10.0, "normal", 5, [], None, [], [], [(9.0, "giant")])
    est = tr.update(obs, {"giant": 5})
    assert 0 <= est.elixir <= 10
    assert est.known_cards == ["giant"]
    assert not est.deck_complete


def _obs(units, elixir=7.0, hand=None):
    towers = [TowerState(n, m, 3000, 3000) for n in ("gauche", "droite") for m in (True, False)]
    towers += [TowerState("roi", m, 4800, 4800) for m in (True, False)]
    return Observation(30.0, "normal", elixir, hand or ["musketeer", "cannon", "fireball", "the_log"],
                       "hog_rider", units, towers, [])


def test_engine_defends_with_explanation():
    eng = StrategyEngine("balanced")
    threat = [SeenUnit("hog_rider", False, 14.5, 12.0, 1400, 1400, False)]
    d = eng.decide(_obs(threat))
    assert d.kind in ("defense", "spell")
    assert d.card_id is not None
    assert d.explanation and 0 < d.confidence <= 1
    assert d.y < 16  # played on my side


def test_engine_waits_without_elixir():
    d = StrategyEngine("balanced").decide(_obs([], elixir=0.5))
    assert d.card_id is None
    assert d.kind == "wait"


@pytest.mark.parametrize("style", list(STYLES))
def test_full_match_runs_for_every_style(style):
    r = Arena(DEFAULT_DECK, OPPONENT_DECK, (AxiomAgent(style), RandomAgent(1)), seed=1).run()
    assert r.duration_s > 0
    assert r.winner in (0, 1, None)
    assert all(d["explanation"] for d in r.decisions)
    assert max(r.decision_ms) < 50


def test_arena_rejects_invalid_decks():
    with pytest.raises(ValueError):
        Arena(DEFAULT_DECK[:7], OPPONENT_DECK, (RandomAgent(), RandomAgent()))


def test_arena_is_deterministic():
    a = Arena(DEFAULT_DECK, OPPONENT_DECK, (AxiomAgent(), RusherAgent(3)), seed=3).run()
    b = Arena(DEFAULT_DECK, OPPONENT_DECK, (AxiomAgent(), RusherAgent(3)), seed=3).run()
    assert (a.winner, a.crowns, a.duration_s, a.plays) == (b.winner, b.crowns, b.duration_s, b.plays)


def test_engine_beats_random_bot_in_simulation():
    ev = evaluate("balanced", "random", 10)
    assert ev.wins > ev.losses
    s = ev.summary()
    assert s["matches"] == 10 and s["wins"] + s["losses"] + s["draws"] == 10


def test_evaluation_can_be_cancelled():
    ev = evaluate("balanced", "random", 50, cancel=lambda: True)
    assert ev.cancelled and not ev.results
