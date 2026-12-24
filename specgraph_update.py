# by Ptijoy
"""
Mise à jour depuis l'application : interroge la dernière version publiée sur GitHub,
télécharge le fichier, contrôle son empreinte SHA-256, puis remplace l'exe (ou lance le .msi).
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

REPO = "Ptijoy/SpecGraph"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
PAGE = f"https://github.com/{REPO}/releases/latest"
MAX_SIZE = 300 * 1024 * 1024


def parse_version(text):
    """« v1.2.0 » -> (1, 2) ; None si ce n'est pas un numéro de version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", (text or "").strip())
    if not m:
        return None
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def installed_by_msi(exe):
    """Vrai si cet exe est celui posé par SpecGraph.msi (voir SpecGraph.wxs)."""
    folder = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "SpecGraph")
    if os.path.normcase(os.path.dirname(os.path.abspath(exe))) != os.path.normcase(folder):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\SpecGraph") as k:
            return winreg.QueryValueEx(k, "installed")[0] == 1
    except OSError:
        return False


class Updater:
    """États : idle, checking, latest, available, downloading, ready, error."""

    def __init__(self, version, log=lambda where: None):
        self.version, self.log = version, log
        self.state, self.latest, self.progress, self.error = "idle", "", 0.0, ""
        self.frozen = bool(getattr(sys, "frozen", False)) and os.name == "nt"
        self.exe = os.path.abspath(sys.executable)
        self.msi = self.frozen and installed_by_msi(self.exe)
        self._asset = self._file = None
        if self.frozen:
            threading.Thread(target=self._clean, daemon=True).start()

    # ---------- commandes de l'interface
    def check(self):
        if self.state not in ("checking", "downloading", "ready"):
            self.state = "checking"
            threading.Thread(target=self._run, args=(self._check, "Vérification impossible"), daemon=True).start()

    def install(self):
        if self.state != "available":
            return
        if not self.frozen or not self._asset:  # lancé depuis les sources, ou fichier non vérifiable
            webbrowser.open(PAGE)
            return
        self.state, self.progress = "downloading", 0.0
        threading.Thread(target=self._run, args=(self._download, "Téléchargement échoué"), daemon=True).start()

    def label(self):
        return {"checking": "Vérification…", "latest": f"À jour (v{self.version})",
                "available": f"Installer la {self.latest}" if self.frozen and self._asset else f"Voir la {self.latest}",
                "downloading": f"Téléchargement {int(self.progress * 100)} %", "ready": "Redémarrage…",
                "error": f"{self.error} : réessayer"}.get(self.state, "Rechercher une mise à jour")

    # ---------- travail en arrière-plan
    def _run(self, job, message):
        try:
            job()
        except Exception:
            self.log("mise à jour")
            self.state, self.error = "error", message

    def _open(self, url):
        return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SpecGraph"}), timeout=15)

    def _check(self):
        with self._open(API) as r:
            rel = json.loads(r.read(2_000_000))
        new, cur = parse_version(rel.get("tag_name")), parse_version(self.version)
        if new is None or new <= cur:
            self.state = "latest"
            return
        name = "SpecGraph.msi" if self.msi else "SpecGraph.exe"
        self._asset = next((a for a in rel.get("assets", []) if a.get("name") == name
                            and a.get("browser_download_url", "").startswith(DOWNLOADS)
                            and re.fullmatch(r"sha256:[0-9a-f]{64}", a.get("digest") or "")
                            and 0 < a.get("size", 0) <= MAX_SIZE), None)
        self.latest = rel["tag_name"]
        self.state = "available"

    def _download(self):
        a = self._asset
        if self.msi:
            import tempfile
            path = os.path.join(tempfile.mkdtemp(prefix="SpecGraph_"), "SpecGraph.msi")
        else:  # à côté de l'exe : même disque, le remplacement est un simple renommage
            path = self.exe + ".new"
        sha, done = hashlib.sha256(), 0
        try:
            with self._open(a["browser_download_url"]) as r, open(path, "wb") as f:
                while True:
                    chunk = r.read(1 << 18)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > a["size"]:
                        break
                    sha.update(chunk)
                    f.write(chunk)
                    self.progress = done / a["size"]
            if done != a["size"] or "sha256:" + sha.hexdigest() != a["digest"]:
                raise ValueError("empreinte SHA-256 ou taille incorrecte")
        except Exception:
            if os.path.exists(path):
                os.remove(path)
            raise
        self._file, self.state = path, "ready"

    # ---------- installation, une fois la fenêtre fermée
    def finish(self):
        if self.state != "ready":
            return
        # sans cette variable, l'exe PyInstaller relancé se croirait un sous-processus de l'ancien
        env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
        run = [self.exe] + sys.argv[1:]
        try:
            if self.msi:
                subprocess.Popen(self.msi_command(self._file, run), env=env, creationflags=0x08000000)
                return
            old = self.exe + ".old"
            if os.path.exists(old):
                os.remove(old)
            os.rename(self.exe, old)  # Windows permet de renommer un exe en cours d'exécution
            try:
                os.rename(self._file, self.exe)
            except OSError:
                os.rename(old, self.exe)
                raise
            subprocess.Popen(run, env=env)
        except Exception:
            self.log("installation de la mise à jour")
            webbrowser.open(PAGE)

    @staticmethod
    def msi_command(msi, run):
        """Laisse l'ancien processus se fermer, installe, puis relance SpecGraph."""
        start = subprocess.list2cmdline(run)
        return f'cmd.exe /d /s /c "ping -n 3 127.0.0.1 >nul & msiexec /i "{msi}" /passive /norestart & start "" {start}"'

    def _clean(self):
        """Supprime l'ancienne version, encore verrouillée quelques instants après la relance."""
        for _ in range(20):
            if not os.path.exists(self.exe + ".old"):
                return
            try:
                os.remove(self.exe + ".old")
            except OSError:
                time.sleep(0.5)
