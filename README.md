# SpecGraph

*by Ptijoy*

Analyseur de spectre audio pour Windows : plus de 200 visualiseurs, média en cours, rythme (BPM)
et plein écran sans changement de résolution.

Tout se règle à la souris (bouton réglages en haut à droite). `F1` affiche les raccourcis.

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
