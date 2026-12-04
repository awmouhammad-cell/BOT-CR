# Datasets

Les captures collectées depuis la page **Vision → Enregistrer pour le dataset** sont stockées
localement dans `%LOCALAPPDATA%\AXIOM\datasets\<jeu>\raw\` et référencées dans la base SQLite
(table `dataset_captures`). Elles ne sont **jamais** versionnées ni envoyées en ligne
(`.gitignore`).

Prévu (V0.2–V0.7) : annotation, séparation entraînement/validation, export au format YOLO.
