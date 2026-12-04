"""Deck analysis from the local card knowledge base.

Everything here is derived from card facts (cost, type, targets) and the
roles declared in ``cards.json``. It is rule-based analysis, not a learned
model and not a measure of in-game performance.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..core.config import DEFAULT_DECK as _CFG_DECK
from ..games.clash_royale.knowledge import CardInfo, CardKnowledge, default_knowledge

DEFAULT_DECK = list(_CFG_DECK)


ARCHETYPES = [
    # (name, test, description)
    ("Siège", lambda r: r["siege"] >= 1, "Une carte de siège (X-Bow, Mortier) attaque depuis votre côté."),
    ("Beatdown", lambda r: r["tank"] >= 1 and r["avg"] >= 3.5,
     "Un tank lourd soutenu par des troupes derrière : poussées massives, souvent en double élixir."),
    ("Bait", lambda r: r["bait"] >= 2, "Plusieurs cartes qui attirent les mêmes sorts adverses."),
    ("Cycle", lambda r: r["avg"] <= 3.2, "Deck bon marché : on revient vite sur sa condition de victoire."),
    ("Contrôle", lambda r: r["spells"] >= 3 or r["building_defense"] >= 1,
     "Défense solide et contre-attaques ; gagne par usure."),
]


@dataclass
class DeckReport:
    cards: list[CardInfo]
    avg_cost: float
    cycle_cost: int                      # 4 cheapest cards: cost to return to a card
    archetype: str
    archetype_note: str
    win_conditions: list[str]
    counts: dict[str, int]
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    synergies: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_deck(ids: list[str], kb: CardKnowledge | None = None) -> list[str]:
    """Return a list of problems (empty if the deck is usable)."""
    kb = kb or default_knowledge()
    errors = []
    if len(ids) != 8:
        errors.append(f"Un deck contient 8 cartes (actuellement {len(ids)}).")
    if len(set(ids)) != len(ids):
        errors.append("Une carte est présente plusieurs fois.")
    errors += [f"Carte inconnue : {c}" for c in ids if c not in kb]
    return errors


def analyze_deck(ids: list[str], kb: CardKnowledge | None = None) -> DeckReport:
    kb = kb or default_knowledge()
    problems = validate_deck(ids, kb)
    if problems:
        raise ValueError(" ".join(problems))
    cards = [kb.get(c) for c in ids]

    def n(role: str) -> int:
        return sum(1 for c in cards if c.has(role))

    costs = sorted(c.elixir for c in cards)
    avg = round(sum(costs) / 8, 1)
    counts = {
        "troops": sum(c.type == "troop" for c in cards),
        "spells": sum(c.type == "spell" for c in cards),
        "buildings": sum(c.type == "building" for c in cards),
        "anti_air": sum(c.hits_air and c.type != "spell" for c in cards),
        "splash": n("splash"),
        "tank": n("tank"),
        "tank_killer": n("tank_killer"),
        "win_condition": n("win_condition"),
        "building_defense": n("building_defense"),
        "bait": n("bait"),
        "siege": n("siege"),
        "cycle": n("cycle"),
        "small_spell": n("spell_small"),
        "big_spell": n("spell_big") + n("spell_medium"),
        "avg": avg,
    }
    arch, note = "Hybride", "Pas d'archétype dominant d'après les rôles des cartes."
    for name, test, desc in ARCHETYPES:
        if test(counts):
            arch, note = name, desc
            break

    rep = DeckReport(cards, avg, sum(costs[:4]), arch, note,
                     [c.label for c in cards if c.has("win_condition")],
                     {k: v for k, v in counts.items() if k != "avg"})

    # strengths / weaknesses (rules on roles and counts)
    if counts["anti_air"] >= 3:
        rep.strengths.append(f"Bonne défense aérienne ({counts['anti_air']} troupes/bâtiments touchent les airs).")
    elif counts["anti_air"] <= 1:
        rep.weaknesses.append(f"Défense aérienne faible ({counts['anti_air']} carte hors sorts) : "
                              "vulnérable aux Ballons, Molosses de lave, dragons.")
    if counts["splash"] >= 2:
        rep.strengths.append("Plusieurs dégâts de zone contre les essaims.")
    elif counts["splash"] == 0 and counts["small_spell"] == 0:
        rep.weaknesses.append("Aucun dégât de zone ni petit sort : les essaims (Gang de gobelins, "
                              "Armée de squelettes) seront difficiles à gérer.")
    if counts["tank_killer"] >= 1 or counts["building_defense"] >= 1:
        rep.strengths.append("Réponse aux tanks présente (destructeur de tank ou bâtiment défensif).")
    else:
        rep.weaknesses.append("Pas de destructeur de tank ni de bâtiment défensif : "
                              "les Golems, P.E.K.K.A et Géants poseront problème.")
    if counts["win_condition"] == 0:
        rep.weaknesses.append("Aucune condition de victoire déclarée : difficile de prendre des tours.")
    if counts["spells"] == 0:
        rep.weaknesses.append("Aucun sort : impossible de finir une tour ou de punir un regroupement.")
    if counts["small_spell"] >= 1 and counts["big_spell"] >= 1:
        rep.strengths.append("Un petit sort et un sort moyen/lourd : bonne couverture.")
    if avg <= 3.2:
        rep.strengths.append(f"Coût moyen bas ({avg}) : cycle rapide.")
    elif avg >= 4.3:
        rep.weaknesses.append(f"Coût moyen élevé ({avg}) : début de partie lent, risque de manquer d'élixir.")

    # synergies (pairs of roles)
    ids_set = set(ids)
    wc = [c for c in cards if c.has("win_condition")]
    support = [c for c in cards if c.has("support") or c.has("splash")]
    if any(c.has("tank") for c in wc) and support:
        rep.synergies.append(f"{wc[0].label} devant, {support[0].label} derrière : poussée tank + soutien.")
    if "hog_rider" in ids_set and ("ice_spirit" in ids_set or "the_log" in ids_set):
        rep.synergies.append("Chevaucheur de cochon + carte bon marché : pression rapide en cycle.")
    if counts["bait"] >= 2:
        names = ", ".join(c.label for c in cards if c.has("bait"))
        rep.synergies.append(f"Cartes « appât » ({names}) : elles épuisent les petits sorts adverses.")
    if counts["building_defense"] and counts["win_condition"]:
        rep.synergies.append("Bâtiment défensif + condition de victoire : défendre puis contre-attaquer.")

    if counts["win_condition"] >= 3:
        rep.warnings.append("Beaucoup de conditions de victoire : peu de place pour la défense.")
    return rep
