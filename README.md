# SpecGraph

**English** · [Français](README.fr.md)

*by Ptijoy*

Audio spectrum analyser for Windows: more than 200 visualisers, now-playing media, tempo (BPM)
and full screen without changing the resolution. The interface is in French.

Everything is adjusted with the mouse (settings button at the top right). `F1` shows the shortcuts.

## Running without building

Double-click `Lancer_SpecGraph.bat` (installs the modules on first launch).

## Building the .exe

```
python -m pip install pygame numpy soundcard pyinstaller pillow winsdk
python -m PyInstaller --noconfirm --onefile --noconsole --name SpecGraph --icon specgraph.ico --collect-all soundcard --collect-all winsdk --hidden-import specgraph_viz specgraph.py
```

## Creating the .msi

With the .NET SDK, after building the .exe:

```
dotnet tool install --global wix --version 5.0.2
wix build SpecGraph.wxs -arch x64 -o SpecGraph.msi
```

## Download

Go to [Releases](https://github.com/Ptijoy/SpecGraph/releases) and get `SpecGraph.exe` (no installation) or `SpecGraph.msi` (installer).

## Updates

On startup, SpecGraph asks GitHub whether a newer version exists (can be turned off in
Settings → Options → **Mises à jour**). One click downloads the file, checks its SHA-256 hash, installs it
and restarts the app. When running from source, the button opens the download page.

To publish a version: increase `VERSION` in `specgraph.py`, build, then create a release whose tag is that
number (`v1.1.0`) with `SpecGraph.exe` and `SpecGraph.msi`.

## Not signed: the warning is expected

This project's `.exe` and `.msi` files are **not signed** (a signing certificate costs money).
Windows SmartScreen may show "Windows protected your PC", and some antivirus programs
may flag an unsigned, rarely downloaded program (false positive).

- SmartScreen: **More info → Run anyway**.
- Only download from this repository's [Releases](https://github.com/Ptijoy/SpecGraph/releases) page.
- To check a file, compare its hash: `Get-FileHash ./SpecGraph.exe -Algorithm SHA256`
- If in doubt, do not disable your antivirus: build it yourself from the source code.
