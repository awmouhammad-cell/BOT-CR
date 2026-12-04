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
├── games/                 profils de jeu (un sous-paquet par jeu)
│   └── clash_royale/
├── vision/                états du jeu + machine à états à hystérésis ; sauvegarde d'images
├── memory/                SQLite + migrations
├── intelligence/          (V0.4) moteur stratégique
├── tasks/                 (V0.5) tâches quotidiennes
├── simulation/            (V0.6) simulateur indépendant
├── updater/               vérification GitHub Releases (téléchargement en V0.8)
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
titre) et l'enregistrer dans `games/registry.py`. Les modules de reconnaissance et de
stratégie spécifiques seront rattachés au profil.

## Mémoire, règles, inférence, apprentissage

| Terme | Signification dans AXIOM | Statut |
|---|---|---|
| Mémoire | enregistrement d'historique et de captures | V0.1 ✓ |
| Règles stratégiques | décisions par règles/scores écrits à la main | V0.4 |
| Inférence | exécution d'un modèle déjà entraîné | V0.2 |
| Entraînement | ajustement d'un modèle sur un dataset annoté | V0.7 |
| Apprentissage réel | amélioration mesurée sur des données de validation | V0.7+ |
