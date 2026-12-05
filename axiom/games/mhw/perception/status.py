"""Honest status of every piece of information the hunting AI will need.

`IMPLEMENTED` = read from the screen in this version; `PLANNED` = not read yet,
with what is missing to build it. The page shows this table as-is.
"""

from __future__ import annotations

from dataclasses import dataclass

IMPLEMENTED, PLANNED = "lu", "pas encore"


@dataclass(frozen=True)
class InfoItem:
    key: str
    label: str
    status: str
    method: str
    needs: str


INFO_ITEMS: tuple[InfoItem, ...] = (
    InfoItem("health", "Vie", IMPLEMENTED, "couleur + forme de la jauge (HSV)",
             "captures pour confirmer la couleur exacte"),
    InfoItem("stamina", "Endurance", IMPLEMENTED, "couleur + forme de la jauge (HSV)",
             "captures pour confirmer la couleur exacte"),
    InfoItem("time", "Temps de quête", PLANNED, "angle des aiguilles bleue et rouge du cadran",
             "captures du cadran (début, milieu, fin de quête)"),
    InfoItem("sharpness", "Tranchant", PLANNED, "couleur de la petite barre sous l'endurance",
             "captures à chaque couleur de tranchant"),
    InfoItem("ailment", "Altération (poison…)", PLANNED, "jauge de vie violette (documenté)",
             "capture empoisonné"),
    InfoItem("quest", "Quête et objectifs", PLANNED, "lecture de texte (OCR local) au départ",
             "captures du tableau de quête et du chargement"),
    InfoItem("monster", "Monstre", PLANNED, "icône de la mini-carte / nom de quête",
             "captures de la mini-carte et des icônes"),
    InfoItem("weapon", "Arme", PLANNED, "icône d'arme du HUD",
             "captures du HUD avec chaque arme utilisée"),
    InfoItem("map", "Carte et zone", PLANNED, "mini-carte (numéro de zone)",
             "captures de la mini-carte dans plusieurs zones"),
    InfoItem("items", "Objets (potions…)", PLANNED, "barre d'objets en bas à droite",
             "captures de la barre d'objets"),
    InfoItem("combat", "En combat / repéré", PLANNED, "couleur de l'œil sur la mini-carte (documenté)",
             "captures des 4 états de l'œil"),
    InfoItem("quest_end", "Fin / échec de quête", PLANNED, "bandeaux de fin de quête",
             "captures des écrans de fin et d'échec"),
)
