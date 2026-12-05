"""Honest status of every piece of information the hunting AI will need.

`IMPLEMENTED` = read from the screen in this version; `PREPARED` = read but always
shown as uncertain and never used for decisions; `PLANNED` = not read yet, with
what is missing to build it. The page shows this table as-is.
"""

from __future__ import annotations

from dataclasses import dataclass

IMPLEMENTED, PREPARED, PLANNED = "lu", "préparé (incertain)", "pas encore"


@dataclass(frozen=True)
class InfoItem:
    key: str
    label: str
    status: str
    method: str
    needs: str


INFO_ITEMS: tuple[InfoItem, ...] = (
    InfoItem("health", "Vie", IMPLEMENTED, "couleur + forme de la jauge (mesurée sur capture publique)",
             "vos captures pour confirmer"),
    InfoItem("stamina", "Endurance", IMPLEMENTED, "couleur + forme de la jauge (mesurée sur capture publique)",
             "vos captures pour confirmer"),
    InfoItem("ailment", "Empoisonné", IMPLEMENTED, "jauge de vie violette, sur la ligne de la vie (documenté)",
             "une capture empoisonné : couleur supposée"),
    InfoItem("combat", "Repéré / combat / ciblé", IMPLEMENTED,
             "anneau coloré autour de la mini-carte (blanc, jaune, rouge)",
             "le jaune n'a été vu sur aucune capture"),
    InfoItem("sharpness", "Tranchant", PREPARED, "couleur de la petite jauge sous l'endurance",
             "vos captures (arme de mêlée) pour confirmer la position"),
    InfoItem("time", "Temps de quête", PLANNED, "angle des aiguilles bleue et rouge du cadran",
             "captures du cadran (début, milieu, fin de quête)"),
    InfoItem("quest", "Quête et objectifs", PLANNED, "lecture de texte (OCR local) au départ",
             "captures du tableau de quête et du chargement"),
    InfoItem("monster", "Monstre", PLANNED, "icône de la mini-carte / nom de quête",
             "captures de la mini-carte et des icônes"),
    InfoItem("weapon", "Arme", PLANNED, "icône d'arme du HUD",
             "captures du HUD avec chaque arme utilisée"),
    InfoItem("map", "Carte et zone", PLANNED, "mini-carte (numéro de zone)",
             "captures de la mini-carte dans plusieurs zones"),
    InfoItem("items", "Objets (potions…)", PLANNED, "barre d'objets en bas à droite",
             "captures de la barre d'objets ; en attendant : raccourcis 1-8"),
    InfoItem("quest_end", "Fin / échec de quête", PLANNED, "bandeaux de fin de quête",
             "captures des écrans de fin et d'échec"),
)
