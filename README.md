<p align="center"><img src="assets/logos/axiom-256.png" width="128" alt="AXIOM"></p>

<h1 align="center">AXIOM</h1>
<p align="center"><b>Observe. Think. Adapt.</b></p>

AXIOM est un logiciel Windows local qui observe la fenêtre d'un jeu (**Google Play Jeux pour
PC** ou **Steam**), reconnaît ses écrans et ses boutons, et peut exécuter des routines simples sur
autorisation. Au lancement, on choisit le jeu : **Clash Royale**, **AFK Arena** ou
**Monster Hunter: World**.

> **État actuel : V0.10 (version de test).**
> - Clash Royale : farm de couronnes par défaites volontaires (Combat → aucune carte jouée →
>   Rejouer, retour au salon toutes les N parties). Désactivé tant que vous ne l'autorisez pas.
> - AFK Arena : campagne automatique contre l'ordinateur (mode AUTO du jeu) et récompenses
>   gratuites du jour (coffre AFK, récompense rapide gratuite, e-mails, cœurs d'amitié).
> - Monster Hunter: World : IA de chasse en construction — lecture de la vie, de l'endurance, du
>   poison et de l'état de combat ; **survie automatique** (potion, antidote) au clavier et à la
>   souris, touches réglables ; combos de l'épée et bouclier à la demande. Pas encore de
>   déplacement ni de combat automatique. Voir
>   [docs/mhw/ARCHITECTURE.md](docs/mhw/ARCHITECTURE.md).
>
> Voir [CHANGELOG.md](CHANGELOG.md) et [docs/ROADMAP.md](docs/ROADMAP.md).

## Principes

- 100 % local, gratuit, sans compte ni service d'IA externe.
- Pas d'injection, pas de lecture/écriture mémoire, pas de contournement de protection : AXIOM
  voit l'image de la fenêtre et envoie des clics de souris, comme une personne.
- Actions dans le jeu réel désactivées par défaut ; jamais d'achat ni de dépense de gemmes.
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
| Reconnaissance d'écrans | k plus proches voisins sur vignettes + histogrammes (NumPy/OpenCV) | Apprend avec quelques captures, précision mesurée, aucune dépendance lourde |
| Stratégie | Règles et scores (Python pur) | Décisions explicables, < 1 ms |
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
