@echo off
rem by Ptijoy
setlocal EnableExtensions
title SpecGraph
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python est introuvable. Installation via winget...
  winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements
  echo Relance ce fichier une fois l'installation terminee.
  pause
  exit /b 1
)
if not exist ".deps_ok" (
  echo Premier lancement : installation des modules ^(1 a 2 minutes, une seule fois^)...
  python -m pip install --disable-pip-version-check pygame numpy soundcard
  python -m pip install --disable-pip-version-check winsdk
  if errorlevel 1 python -m pip install --disable-pip-version-check winrt-Windows.Media.Control winrt-Windows.Storage.Streams winrt-Windows.Foundation winrt-Windows.Foundation.Collections winrt-runtime
  echo ok> .deps_ok
  rem raccourci Bureau avec l'icone
  powershell -NoProfile -ExecutionPolicy Bypass -Command "$py=(Get-Command pythonw -ErrorAction SilentlyContinue).Source; if($py){$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\SpecGraph.lnk'); $s.TargetPath=$py; $s.Arguments='specgraph.py'; $s.WorkingDirectory=(Get-Location).Path; $s.IconLocation=(Join-Path (Get-Location).Path 'specgraph.ico'); $s.Description='SpecGraph'; $s.Save()}"
)
start "" pythonw specgraph.py
exit /b 0
