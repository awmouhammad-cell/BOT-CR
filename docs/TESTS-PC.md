# Protocole de test V0.1 sur votre PC

Ces tests ne peuvent être faits que sur Windows avec Google Play Jeux. Pour chaque test, notez
le résultat et transmettez les éléments demandés dans « À me transmettre ».

## 0. Installation (une fois)

1. Ouvrez https://awmouhammad-cell.github.io/BOT-CR/ et cliquez sur **Télécharger pour Windows**.
2. Lancez **AXIOM-Setup.exe**. Si SmartScreen s'affiche : **Informations complémentaires →
   Exécuter quand même**.
3. Lancez AXIOM depuis le raccourci du bureau.

Pour les commandes ci-dessous, ouvrez PowerShell dans le dossier d'installation
(par défaut `C:\Program Files\AXIOM`) et remplacez `.\.venv\Scripts\python.exe main.py`
par `.\AXIOM.exe`. Les rapports s'enregistrent dans `%LOCALAPPDATA%\AXIOM\diagnostics`.

## 1. Animation et interface (sans le jeu)

```powershell
.\.venv\Scripts\python.exe main.py --test-source
```

- L'animation : le logo s'assemble, « AXIOM » puis le slogan apparaissent, la barre suit les
  étapes et la fenêtre principale apparaît en fondu (2 à 4 s au total).
- Accueil → **Démarrer** : une image synthétique animée avec le badge
  « SOURCE DE TEST — pas le jeu ».
- Parcourez les 9 pages (Ctrl+1 … Ctrl+9).

## 2. Détection de Google Play Jeux et Clash Royale

Lancez Clash Royale dans Google Play Jeux, puis :

```powershell
.\.venv\Scripts\python.exe main.py --diagnose
```

Attendu : « Google Play Jeux détecté ; fenêtre du jeu : "Clash Royale" … ».
**À me transmettre :** le contenu du fichier `diagnostic-fenetres.txt` indiqué à la fin
(il liste les processus et fenêtres : c'est ce qui permet d'ajuster la détection).

## 3. Mesure des méthodes de capture (premier plan et arrière-plan)

```powershell
.\.venv\Scripts\python.exe main.py --capture-test 10
```

Pour chaque méthode (wgc, printwindow, screen), le test attend 3 s puis capture 10 s :
**pendant ce temps, faites Alt+Tab vers une autre fenêtre qui recouvre le jeu, sans le
minimiser.** Le verdict indique si la méthode fonctionne en arrière-plan.
**À me transmettre :** `test-capture.txt` et, si possible, les images `*-premiere.png` /
`*-derniere.png` du même dossier.

## 4. Capture en direct dans AXIOM

```powershell
.\.venv\Scripts\python.exe main.py
```

1. Accueil → **Démarrer**. Attendu : le jeu s'affiche en direct, « Méthode de capture » et
   « Résolution réelle » sont renseignées, le FPS de capture est proche de 30.
2. **Alt+Tab** vers une autre fenêtre placée au-dessus du jeu, puis revenez sur AXIOM :
   « Jeu au premier plan : Non (arrière-plan) » et le compteur « Images en arrière-plan »
   augmente si l'image continue à bouger.
3. **Minimisez** le jeu : l'état indique « Fenêtre minimisée — capture impossible »
   (limitation de Windows). Restaurez-le : la capture reprend seule.
4. **Redimensionnez** le jeu : la résolution se met à jour (voir le Journal).
5. **Fermez** le jeu : « Fenêtre fermée — reconnexion… ». Relancez-le : la capture reprend
   sans redémarrer AXIOM.
6. Laissez tourner 30 minutes : l'interface doit rester fluide, la RAM d'AXIOM stable.
7. Testez **Pause**, **Arrêter** et Ctrl+Maj+X (arrêt d'urgence).

**À me transmettre :** pour chaque point, OK / KO ; en cas de KO, une capture d'écran
d'AXIOM et le fichier `%LOCALAPPDATA%\AXIOM\logs\axiom.log`.

## 5. Vision et dataset

Page Vision → **Enregistrer pour le dataset** sur quelques écrans différents (menu, boutique,
combat). Vérifiez les fichiers via **Ouvrir le dossier** et leur liste dans la page Mémoire.

## 6. Exécutable (facultatif)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
.\dist\AXIOM\AXIOM.exe
```

Avec [Inno Setup 6](https://jrsoftware.org/isdl.php) installé, ajoutez `-Installer` pour
produire `installer\Output\AXIOM-Setup-0.1.0.exe`. Ce build n'est pas une version publiée.

## Limites connues à vérifier

- Une fenêtre **minimisée** ne peut être capturée par aucune méthode.
- PrintWindow peut renvoyer une image noire avec les jeux rendus par GPU ; AXIOM bascule
  alors automatiquement vers une autre méthode.
- La copie d'écran ne capture que ce qui est visible : inutilisable en arrière-plan.
- Sous Windows 10, une bordure jaune peut entourer la fenêtre capturée par WGC
  (sa désactivation nécessite Windows 11).
