# SpecGraph

[English](README.md) · **Français**

*by Ptijoy*

Analyseur de spectre audio pour Windows : plus de 200 visualiseurs, média en cours, rythme (BPM)
et plein écran sans changement de résolution.

Tout se règle à la souris (bouton réglages en haut à droite). `F1` affiche les raccourcis.

## Fond d'écran animé

Touche `W` (ou Réglages → Options → **Fond d'écran**) : le visualiseur passe derrière les icônes du bureau,
sur l'écran où se trouve la fenêtre. Double-clic sur l'icône près de l'horloge pour revenir, clic droit pour
le menu. Le rendu se met en pause quand une fenêtre agrandie ou en plein écran le cache.
Pour démarrer directement ainsi : `SpecGraph.exe --wallpaper`.

## Lancer sans compiler

Double-cliquez sur `Lancer_SpecGraph.bat` (installe les modules au premier lancement).

## Compiler le .exe

```
python -m pip install pygame numpy soundcard pyinstaller pillow winsdk
python -m PyInstaller --noconfirm --onefile --noconsole --name SpecGraph --icon specgraph.ico --collect-all soundcard --collect-all winsdk --hidden-import specgraph_viz specgraph.py
```

## Créer le .msi

Avec le SDK .NET, après la compilation du .exe :

```
dotnet tool install --global wix --version 5.0.2
wix build SpecGraph.wxs -arch x64 -o SpecGraph.msi
```

## Télécharger

Va dans [Releases](https://github.com/Ptijoy/SpecGraph/releases) et prends `SpecGraph.exe` (sans installation) ou `SpecGraph.msi` (installateur).

## Pas de signature : l'avertissement est normal

Les `.exe` et `.msi` de ce projet **ne sont pas signés** (un certificat de signature est payant).
Windows SmartScreen peut afficher « Windows a protégé votre ordinateur », et certains antivirus
peuvent signaler un programme non signé et peu téléchargé (faux positif).

- SmartScreen : **Informations complémentaires → Exécuter quand même**.
- Télécharge uniquement depuis la page [Releases](https://github.com/Ptijoy/SpecGraph/releases) de ce dépôt.
- Pour vérifier un fichier, compare son empreinte : `Get-FileHash .\SpecGraph.exe -Algorithm SHA256`
- En cas de doute, ne désactive pas ton antivirus : compile toi-même depuis le code source.
