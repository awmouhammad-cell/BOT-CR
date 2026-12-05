# IA de chasse pour Monster Hunter: World — architecture

État : **V0.2 (lecture de l'écran + survie automatique, clavier et souris)**. Ce document décrit l'architecture complète visée et dit,
module par module, ce qui existe vraiment.

## Principes

- **Local, gratuit, sans triche** : l'IA lit l'image de la fenêtre (comme un écran) et envoie des
  entrées comme une manette ou un clavier. Elle ne lit pas et ne modifie pas la mémoire du jeu,
  n'injecte rien et ne contourne aucune protection. Solo, hors ligne.
- **Hybride, pas d'apprentissage par renforcement de zéro** : vision classique (couleurs, formes,
  modèles d'images, lecture de texte locale), machine à états et arbre de comportement, base de
  connaissances sourcée, apprentissage léger (statistiques, bandits).
- **Jamais de valeur inventée** : chaque lecture porte un score de confiance ; sous le seuil, la
  valeur est affichée comme incertaine et ne déclenche aucune décision.
- **Arrêt d'urgence** (Ctrl+Maj+X) : relâche toutes les touches simulées et arrête tout.

## Modules

```
 capture (fenêtre du jeu, Windows Graphics Capture)            [existe, commun à AXIOM]
    │ image BGR 1920×1080
    ▼
 perception ──────────────► modèle du monde ──────────► décision (arbre de comportement)
  hud.py   vie, endurance   (WorldState : dernières       │  sécurité > survie > objectif
  clock    temps (V0.2)      valeurs + confiance +         │
  minimap  zone, œil (V0.3)  âge de chaque info)           ├─► survie   (soins, antidote, aiguiser)
  monster  présence (V0.4)                                  ├─► navigation (mini-carte, émouchets)
  quest    OCR (V0.5)                                       ├─► combat → module d'arme (SnS d'abord)
    ▲                                                       │
    │ connaissances (knowledge/*.json, sourcées)            ▼
    └──────────────────────────────────────────── contrôle (manette virtuelle ou clavier)
                                                     release_all() à chaque arrêt
 apprentissage : journal de chasse (SQLite) → réglages (seuils, distances) → validation / retour arrière
```

Communication : la page Chasse reçoit les images de la capture (10 lectures/s max), la
perception produit un `WorldState`, la décision lit uniquement le `WorldState` (jamais l'image),
le contrôle exécute des actions courtes et annulables. Les évènements (début de chasse, soin,
erreur…) passent par le bus d'évènements d'AXIOM et sont enregistrés en base.

| Module | Fichier(s) | État |
|---|---|---|
| Profil du jeu, détection Steam | `axiom/games/mhw/profile.py`, `hosts.py` | **fait** (titre de fenêtre exact non vérifié) |
| Connaissances sourcées | `axiom/games/mhw/knowledge/` | **fait** : 14 armes, 71 grands monstres, Grand Jagras détaillé, épée et bouclier (entrées manette), HUD, émouchets |
| Vie et endurance | `perception/hud.py` | **fait** : couleurs mesurées sur captures publiques, à confirmer sur les vôtres |
| Poison (jauge de vie violette, sur la ligne de la vie) | `perception/hud.py` | **fait**, couleur supposée |
| Repéré / combat / ciblé (anneau de la mini-carte) | `perception/minimap.py` | **fait** : rouge et blanc validés sur captures publiques ; jaune supposé |
| Tranchant (7 couleurs) | `perception/sharpness.py` | préparé, toujours « incertain », non utilisé pour décider |
| Modèle du monde | `world.py` | **fait** |
| Tableau honnête des lectures | `perception/status.py`, page Chasse | **fait** |
| Contrôle clavier + souris (touches physiques, réglables, relâchement de tout, touche Fin) | `control/` | **fait** |
| Survie (potion sous seuil, antidote, vérification à l'écran, abandon après 2 échecs) | `survival.py`, `brain.py` | **fait** |
| Combos épée et bouclier (à la demande) | `combat/sword_and_shield.py` | **fait**, délais non mesurés |
| Temps de quête (aiguilles du cadran) | — | captures nécessaires |
| Objets (barre d'objets) | — | captures nécessaires ; en attendant raccourcis 1-8 |
| Aiguiser hors danger | — | après confirmation du tranchant |
| Navigation (mini-carte, carte, émouchets, traces, graphe de points, détection de blocage) | — | V0.3 |
| Combat épée et bouclier (approche, garde, esquive, combos sourcés) | — | V0.4 |
| Chasse complète du Grand Jagras | — | V0.5 |
| Apprentissage (bandit sur seuils et distances, validation et retour arrière) | — | V0.6 |
| Autres armes (épée longue, grande épée, morpho-hache, fusarbalète léger) | — | plus tard, signalées « non prises en charge » |
| Griffe agrippante, environnement, rang maître | — | plus tard |

## Méthodes de reconnaissance retenues (réalistes sur Ryzen 5 5500 / RTX 3050)

- **Jauges** : segmentation de couleur HSV dans la zone du HUD + forme (barre fine ancrée à gauche).
  Coût mesuré : environ 1 ms par lecture en 1080p (test automatique < 50 ms).
- **Cadran du temps** : position angulaire des aiguilles bleue et rouge (couleur + angle autour
  du centre). L'échec arrive quand l'aiguille bleue atteint la rouge (documenté).
- **Icônes** (arme, objets, œil de la mini-carte) : correspondance de modèles d'images découpés
  dans *vos* captures, comme pour AFK Arena.
- **Texte** (quête, objectifs) : lecture de texte locale, une fois par quête seulement.
- **Monstre** : en V0.4, d'abord indices du HUD (œil de la mini-carte, jauge de combat), puis
  éventuellement un petit détecteur entraîné sur vos vidéos.

## Contrôle (V0.2)

**Clavier et souris uniquement**, comme demandé. Les touches par défaut sont les commandes PC
d'Iceborne (Shacknews, « Type 1 ») écrites pour un clavier AZERTY ; chacune se change dans
Paramètres → Touches en appuyant sur la touche voulue. AXIOM enregistre la **touche physique**
(scan code) et l'envoie par `SendInput`, donc la disposition du clavier ne compte pas. Toute action
est une pression courte à durée bornée ; `release_all()` est appelé à l'arrêt, à l'arrêt d'urgence
(Ctrl+Maj+X dans AXIOM, **Fin** depuis le jeu), quand le jeu perd le premier plan et en cas d'erreur.
Rien n'est envoyé si le jeu n'est pas au premier plan.

## Apprentissage prévu (V0.6)

Chaque chasse est enregistrée (durée, dégâts subis estimés par la jauge, soins, échec/réussite).
Des paramètres bornés (seuil de soin, distance de recul, nombre de coups avant esquive) sont réglés
par un bandit (Thompson). Une nouvelle valeur n'est gardée que si elle fait mieux sur plusieurs
chasses ; sinon retour à la précédente. Tout est stocké sur le PC (SQLite).

## Tests

- Automatiques (`tests/test_mhw.py`) : cohérence des connaissances, lecture des jauges sur des
  images 1080p synthétiques (longueur, absence, barre déplacée, référence persistée, vitesse),
  construction de la page Chasse.
- **Sur votre PC** : voir docs/TESTS-PC.md, section V0.9.

## Limites actuelles (V0.2)

- Aucun test dans le vrai jeu : je n'y ai pas accès. Les couleurs et positions viennent de captures
  publiques (basse résolution), pas des vôtres.
- Les objets sont utilisés par vos raccourcis clavier (1-8) : l'IA ne lit pas encore la barre d'objets
  et ne sait pas combien de potions il vous reste (elle s'en aperçoit quand la vie ne remonte pas).
- Le pourcentage est relatif à la plus longue jauge vue, pas une valeur exacte de points de vie.
  La jauge de vie change de taille entre hors combat et combat (documenté) : à vérifier sur
  captures ; si c'est le cas, il faudra deux références.
- L'IA ne se déplace pas, ne cherche pas le monstre et ne combat pas seule (elle ne voit pas encore le
  monstre). Les combos de l'épée et bouclier se jouent à la demande, pour régler les délais.
