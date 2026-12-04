# Configuration

La configuration utilisateur est créée automatiquement au premier lancement dans
`%APPDATA%\AXIOM\config.json` (voir `axiom/core/config.py` pour toutes les clés et valeurs
par défaut). Les valeurs invalides sont corrigées automatiquement ; un fichier illisible est
conservé sous `config.json.corrupt-<horodatage>`.
