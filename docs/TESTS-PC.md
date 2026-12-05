# Protocole de test sur votre PC (V0.2)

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

## 6. Reconnaissance des écrans (V0.2)

1. Capture en cours, page **Vision → Apprentissage des écrans**.
2. Pour au moins deux écrans (ex. Menu principal et Boutique) : choisissez l'écran affiché, puis
   **Enregistrer avec cette étiquette** au moins 3 fois (variez un peu ce qui est affiché).
3. **Entraîner le modèle** : la précision mesurée s'affiche.
4. Naviguez dans le jeu : l'image analysée et l'Accueil indiquent l'écran reconnu et la confiance.

**À me transmettre :** la précision affichée et, si l'écran reconnu est faux, lequel.

## 7. Stratégie, Deck, Tâches (sans le jeu)

- **Deck** : choisissez vos 8 cartes → **Enregistrer et analyser**.
- **Stratégie** : **Partie commentée**, puis **Lancer l'évaluation** (20 parties). L'interface
  doit rester fluide ; les résultats apparaissent dans **Statistiques**.
- **Tâches** : **Exécuter les tâches en simulation** avec un budget d'or > 0 ; une confirmation
  est demandée avant toute dépense simulée, et « Gemmes dépensées : 0 ».

## 8. Mise à jour

Paramètres → **Vérifier maintenant**. Quand une version plus récente existe :
**Télécharger et installer** → confirmation → l'installateur se lance et AXIOM se ferme.

## 9. Exécutable (facultatif)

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

## V0.5 — Farm de couronnes
1. Menu principal du jeu ouvert, capture démarrée : **Automatisation → Tester** doit
   annoncer « menu principal (bouton Combat) ».
2. Sur l'écran de fin d'une partie : **Tester** doit annoncer « écran de fin (Rejouer / OK) ».
3. Lancer avec 2 parties et retour au salon toutes les 2 : attendu Combat → (défaite) → Rejouer
   → (défaite) → OK → menu. Signaler tout écran où AXIOM reste bloqué (capture d'écran).

## V0.6 — Choix du jeu
1. Au lancement, la fenêtre « À quel jeu jouez-vous ? » s'ouvre : choisir Clash Royale, puis
   vérifier que la barre latérale affiche « Jeu : Clash Royale » et la page Automatisation.
2. Paramètres → **Changer de jeu** : AXIOM se ferme et se rouvre sur la fenêtre de choix.
3. Choisir AFK Arena avec le jeu ouvert : Accueil → **Démarrer**, la fenêtre doit être trouvée
   et l'image affichée. Sinon : Paramètres → Diagnostic, copier le rapport.

## V0.7 — AFK Arena
1. Choisir AFK Arena, ouvrir l'onglet **Campagne** du jeu, Accueil → **Démarrer**.
2. Automatisation → Campagne → **Tester** : doit annoncer « écran Campagne (bouton Débuter) ».
3. Lancer avec 2 paliers : attendu Débuter → Combat → (AUTO activé si éteint) → Victoire →
   Niveau suivant → Combat → Victoire → retour à la Campagne.
4. Récompenses gratuites → **Tester**, puis **Récupérer maintenant** : coffre AFK (vérifier que le
   tap tombe bien sur le tas de coffres), récompense rapide gratuite, e-mails, amis. Une 2e
   exécution doit refuser la récompense rapide payante et toucher « Fermer ».

## V0.9 — Monster Hunter: World (observation)
1. Lancer le jeu en **fenêtré sans bordure**, 1920×1080. Choisir Monster Hunter: World dans AXIOM.
2. La barre du haut doit afficher « Steam (Monster Hunter: World) : détecté ». Sinon : Paramètres →
   Diagnostic, copier le rapport (il donne le titre exact de la fenêtre).
3. Page **Chasse** → **Démarrer** : l'image du jeu doit s'afficher, avec deux cadres « Vie » et
   « Endurance » posés sur les jauges en haut à gauche.
4. Courir (l'endurance baisse) puis s'arrêter : la tuile Endurance doit descendre puis remonter
   vers 100 %. Prendre un coup : la tuile Vie doit baisser.
5. Si un cadre est posé ailleurs ou absent : prendre une capture (Vision → capture) et me l'envoyer ;
   les couleurs seront calibrées dessus.
6. Ctrl+Maj+X : la capture s'arrête (aucune touche n'est envoyée au jeu dans cette version).

## V0.10 — Monster Hunter: World (survie automatique, clavier et souris)
1. Paramètres → **Touches** : vérifier chaque touche avec Options → Commandes du jeu ; « Modifier »
   puis appuyer sur la touche ou cliquer le bouton de souris utilisé dans le jeu.
2. Dans le jeu, mettre une **potion** dans le raccourci 1 et un **antidote** dans le raccourci 2 (ou
   choisir d'autres raccourcis dans la page Chasse).
3. Page Chasse → Démarrer la capture : cadres Vie / Endurance sur les jauges, tuile Combat « aucun »
   au calme, « ciblé par le monstre » quand un monstre vous attaque.
4. Zone d'entraînement : « Tester les commandes » → Combo de base → **Envoyer au jeu dans 3 s**, cliquer
   dans le jeu : le personnage doit faire l'enchaînement. Me dire si c'est trop lent / trop rapide.
5. Cocher l'autorisation, **Démarrer l'IA**, se faire toucher sous 45 % de vie : le personnage boit,
   l'historique indique « soin confirmé à l'écran ».
6. Appuyer sur **Fin** dans le jeu : l'IA s'arrête et relâche tout. Alt+Tab hors du jeu : plus aucune
   touche envoyée (« en attente »).
7. Envoyez-moi 3-4 captures 1920×1080 de votre jeu (calme, combat, empoisonné, arme de mêlée) pour
   confirmer les couleurs.
