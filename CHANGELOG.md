# Changelog

## [0.10.0] — Monster Hunter: World, IA V0.2 : survie automatique (version de test)

### Ajouté
- Contrôle **clavier et souris** : touches physiques envoyées au jeu, réglables dans Paramètres →
  Touches (par défaut : commandes PC d'Iceborne en AZERTY). Rien n'est envoyé si le jeu n'est pas au
  premier plan ; touche **Fin** = arrêt immédiat depuis le jeu ; tout est relâché à chaque arrêt.
- **Survie automatique** : potion sous un seuil de vie réglable, antidote quand la jauge devient
  violette, avec vérification à l'écran (2 échecs → ce soin s'arrête et la raison est affichée).
- Lecture du **poison** et de l'**état de combat** (anneau blanc / jaune / rouge de la mini-carte) ;
  tranchant préparé (toujours affiché « incertain »).
- **Combos de l'épée et bouclier** jouables à la demande (essai à blanc ou envoi au jeu après 3 s).

### Modifié
- Couleurs et zone des jauges mesurées sur des captures du jeu (les réglages de la 0.9 auraient
  manqué la vie, plus pâle que prévu, et l'endurance, plus basse).

### Limites
- Non testé dans le jeu. Pas de déplacement, de recherche du monstre ni de combat automatique.

## [0.9.0] — Monster Hunter: World, V0.1 observation (version de test)

### Ajouté
- Nouveau jeu au lancement : Monster Hunter: World (PC, Steam). Détection de
  `MonsterHunterWorld.exe` et de la fenêtre « Monster Hunter ».
- Page « Chasse » (mode observation) : aperçu en direct, lecture de la vie et de l'endurance avec
  score de confiance et encadrés sur l'image, tableau honnête de ce qui est lu et de ce qui ne
  l'est pas encore (et de ce qu'il faut pour le construire).
- Base de connaissances sourcée : 14 armes, 71 grands monstres (35 d'Iceborne), fiche du Grand
  Jagras, coups de l'épée et bouclier, HUD, émouchets ; les points non vérifiés sont listés.
- Documentation : docs/mhw/ARCHITECTURE.md (architecture complète et plan V0.1 → V0.6),
  docs/mhw/RECHERCHE.md (sources, points à vérifier, captures demandées).

### Limites
- Observation uniquement : aucune touche n'est envoyée au jeu dans cette version.
- Non testé dans le jeu ; couleurs des jauges supposées.

## [0.8.0] — Règles du bot AFK Arena, mises à jour réparées (version de test)

### Modifié
- AFK Arena, campagne : le bot suit une liste de règles affichée dans l'application (Débuter →
  Débuter, Combat → Combat, VICTOIRE → Niveau suivant, DÉFAITE → Réessayer, fenêtre « Remarque » →
  Annuler, coffre / récompenses rapides ouverts → Fermer, montée de niveau → continuer, combat →
  allumer AUTO). Il ne s'arrête plus sur un écran inhabituel : il attend, touche « continuer »,
  puis « Retour ». Fin de chapitre sans « Niveau suivant » gérée.
- Défaites : réessaie sans limite par défaut (réglage « arrêter après N défaites de suite »).
- Arrêt si « Débuter » ne lance plus de combat (chapitre suivant verrouillé).
- Écrans inconnus enregistrés sur le PC (datasets/afk_arena/inconnus) pour être appris.
- Récompenses gratuites : revient seul à l'onglet Campagne au lieu de s'arrêter.

### Corrigé
- Mises à jour : AXIOM ne trouvait aucune version (les versions de test sont des « pré-versions »,
  ignorées par l'adresse utilisée). Vérification au démarrage activée, avec proposition
  d'installer ; l'installateur ferme AXIOM s'il est encore ouvert.


## [0.7.0] — AFK Arena (version de test)

### Ajouté
- AFK Arena, campagne automatique contre l'ordinateur : Débuter → Combat → combat en mode AUTO du
  jeu (activé s'il est éteint) → VICTOIRE → Niveau suivant. Nombre de paliers réglable ; après une
  défaite, « Réessayer » le nombre de fois choisi, puis arrêt.
- AFK Arena, récompenses gratuites du jour : coffre AFK, récompense rapide gratuite, e-mails
  (Tout récupérer), cœurs d'amitié (Envoyer et Recevoir).
- 22 boutons et écrans reconnus, découpés dans les vidéos de l'utilisateur (score 0,84–1,00 sur le
  bon écran, 0,75 au plus ailleurs). Vérifié sur 6 minutes de vidéo.
- Sécurité : aucun bouton n'est touché si une icône de diamant est dessus ou à côté (ex. « Utiliser
  50 diamants », « Acheter X1800 ») ; AXIOM touche « Fermer ».
- Recherche d'image plus rapide (image réduite de moitié pour les grands éléments).


## [0.6.0] — Choix du jeu (version de test)

### Ajouté
- Fenêtre de choix du jeu au lancement : **Clash Royale** ou **AFK Arena** (option « Ne plus
  demander » ; Paramètres → Changer de jeu, qui redémarre AXIOM ; `--game` en ligne de commande).
- Profil AFK Arena : détection de la fenêtre dans Google Play Jeux et capture. Aucune
  automatisation pour l'instant.
- Un modèle d'écrans par jeu.
- Page « Automatisation » (remplace Tâches) et statistiques des automatisations (exécutions,
  parties de farm terminées).

### Retiré (à la demande de l'utilisateur)
- Clash Royale : pages Deck et Stratégie, simulateur, tâches quotidiennes simulées, base de
  cartes, offre gratuite de la boutique. Il reste uniquement le farm de couronnes.


## [0.5.0] — Farm de couronnes (version de test)

### Ajouté
- Farm de couronnes par défaites volontaires (page Tâches, facultatif, désactivé tant que les
  actions dans le jeu réel ne sont pas autorisées) : AXIOM touche « Combat », ne joue aucune
  carte, attend l'écran de fin, touche « Rejouer », et revient au salon avec « OK » toutes les
  N parties (5 par défaut). Nombre de parties réglable.
- Reconnaissance automatique des boutons « Combat », « Rejouer » et « OK » (découpés dans des
  captures réelles ; scores 0,89–1,00 sur le bon écran, ≤ 0,58 ailleurs).
- Sécurités : 8 minutes maximum par partie sans écran de fin, nombre d'actions et durée totale
  limités, arrêt par Échap, mouvement de la souris ou « Arrêter ».

### Limites
- Chaque défaite coûte des trophées (environ −27) ; les couronnes viennent du bonus du jeu.
- Vérifié sur des captures et une vidéo, pas encore en conditions réelles sur votre PC.


## [0.4.0] — Reconnaissance automatique (version de test)

### Ajouté
- Reconnaissance intégrée des écrans (menu, deck, boutique, combat, victoire, coffres) entraînée
  sur des captures réelles ; précision mesurée en retirant chaque capture à son tour : 84 %.
  Vos propres captures étiquetées s'y ajoutent.
- Reconnaissance automatique du bouton Magasin, du bandeau « Affaires du jour », de la mention
  « Récupéré ! » et des prix en or / gemmes : plus rien à sélectionner à la main.
- Offre gratuite : AXIOM touche la première offre des Affaires du jour seulement si elle n'est ni
  récupérée ni payante, confirme avec le bouton vert s'il n'affiche aucun prix, et ne déclare la
  réussite que s'il voit « Récupéré ! ».
- Image analysée : éléments reconnus encadrés en direct.

### Retiré
- Sélection manuelle des cibles (remplacée par la reconnaissance automatique).


## [0.3.0] — Offre gratuite de la boutique (version de test)

### Ajouté
- Mode « actions dans le jeu réel », désactivé par défaut, activable après un avertissement
  (risque de sanction du compte) : AXIOM ouvre le Magasin, descend jusqu'à l'offre gratuite et
  la récupère.
- Cibles apprises par l'utilisateur (page Vision) : on fige l'image, on entoure le bouton, AXIOM
  le retrouve ensuite à n'importe quelle taille de fenêtre (correspondance multi-échelle).
- Mode test sans clic ; arrêt par Échap, par mouvement de la souris ou Ctrl+Maj+X ; limites
  d'actions et de durée ; aucune étape ne peut dépenser de gemmes ou d'argent.
- Cibles détectées encadrées en direct sur l'image analysée.


## [0.2.0] — Intelligence en simulation (version de test)

### Ajouté
- Base de connaissances locale de 66 cartes (coût, type, cibles, rôles) extensible par
  `cards_custom.json` ; les valeurs de simulation sont marquées APPROXIMATIVES.
- Analyse de deck par règles : coût moyen, cycle, archétype, conditions de victoire, forces,
  faiblesses, synergies. Le deck est choisi manuellement (page Deck).
- Moteur stratégique à base de règles et de scores, 6 styles, avec explication en français et
  niveau de confiance pour chaque décision ; observations séparées des estimations (élixir et
  cycle adverses).
- Simulateur de combat indépendant (deux voies, élixir, cycle, double/triple élixir,
  prolongation) et évaluation contre des bots de référence ; résultats enregistrés.
- Tâches quotidiennes : liste guidée pour le jeu réel ; exécution automatique uniquement dans
  un jeu simulé (reprises, délais, limite d'actions, budget d'or, confirmation, gemmes bloquées).
- Priorisation des améliorations de cartes.
- Reconnaissance des écrans apprise sur les captures étiquetées par l'utilisateur
  (k plus proches voisins, précision mesurée par validation croisée), branchée sur la
  machine à états.
- Statistiques de simulation : parties, victoires/défaites/nuls, durée, temps de décision,
  performance par carte.
- Mise à jour : téléchargement depuis GitHub Releases, vérification SHA-256, installation après
  confirmation.
- Base de données : migration v2 (simulations, historique des tâches).

### Modifié
- Les pages Deck, Stratégie et Tâches ne sont plus des maquettes.


## [0.1.0] — Fondation (version de test)

### Ajouté
- Architecture modulaire : Core (cycle de vie, configuration, événements, journaux, erreurs),
  Capture, Vision (modèle d'états), Memory (SQLite), Games (profils), Updater, Interface.
- Identité visuelle AXIOM : logo original (A géométrique à noyau hexagonal) en SVG, PNG
  transparents et ICO multirésolution, générés depuis une source unique.
- Animation de lancement sans bordure ; progression liée aux vraies étapes d'initialisation,
  gestion des échecs avec solution proposée et bouton « Réessayer » ; désactivable.
- Interface noire et violette, 9 pages (Accueil, Vision, Deck, Stratégie, Tâches, Statistiques,
  Mémoire, Journal, Paramètres) ; les modules futurs sont signalés comme non implémentés.
- Détection de Google Play Jeux et de la fenêtre Clash Royale (score multi-critères,
  choix manuel possible, outil de diagnostic copiable).
- Capture réelle : Windows Graphics Capture, PrintWindow, copie d'écran ; sélection automatique
  avec repli, rejet des images noires, reconnexion après fermeture, détection de
  minimisation, de redimensionnement et d'image figée ; compteur d'images reçues jeu en
  arrière-plan.
- Aperçu vidéo en direct, captures manuelles et collecte de dataset.
- Journal temps réel (9 niveaux, filtres, recherche, export) et fichiers journaux tournants.
- Base SQLite versionnée : sessions, sessions de capture, erreurs, captures enregistrées.
- Surveillance CPU/RAM/GPU, détection des blocages de l'interface, arrêt d'urgence
  (Ctrl+Maj+X), instance unique.
- Outils `--diagnose` et `--capture-test`.
- Scripts de build PyInstaller / Inno Setup, CI GitHub Actions (Linux + Windows).
- Publication automatique de `AXIOM-Setup.exe` et `AXIOM-Portable.zip` sur GitHub Releases,
  après tests de l'exécutable et de l'installateur sous Windows.
- Page de téléchargement minimale (GitHub Pages) : logo, version, bouton de téléchargement
  alimenté uniquement par les vraies versions publiées.
