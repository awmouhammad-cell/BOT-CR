<p align="center"><img src="assets/logos/axiom-256.png" width="128" alt="AXIOM"></p>

<h1 align="center">AXIOM</h1>
<p align="center"><b>Observe. Think. Adapt.</b></p>

AXIOM est un logiciel Windows local d'analyse de jeux vidéo : il observe la fenêtre du jeu,
reconnaîtra progressivement ce qui s'y passe, mémorisera ses observations et proposera des
décisions expliquées. Premier jeu pris en charge : **Clash Royale sur Google Play Jeux pour PC**.
L'architecture est modulaire (profils de jeu) pour accueillir d'autres jeux plus tard.

> **État actuel : V0.1 (fondation).** AXIOM capture et affiche le jeu en direct, mais ne
> reconnaît encore rien dans l'image et ne prend aucune décision. Il n'envoie **aucune action**
> au jeu. Voir [CHANGELOG.md](CHANGELOG.md) et [docs/ROADMAP.md](docs/ROADMAP.md).

## Principes

- 100 % local, gratuit, sans compte ni service d'IA externe.
- Observation seule dans le jeu réel : pas d'injection, pas de lecture/écriture mémoire,
  pas de contournement de protection. Les actions autonomes seront testées uniquement dans un
  simulateur indépendant (V0.6).
- Aucune donnée inventée : ce qui n'est pas implémenté est affiché comme tel.

## Télécharger et installer

👉 **https://awmouhammad-cell.github.io/BOT-CR/** — ou directement sur
[GitHub Releases](https://github.com/awmouhammad-cell/BOT-CR/releases).

1. Téléchargez **AXIOM-Setup.exe** et lancez-le (Windows 10/11 64 bits, rien d'autre à installer).
2. Si Windows SmartScreen s'affiche (l'exécutable n'est pas signé) :
   **Informations complémentaires → Exécuter quand même**.
3. Lancez AXIOM depuis le raccourci du bureau ou le menu Démarrer.

Variante sans installation : **AXIOM-Portable.zip** → décompresser → `AXIOM.exe`.

Les versions actuelles sont des **versions de test** : chaque fichier est compilé et testé
automatiquement sous Windows avant publication (démarrage, installation, désinstallation),
mais l'ensemble n'est pas encore validé avec le jeu. Protocole : [docs/TESTS-PC.md](docs/TESTS-PC.md).

## Lancer depuis le code source (développeurs)

```powershell
git clone https://github.com/awmouhammad-cell/BOT-CR.git
cd BOT-CR
powershell -ExecutionPolicy Bypass -File scripts\run_dev.ps1
```

Options de `AXIOM.exe` / `main.py` : `--no-splash`, `--debug`, `--test-source`, `--diagnose`,
`--capture-test [s]`, `--home <dossier>`.

## Technologies

| Besoin | Choix | Pourquoi |
|---|---|---|
| Interface | PySide6 (Qt 6) | Natif, rapide, licence LGPL |
| Capture | Windows Graphics Capture via `windows-capture` (MIT), PrintWindow et copie d'écran en ctypes | WGC capture les fenêtres masquées ; deux replis sans dépendance |
| Images | OpenCV, NumPy | Standard, rapide |
| Mémoire | SQLite (migrations versionnées) | Intégré à Python, fiable |
| Système | psutil, NVML (`nvidia-ml-py`) | CPU/RAM, GPU NVIDIA |
| Vision (V0.2+) | YOLO → ONNX Runtime | Entraînement PyTorch, inférence légère GPU/CPU |
| Distribution | PyInstaller (dossier), Inno Setup | Démarrage rapide, installateur standard |

## Données utilisateur

- Configuration : `%APPDATA%\AXIOM\config.json`
- Données, base SQLite, journaux, captures : `%LOCALAPPDATA%\AXIOM\`
- Mode portable : fichier `portable.txt` à côté de `AXIOM.exe` (données dans `axiom_data\`).

Ces dossiers ne sont jamais supprimés par une mise à jour ou une désinstallation.

## Développement

```powershell
.\.venv\Scripts\python.exe -m pytest -v          # tests
python scripts\generate_assets.py                  # logos SVG/PNG/ICO
powershell -File scripts\build.ps1 [-Installer]    # AXIOM.exe, version portable, installateur
git tag v0.1.0 && git push origin v0.1.0           # CI : build + tests + publication sur Releases
```

Structure : voir [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
