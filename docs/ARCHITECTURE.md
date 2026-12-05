# Architecture d'AXIOM

```
axiom/
├── app.py                 point d'entrée : CLI, démarrage, arrêt propre
├── core/                  AXIOM Core
│   ├── config.py          configuration typée (JSON), validation, valeurs par défaut
│   ├── context.py         AppContext partagé par tous les modules
│   ├── events.py          bus d'événements thread-safe (capture.*, config.*)
│   ├── logging.py         niveaux INFO/SUCCESS/WARNING/ERROR/DEBUG/VISION/STRATEGY/TASK/MEMORY
│   ├── startup.py         étapes réelles d'initialisation (affichées par l'animation)
│   ├── sysmon.py          CPU / RAM / GPU (NVML)
│   └── paths.py           emplacements Windows (%APPDATA%, %LOCALAPPDATA%), mode portable
├── capture/               capture de fenêtres
│   ├── win32.py           appels Win32 en lecture seule (ctypes)
│   ├── windows.py         énumération fenêtres/processus (abstraction testable)
│   ├── detector.py        détection Google Play Jeux + fenêtre du jeu
│   ├── backends.py        WGC, PrintWindow, copie d'écran, source de test
│   └── manager.py         worker : recherche, repli, reconnexion, image figée, statistiques
├── games/                 profils de jeu (un sous-paquet par jeu), choisi au lancement
│   ├── hosts.py           Google Play Jeux
│   ├── clash_royale/      profil, farm de couronnes, boutons et modèle d'écrans intégrés
│   └── afk_arena/         profil (détection de la fenêtre)
├── actions/               clics Win32, recherche de modèles d'image, base des routines
├── vision/                modèle d'écrans (k plus proches voisins, un par jeu), états
├── memory/                SQLite + migrations
├── updater/               vérification et téléchargement vérifié des mises à jour
├── tools/                 diagnostics en ligne de commande
└── ui/                    PySide6 : thème, logo, composants, animation, pages
```

## Flux de données

1. `CaptureManager` (thread dédié) trouve la fenêtre via `GameDetector`, ouvre la meilleure
   méthode de capture et dépose **uniquement la dernière image** dans un `FrameSlot`
   (aucune accumulation en mémoire).
2. L'interface lit l'image toutes les 16 ms si elle a changé et l'envoie seulement à la page
   visible ; l'état est lu 4 fois par seconde. L'interface ne bloque jamais sur la capture.
3. Les événements (`capture.state`, `capture.window_closed`, `capture.frozen`, …) passent par
   l'`EventBus` ; les journaux par le `LogBuffer` (UI), un fichier tournant et SQLite
   (avertissements/erreurs).
4. À partir de V0.2, un worker d'analyse consommera le `FrameSlot` à la fréquence d'analyse
   configurée et alimentera la `GameStateMachine`.

## Ajouter un jeu

Créer `axiom/games/<jeu>/profile.py` avec un `GameProfile` (plateforme hôte, mots-clés de
titre, automatisations) et l'enregistrer dans `games/registry.py` : il apparaît dans la fenêtre
de choix du jeu. Ses routines héritent de `actions.runner.Runner`.

## Mémoire, règles, inférence, apprentissage

| Terme | Signification dans AXIOM | Statut |
|---|---|---|
| Mémoire | enregistrement d'historique et de captures | V0.1 ✓ |
| Règles | routines d'automatisation écrites à la main | V0.5 |
| Inférence | exécution d'un modèle déjà entraîné | V0.2 |
| Entraînement | ajustement d'un modèle sur un dataset annoté | V0.7 |
| Apprentissage réel | amélioration mesurée sur des données de validation | V0.7+ |
