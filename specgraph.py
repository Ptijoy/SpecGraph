# by Ptijoy
"""
SpecGraph 4 - analyseur de spectre audio : média en cours, rythme (BPM),
plein écran sûr (fenêtre sans bordure : aucun changement de résolution).

Tout se règle à la souris (bouton réglages en haut à droite). F1 = raccourcis.
"""
import asyncio
import colorsys
import io
import json
import math
import os
import random
import sys
import threading
import time
import traceback
from collections import deque
from datetime import datetime, timezone

import numpy as np
import pygame
import ctypes.util

import specgraph_wall as wall

# --- Correctif exe Windows : « did not manage to locate a library called 'ole32' » --------
# Dans l'exe, ctypes ne retrouve pas les DLL système ; on lui indique où elles sont.
if os.name == "nt":
    _sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
    os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + _sys32
    _orig_find = ctypes.util.find_library

    def _find_library(name):
        found = _orig_find(name)
        if found is None:
            return name if name.lower().endswith(".dll") else name + ".dll"
        return found

    ctypes.util.find_library = _find_library

SC_ERR = ""
try:
    import soundcard as sc
except Exception as _e:  # l'appli démarre quand même et affiche l'erreur à l'écran
    sc, SC_ERR = None, str(_e)

if os.name == "nt":  # écrans haute densité : tailles exactes, pas de flou
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

LOG = os.path.join(os.path.expanduser("~"), ".specgraph.log")


def log_exc(where=""):
    """Écrit l'erreur dans ~/.specgraph.log au lieu de faire planter l'application."""
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {where}\n{traceback.format_exc()}\n")
    except Exception:
        pass


_u32 = None
if os.name == "nt":
    try:
        from ctypes import wintypes

        class _MI(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        _u32 = ctypes.WinDLL("user32")
        _u32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        _u32.GetWindowLongW.restype = ctypes.c_long
        _u32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        _u32.SetWindowLongW.restype = ctypes.c_long
        _u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        _u32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        _u32.MonitorFromWindow.restype = ctypes.c_void_p
        _u32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MI)]
        _u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, wintypes.UINT]
        _u32.IsZoomed.argtypes = [wintypes.HWND]
        _u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    except Exception:
        _u32 = None


def win_fullscreen(on, st):
    """Plein écran « fenêtre sans bordure » : on retire juste le cadre et on étire la
    fenêtre sur l'écran. La résolution n'est jamais modifiée => rien à restaurer."""
    if _u32 is None:
        return False
    hwnd = pygame.display.get_wm_info().get("window")
    if not hwnd:
        return False
    if on:
        r = wintypes.RECT()
        _u32.GetWindowRect(hwnd, ctypes.byref(r))
        st.update(style=_u32.GetWindowLongW(hwnd, -16), zoomed=bool(_u32.IsZoomed(hwnd)),
                  rect=(r.left, r.top, r.right - r.left, r.bottom - r.top))
        if st["zoomed"]:
            _u32.ShowWindow(hwnd, 9)
        mi = _MI()
        mi.cbSize = ctypes.sizeof(_MI)
        _u32.GetMonitorInfoW(_u32.MonitorFromWindow(hwnd, 2), ctypes.byref(mi))
        m = mi.rcMonitor
        _u32.SetWindowLongW(hwnd, -16, st["style"] & ~0x00CF0000)
        _u32.SetWindowPos(hwnd, 0, m.left, m.top, m.right - m.left, m.bottom - m.top, 0x0260)
    else:
        if "style" not in st:
            return False
        _u32.SetWindowLongW(hwnd, -16, st["style"])
        x, y, w, h = st["rect"]
        _u32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0260)
        if st.get("zoomed"):
            _u32.ShowWindow(hwnd, 3)
    return True


def win_topmost(on):
    if _u32 is None:
        return
    hwnd = pygame.display.get_wm_info().get("window")
    if hwnd:
        _u32.SetWindowPos(hwnd, -1 if on else -2, 0, 0, 0, 0, 0x0013)


# --- détection du média (Windows) : winsdk, sinon winrt -------------------
try:
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as _MM
    from winsdk.windows.storage.streams import Buffer as _Buf, DataReader as _DR, InputStreamOptions as _ISO
except Exception:
    try:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as _MM
        from winrt.windows.storage.streams import Buffer as _Buf, DataReader as _DR, InputStreamOptions as _ISO
    except Exception:
        _MM = None

SAMPLE_RATE = 44100
FFT_SIZE = 4096
F_MIN, F_MAX = 30, 16000
BAND_STEPS = [32, 48, 72, 96, 128]
CONFIG = os.path.join(os.path.expanduser("~"), ".specgraph.json")
DEFAULTS = dict(viz=0, bg=0, pal=0, mode="system", device="", gain=1.0, smooth=0.5, bands=72,
                bright=0.9, speed=1.0, glow=0.3, media=True, autohide=True, auto=False,
                bar_style=0, bar_width=0.74, bar_round=0.4, bar_seg=7, bar_height=0.95,
                color_mode=0, peak_style=0, peak_fall=1.0, reflect=False, sym=False,
                fmin=30, fmax=16000, fps=False, beat_flash=0.35, bpm=True,
                topmost=False, quality=0, fps_cap=1, slots=[None, None, None],
                cine=0.25, particles=False, splash=True, autorot=0.2, mono=False, paper=False, look=4, favs=[])

PRESETS = [
    ("Néon", dict(viz=0, bg=0, pal=0, glow=0.8, bar_style=0, bar_round=0.5, bar_width=0.74,
                  reflect=True, sym=False, color_mode=0)),
    ("Minimal", dict(viz=2, bg=6, pal=1, glow=0.3, reflect=False, sym=False, particles=False, cine=0.3)),
    ("Club", dict(viz=1, bg=3, pal=4, glow=0.9, bar_style=1, bar_round=1.0, bar_width=0.7,
                  sym=True, color_mode=1)),
    ("Zen", dict(viz=3, bg=1, pal=1, glow=0.6, sym=False, reflect=False, particles=True, cine=0.6)),
    ("Pro", dict(viz=0, pal=0, glow=0.15, bar_style=2, bar_round=0.0, bar_width=0.6, reflect=False, sym=False,
                 particles=False, cine=0.15, mono=True, paper=False, color_mode=0)),
    ("Rétro", dict(viz=6, bg=6, pal=3, glow=0.5, sym=False, reflect=False)),
]


SLOT_KEYS = ["viz", "bg", "pal", "gain", "smooth", "bands", "bright", "speed", "glow",
             "bar_style", "bar_width", "bar_round", "bar_seg", "bar_height", "color_mode",
             "peak_style", "peak_fall", "reflect", "sym", "fmin", "fmax", "beat_flash", "cine", "particles", "autorot", "mono", "paper"]


class Shared:
    art_stops = None  # palette issue de la pochette
    art_blur = None   # pochette floutée (fond)
    lutarr = None     # palette courante (tableau numpy 64x3)
    mono = False      # mode noir et blanc


SH = Shared()


# --------------------------------------------------------------------------
# Couleurs
# --------------------------------------------------------------------------
def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def grad(stops, t):
    t = min(max(t, 0.0), 1.0)
    n = len(stops) - 1
    i = min(int(t * n), n - 1)
    return lerp(stops[i], stops[i + 1], t * n - i)


PALETTES = [
    ("Sunset", [(255, 40, 170), (255, 140, 40), (255, 245, 150)]),
    ("Glace", [(40, 90, 255), (0, 210, 255), (225, 255, 255)]),
    ("Feu", [(150, 10, 0), (255, 100, 0), (255, 235, 130)]),
    ("Toxique", [(30, 120, 50), (60, 255, 100), (230, 255, 210)]),
    ("Arc-en-ciel", None),
    ("Pochette", "art"),
]


_THEMES = [
    ("Néon rose-cyan", "Néon", [(255, 40, 200), (110, 70, 255), (0, 235, 255)]),
    ("Cyberpunk", "Néon", [(255, 0, 110), (131, 56, 236), (58, 134, 255), (0, 245, 212)]),
    ("Synthwave", "Néon", [(255, 0, 128), (150, 0, 255), (0, 190, 255)]),
    ("Ultraviolet", "Néon", [(70, 0, 255), (185, 60, 255), (255, 170, 255)]),
    ("Électrique", "Néon", [(0, 60, 255), (0, 200, 255), (240, 255, 255)]),
    ("Vaporwave", "Néon", [(255, 113, 206), (185, 103, 255), (1, 205, 254), (5, 255, 161)]),
    ("Laser vert", "Néon", [(0, 120, 60), (0, 255, 130), (210, 255, 230)]),
    ("Forêt", "Nature", [(10, 80, 40), (60, 200, 90), (220, 255, 170)]),
    ("Océan", "Nature", [(0, 40, 120), (0, 150, 200), (150, 255, 240)]),
    ("Aurore boréale", "Nature", [(0, 255, 170), (0, 160, 255), (160, 80, 255)]),
    ("Lagon", "Nature", [(0, 90, 120), (0, 210, 190), (230, 255, 220)]),
    ("Volcan", "Nature", [(80, 0, 0), (255, 60, 0), (255, 220, 80)]),
    ("Désert", "Nature", [(120, 50, 20), (230, 140, 60), (255, 230, 170)]),
    ("Printemps", "Nature", [(255, 120, 170), (255, 200, 120), (190, 255, 150)]),
    ("Automne", "Nature", [(120, 30, 10), (220, 100, 20), (255, 200, 60)]),
    ("Barbe à papa", "Pastel", [(255, 170, 220), (190, 170, 255), (150, 230, 255)]),
    ("Menthe", "Pastel", [(120, 235, 190), (170, 235, 255), (255, 255, 255)]),
    ("Pêche", "Pastel", [(255, 150, 130), (255, 200, 150), (255, 240, 200)]),
    ("Lavande", "Pastel", [(150, 120, 255), (210, 160, 255), (255, 215, 250)]),
    ("Sorbet", "Pastel", [(255, 130, 160), (255, 190, 120), (190, 240, 160), (140, 220, 255)]),
    ("Arctique", "Froid", [(20, 60, 140), (100, 190, 255), (240, 255, 255)]),
    ("Minuit", "Froid", [(15, 15, 90), (70, 70, 220), (170, 180, 255)]),
    ("Acier", "Froid", [(50, 70, 100), (130, 170, 210), (235, 245, 255)]),
    ("Braise", "Chaud", [(90, 10, 0), (230, 50, 0), (255, 180, 60)]),
    ("Rubis", "Chaud", [(120, 0, 40), (240, 20, 90), (255, 170, 190)]),
    ("Or", "Chaud", [(110, 60, 0), (255, 180, 0), (255, 245, 170)]),
    ("Cuivre", "Chaud", [(90, 40, 20), (200, 110, 60), (255, 200, 150)]),
    ("Blanc pur", "Cinéma", [(90, 90, 105), (200, 200, 215), (255, 255, 255)]),
    ("Noir et or", "Cinéma", [(60, 50, 20), (212, 175, 55), (255, 240, 180)]),
    ("Teal et orange", "Cinéma", [(0, 110, 130), (70, 175, 175), (255, 160, 60)]),
    ("Bleu monochrome", "Cinéma", [(10, 40, 110), (50, 120, 230), (190, 225, 255)]),
    ("Game Boy", "Rétro", [(15, 56, 15), (48, 98, 48), (139, 172, 15), (204, 224, 100)]),
    ("Terminal ambre", "Rétro", [(90, 45, 0), (255, 176, 0), (255, 230, 150)]),
    ("Terminal vert", "Rétro", [(0, 70, 0), (0, 255, 70), (190, 255, 200)]),
    ("Vieux film", "Rétro", [(70, 45, 20), (190, 150, 90), (250, 235, 200)]),
    ("Arcade", "Rétro", [(255, 0, 60), (255, 230, 0), (0, 255, 140), (0, 160, 255)]),
    ("Spectre", "Spécial", [(255, 0, 0), (255, 220, 0), (0, 255, 80), (0, 200, 255), (110, 60, 255), (255, 0, 200)]),
    ("Monochrome", "Noir et blanc", [(70, 70, 72), (190, 190, 192), (255, 255, 255)]),
    ("Argent", "Noir et blanc", [(95, 98, 104), (170, 174, 182), (238, 240, 244)]),
    ("Graphite", "Noir et blanc", [(36, 36, 38), (120, 120, 124), (215, 215, 218)]),
    ("Blanc franc", "Noir et blanc", [(255, 255, 255), (255, 255, 255)]),
    ("Candy", "Spécial", [(255, 0, 130), (255, 120, 0), (255, 240, 0), (0, 230, 150), (0, 140, 255)]),
]
PAL_CATS = ["Néon", "Froid", "Chaud", "Nature", "Spécial", "Spécial"] + [t[1] for t in _THEMES]
PALETTES += [(n, st) for n, _, st in _THEMES]
PAL_CAT_LIST = ["Noir et blanc", "Néon", "Nature", "Pastel", "Froid", "Chaud", "Cinéma", "Rétro", "Spécial"]


def pal_color(p, t, now):
    c = _pal_color(p, t, now)
    if SH.mono:
        g = int(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2])
        return g, g, g
    return c


def _pal_color(p, t, now):
    stops = PALETTES[p][1]
    if stops == "art":
        stops = SH.art_stops or PALETTES[0][1]
    if stops:
        return grad(stops, t)
    r, g, b = colorsys.hsv_to_rgb((0.85 - 0.8 * t + now * 0.05) % 1, 0.85, 1)
    return int(r * 255), int(g * 255), int(b * 255)


def hsv(h, s, v):
    r, g, b = colorsys.hsv_to_rgb(h % 1, min(max(s, 0), 1), min(max(v, 0), 1))
    return int(r * 255), int(g * 255), int(b * 255)


def stops_from_art(img):
    small = pygame.transform.smoothscale(img, (12, 12))
    best, score = (0.6, 0.7, 1.0), -1
    for x in range(12):
        for y in range(12):
            r, g, b = small.get_at((x, y))[:3]
            h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
            sc_ = s * v + 0.1 * v
            if sc_ > score:
                score, best = sc_, (h, s, v)
    h, s, _ = best
    s = max(s, 0.45)
    main = hsv(h, s, 1.0)
    return [hsv(h, min(s + 0.15, 1), 0.55), main, lerp(main, (255, 255, 255), 0.65)]


def vgrad(w, h, top, bot):
    surf = pygame.Surface((w, h))
    for y in range(h):
        surf.fill(lerp(top, bot, y / max(h - 1, 1)), (0, y, w, 1))
    return surf


def ease(t):
    return 1 - (1 - t) ** 3


def fmt_time(sec):
    sec = int(max(sec, 0))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# --------------------------------------------------------------------------
# Rendu UI : verre dépoli, rectangles arrondis, polices
# --------------------------------------------------------------------------
_mask_cache, _prev_cache = {}, {}


def rr_mask(size, radius):
    k = (size, radius)
    m = _mask_cache.get(k)
    if m is None:
        if len(_mask_cache) > 60:
            _mask_cache.clear()
        m = pygame.Surface(size, pygame.SRCALPHA)
        pygame.draw.rect(m, (255, 255, 255, 255), (0, 0, *size), border_radius=radius)
        _mask_cache[k] = m
    return m


def fill_rr(s, rect, rgba, radius):
    radius = min(radius, 6)
    r = pygame.Rect(rect)
    if r.w < 1 or r.h < 1:
        return
    sf = pygame.Surface(r.size, pygame.SRCALPHA)
    pygame.draw.rect(sf, rgba, (0, 0, r.w, r.h), border_radius=radius)
    s.blit(sf, r.topleft)


def glass(s, rect, radius=6, tint=(22, 22, 25, 248), border=(64, 64, 70, 255)):
    """Panneau plat : fond uni et filet fin (plus de verre dépoli)."""
    r = pygame.Rect(rect).clip(s.get_rect())
    if r.w < 8 or r.h < 8:
        return
    pn = pygame.Surface(r.size, pygame.SRCALPHA)
    pygame.draw.rect(pn, tint, (0, 0, *r.size), border_radius=6)
    pygame.draw.rect(pn, border, (0, 0, *r.size), 1, border_radius=6)
    s.blit(pn, r.topleft)


def preview_surf(c1, c2, size):
    k = (c1, c2, size)
    if k not in _prev_cache:
        sf = pygame.Surface(size, pygame.SRCALPHA)
        for x in range(size[0]):
            pygame.draw.line(sf, lerp(c1, c2, x / size[0]) + (255,), (x, 0), (x, size[1]))
        sf.blit(rr_mask(size, 8), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        _prev_cache[k] = sf
    return _prev_cache[k]


class Fonts:
    FAMILY = "segoeui,helveticaneue,arial,dejavusans"

    def __init__(self):
        self.fonts, self.cache = {}, {}

    def get(self, size, bold=False):
        k = (size, bold)
        if k not in self.fonts:
            self.fonts[k] = pygame.font.SysFont(self.FAMILY, size, bold=bold)
        return self.fonts[k]

    def render(self, text, size, color, bold=False):
        k = (text, size, color, bold)
        s = self.cache.get(k)
        if s is None:
            if len(self.cache) > 700:
                self.cache.clear()
            s = self.get(size, bold).render(text, True, color)
            self.cache[k] = s
        return s


# --------------------------------------------------------------------------
# Audio : capture + analyse
# --------------------------------------------------------------------------
class Capture(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.buf = np.zeros(FFT_SIZE, dtype=np.float32)
        self.mode, self.device = "system", ""
        self.devices = []
        self.restart = False
        self.running = True
        self.error = None

    def _pick(self):
        if sc is None:
            raise RuntimeError("module audio indisponible : " + SC_ERR)
        if self.mode == "system":
            spks = sc.all_speakers()
            self.devices = [d.name for d in spks]
            spk = next((d for d in spks if d.name == self.device), None) or sc.default_speaker()
            return sc.get_microphone(id=str(spk.name), include_loopback=True)
        mics = sc.all_microphones()
        self.devices = [d.name for d in mics]
        return next((d for d in mics if d.name == self.device), None) or sc.default_microphone()

    def run(self):
        while self.running:
            self.restart = False
            try:
                dev = self._pick()
                with dev.recorder(samplerate=SAMPLE_RATE, channels=2) as rec:
                    self.error = None
                    while self.running and not self.restart:
                        data = rec.record(numframes=1024)
                        mono = data.mean(axis=1).astype(np.float32)
                        self.buf = np.concatenate((self.buf[len(mono):], mono))
            except Exception as e:
                self.error = str(e)
                time.sleep(1)


class Analyzer:
    def __init__(self, bands, fmin=F_MIN, fmax=F_MAX):
        self.n = bands
        self.window = np.hanning(FFT_SIZE).astype(np.float32)
        freqs = np.fft.rfftfreq(FFT_SIZE, 1 / SAMPLE_RATE)
        edges = np.logspace(math.log10(fmin), math.log10(max(fmax, fmin * 2)), bands + 1)
        self.idx = []
        for i in range(bands):
            a = np.searchsorted(freqs, edges[i])
            self.idx.append((a, max(np.searchsorted(freqs, edges[i + 1]), a + 1)))
        self.levels = np.zeros(bands)
        self.peaks = np.zeros(bands)
        self.peak_vel = np.zeros(bands)
        self.tilt = np.linspace(1.0, 3.5, bands)

    def update(self, samples, dt, gain=1.0, fall=1.4, pfall=1.0):
        spec = np.abs(np.fft.rfft(samples * self.window)) / (FFT_SIZE / 4)
        raw = np.array([spec[a:b].max() for a, b in self.idx])
        db = 20 * np.log10(raw * self.tilt * gain + 1e-6)
        target = np.clip((db + 70) / 70, 0, 1)
        up = target > self.levels
        self.levels = np.clip(np.where(up, self.levels + (target - self.levels) * 0.6,
                                       self.levels - dt * fall), 0, 1)
        hit = self.levels >= self.peaks
        self.peaks = np.where(hit, self.levels, self.peaks)
        self.peak_vel = np.where(hit, 0, self.peak_vel + dt * 2.2 * pfall)
        self.peaks = np.clip(self.peaks - self.peak_vel * dt, 0, 1)
        return self.levels.copy(), self.peaks.copy()


# --------------------------------------------------------------------------
# Détection du média en cours (titre, artiste, durée, pochette, contrôle)
# --------------------------------------------------------------------------
class BeatDetector:
    """Détecte les temps forts dans les basses et estime le tempo (BPM)."""

    def __init__(self):
        self.hist = deque(maxlen=43)
        self.times = deque(maxlen=14)
        self.last, self.pulse, self.bpm = 0.0, 0.0, 0.0

    def update(self, bass, now, dt):
        self.pulse = max(self.pulse - dt * 3.5, 0.0)
        avg = sum(self.hist) / len(self.hist) if self.hist else 0.0
        self.hist.append(bass)
        beat = (len(self.hist) > 20 and bass - avg > 0.045 and bass > 0.2 and now - self.last > 0.28)
        if beat:
            if self.last and now - self.last < 2.0:
                self.times.append(now - self.last)
            self.last, self.pulse = now, 1.0
            if len(self.times) >= 5:
                bpm = 60 / float(np.median(self.times))
                while bpm < 70:
                    bpm *= 2
                while bpm > 180:
                    bpm /= 2
                self.bpm = bpm if self.bpm == 0 else self.bpm * 0.7 + bpm * 0.3
        if now - self.last > 4:
            self.bpm = 0.0
        return beat


class MediaWatcher(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.supported = _MM is not None
        self.info = dict(available=False, title="", artist="", album="", app="",
                         position=0.0, duration=0.0, playing=False, stamp=time.time())
        self.art_bytes, self.art_id = None, 0
        self.cmd, self.running, self._key = None, True, None

    def run(self):
        if _MM is None:
            return
        try:
            asyncio.run(self._main())
        except Exception:
            self.supported = False

    async def _main(self):
        mgr = await _MM.request_async()
        while self.running:
            try:
                await self._poll(mgr)
            except Exception:
                self.info["available"] = False
            await asyncio.sleep(0.5)

    async def _thumb(self, props):
        try:
            ref = props.thumbnail
            if ref is None:
                return None
            stream = await ref.open_read_async()
            size = int(stream.size)
            if size <= 0 or size > 8_000_000:
                return None
            buf = _Buf(size)
            await stream.read_async(buf, size, _ISO.READ_AHEAD)
            try:
                return bytes(memoryview(buf))[:size]
            except Exception:
                rd = _DR.from_buffer(buf)
                data = bytearray(buf.length)
                rd.read_bytes(data)
                return bytes(data)
        except Exception:
            return None

    async def _poll(self, mgr):
        sess = mgr.get_current_session()
        if sess is None:
            self.info["available"] = False
            if self._key is not None:
                self._key, self.art_bytes = None, None
                self.art_id += 1
            return
        cmd, self.cmd = self.cmd, None
        if cmd:
            try:
                if cmd == "toggle":
                    await sess.try_toggle_play_pause_async()
                elif cmd == "next":
                    await sess.try_skip_next_async()
                elif cmd == "prev":
                    await sess.try_skip_previous_async()
                elif isinstance(cmd, tuple):
                    await sess.try_change_playback_position_async(int(cmd[1] * 10_000_000))
            except Exception:
                pass
        props = await sess.try_get_media_properties_async()
        tl = sess.get_timeline_properties()
        pb = sess.get_playback_info()
        st = pb.playback_status
        playing = int(getattr(st, "value", st)) == 4
        app = str(sess.source_app_user_model_id or "").split("!")[-1]
        app = app.replace(".exe", "").split("_")[0].split(".")[-1] if app else ""
        key = (props.title, props.artist, props.album_title, app)
        if key != self._key:
            self._key = key
            self.art_bytes = await self._thumb(props)
            self.art_id += 1
        pos = tl.position.total_seconds()
        dur = (tl.end_time - tl.start_time).total_seconds()
        try:
            if playing:
                pos += (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds()
        except Exception:
            pass
        self.info.update(available=True, title=props.title or "", artist=props.artist or "",
                         album=props.album_title or "", app=app.capitalize(),
                         position=pos, duration=dur, playing=playing, stamp=time.time())


# --------------------------------------------------------------------------
# Fonds animés
# --------------------------------------------------------------------------
class Particles:
    """Poussières lumineuses (bokeh) qui montent doucement et s'emballent sur les temps forts."""

    def __init__(self, n=70):
        self.p = [self._new(True) for _ in range(n)]

    @staticmethod
    def _new(anywhere=False):
        return [random.random(), random.random() if anywhere else 1.1, random.uniform(0.02, 0.07),
                random.uniform(0.5, 1.0), random.uniform(0, 6.28), random.random()]

    def draw(self, surf, dt, t, bass, pulse, lut):
        w, h = surf.get_size()
        surf.fill((0, 0, 0))
        for p in self.p:
            p[1] -= (p[2] + bass * 0.05) * dt * (1 + pulse * 2)
            p[0] += math.sin(t * 0.5 + p[4]) * 0.01 * dt
            if p[1] < -0.1:
                p[:] = self._new()
            rad = max(w * 0.016 * p[3] * (1 + 0.6 * bass + 0.5 * pulse), 1.0)
            k = 0.42 * (0.55 + 0.45 * math.sin(t * 1.3 + p[4])) * (0.5 + p[3] * 0.7)
            col = lut[min(int(p[5] * 63), 63)]
            pos = (int(p[0] * w), int(p[1] * h))
            for rr, kk in ((rad, 0.3), (rad * 0.72, 0.55), (rad * 0.42, 1.0)):  # dégradé doux
                if rr >= 1:
                    pygame.draw.circle(surf, (int(col[0] * k * kk), int(col[1] * k * kk), int(col[2] * k * kk)),
                                       pos, max(int(rr), 1))


def make_vignette(w, h):
    lw, lh = max(w // 6, 16), max(h // 6, 16)
    X, Y = np.meshgrid(np.linspace(-1, 1, lw), np.linspace(-1, 1, lh), indexing="ij")
    d = np.sqrt((X * 0.95) ** 2 + (Y * 1.1) ** 2)
    sf = pygame.Surface((lw, lh), pygame.SRCALPHA)
    al = pygame.surfarray.pixels_alpha(sf)
    al[:] = (np.clip((d - 0.55) / 0.75, 0, 1) ** 1.7 * 215).astype(np.uint8)
    del al
    return pygame.transform.smoothscale(sf, (w, h))


def make_grain(size=1024):
    n = np.random.randint(0, 16, (size, size), dtype=np.uint8)
    return pygame.surfarray.make_surface(np.stack([n, n, n], -1))


class Background:
    """Fond uni sombre (le système de fonds d'écran a été retiré)."""
    name = "Uni"
    floor = None

    cols = ((8, 8, 10), (15, 15, 18))

    def resize(self, w, h):
        self.w, self.h = w, h
        self._made = None
        self.img = vgrad(w, h, *self.cols)
        self._made = self.cols

    def draw(self, s, t, dt, bass):
        q = tuple(tuple(v // 3 * 3 for v in col) for col in self.cols)
        if q != self._made:  # le fond prend la teinte du thème de couleurs
            self._made = q
            self.img = vgrad(self.w, self.h, *self.cols)
        s.blit(self.img, (0, 0))


# --------------------------------------------------------------------------
# Visualiseurs (dessinent sur un calque transparent)
# --------------------------------------------------------------------------
def bcol(c, i, n, v):
    m = c.o["color_mode"]
    return c.col(v if m == 0 else (i / max(n - 1, 1) if m == 1 else 0.6))


def peak_mark(s, c, x, bw, y):
    st = c.o["peak_style"]
    if st == 0:
        pygame.draw.rect(s, (255, 255, 255), (x, y, bw, 3), border_radius=1)
    elif st == 1:
        pygame.draw.circle(s, (255, 255, 255), (x + bw // 2, y + 1), max(bw // 2, 2))


def draw_bar(s, c, x, bw, base, bh, d, i, n, v, full):
    """d = -1 : la barre monte depuis base ; d = +1 : elle descend."""
    if bh < 2:
        return
    o, st = c.o, c.o["bar_style"]
    rad = int(o["bar_round"] * bw / 2)
    if st == 0:
        seg = int(o["bar_seg"])
        gap = max(seg // 4, 2)
        for y in range(0, bh, seg):
            col = bcol(c, i, n, y / full)
            if y + seg >= bh:  # dernier segment plus lumineux
                col = lerp(col, (255, 255, 255), 0.45)
            ry = base - y - seg + gap if d < 0 else base + y
            pygame.draw.rect(s, col, (x, ry, bw, seg - gap), border_radius=min(rad, (seg - gap) // 2))
    elif st == 1:
        col = bcol(c, i, n, v)
        top = base - bh if d < 0 else base
        pygame.draw.rect(s, col, (x, top, bw, bh), border_radius=min(rad, bw // 2))
        ch = min(max(bw // 3, 3), bh)
        cy = top if d < 0 else base + bh - ch
        pygame.draw.rect(s, lerp(col, (255, 255, 255), 0.55), (x, cy, bw, ch), border_radius=min(rad, ch // 2 + 1))
    else:
        w2 = max(int(bw * 0.3), 2)
        cx, ty = x + bw // 2, base + d * bh
        col = bcol(c, i, n, v)
        pygame.draw.line(s, col, (cx, base), (cx, ty), w2)
        pygame.draw.circle(s, lerp(col, (255, 255, 255), 0.5), (cx, ty), max(w2, 3))


def viz_bars(s, c):
    lv, pk, o = c.levels, c.peaks, c.o
    n = len(lv)
    slot = c.W / n
    bw = max(int(slot * o["bar_width"]), 2)
    full = c.H * o["bar_height"]
    for i in range(n):
        x = int(c.m + i * slot + (slot - bw) / 2)
        draw_bar(s, c, x, bw, c.bottom, int(lv[i] * full), -1, i, n, lv[i], full)
        py = int(pk[i] * full)
        if o["peak_style"] < 2 and py > 2:
            peak_mark(s, c, x, bw, c.bottom - py - 6)


def viz_mirror(s, c):
    lv, o = c.levels, c.o
    n = len(lv)
    mid, half = (c.top + c.bottom) // 2, c.H / 2 * o["bar_height"]
    slot = c.W / n
    bw = max(int(slot * o["bar_width"]), 2)
    for i in range(n):
        x = int(c.m + i * slot + (slot - bw) / 2)
        bh = int(lv[i] * half)
        draw_bar(s, c, x, bw, mid, bh, -1, i, n, lv[i], half)
        draw_bar(s, c, x, bw, mid, bh, 1, i, n, lv[i], half)


def viz_curve(s, c):
    n = len(c.levels)
    full = c.H * c.o["bar_height"]
    xs = np.arange(c.m, c.m + c.W + 1, 4)
    ys = np.interp((xs - c.m) / c.W * (n - 1), np.arange(n), c.levels)
    for x, v in zip(xs, ys):
        if v * full > 1:
            pygame.draw.line(s, c.col(v), (x, c.bottom), (x, c.bottom - v * full), 4)
    pygame.draw.lines(s, (255, 255, 255), False,
                      [(int(x), int(c.bottom - v * full)) for x, v in zip(xs, ys)], 3)


def viz_circle(s, c):
    n = len(c.levels) * 2
    cx, cy = int(c.m + c.W / 2), (c.top + c.bottom) // 2
    R = min(c.W, c.H) // 2
    r0 = int(R * (0.28 + 0.06 * c.bass))
    lv = np.concatenate((c.levels, c.levels[::-1]))
    width = max(int(2 * math.pi * r0 / n * 0.7), 2)
    for i in range(n):
        a = c.t * 0.3 + i / n * 2 * math.pi
        L = r0 + lv[i] * (R - r0)
        ca, sa = math.cos(a), math.sin(a)
        pygame.draw.line(s, c.col(lv[i]), (cx + ca * r0, cy + sa * r0), (cx + ca * L, cy + sa * L), width)
    pygame.draw.circle(s, c.col(0.9), (cx, cy), max(r0 - 4, 2), 2)


def viz_wave(s, c):
    mid = (c.top + c.bottom) / 2
    idx = np.linspace(0, len(c.wave) - 1, 260).astype(int)
    ys = mid - np.clip(c.wave[idx] * 4, -1, 1) * c.H * 0.45
    pts = [(float(x), float(y)) for x, y in zip(np.linspace(c.m, c.m + c.W, len(idx)), ys)]
    for width, v in ((12, 0.15), (7, 0.4), (3, 0.8)):
        pygame.draw.lines(s, c.col(v), False, pts, width)
    pygame.draw.aalines(s, (255, 255, 255), False, pts)


def viz_dots(s, c):
    lv, pk, o = c.levels, c.peaks, c.o
    n = len(lv)
    slot, step = c.W / n, int(o["bar_seg"]) + 6
    r = max(int(slot * o["bar_width"] * 0.45), 2)
    full = c.H * o["bar_height"]
    for i in range(n):
        x = int(c.m + i * slot + slot / 2)
        for k in range(int(lv[i] * full / step)):
            pygame.draw.circle(s, bcol(c, i, n, k * step / full), (x, c.bottom - k * step - r), r)
        pkk = int(pk[i] * full / step)
        if o["peak_style"] < 2 and pkk > 0:
            pygame.draw.circle(s, (255, 255, 255), (x, c.bottom - pkk * step - r), r + 1)


def viz_waterfall(s, c):
    rows = list(c.hist)
    if len(rows) < 2:
        return
    n = len(rows)
    xs = np.linspace(c.m, c.m + c.W, len(c.levels))
    for j, lv in enumerate(rows):
        u = j / (n - 1)
        base = c.top + c.H * 0.25 + u * c.H * 0.7
        amp = c.H * 0.3 * (0.5 + 0.5 * u)
        pts = [(float(x), float(base - v * amp)) for x, v in zip(xs, lv)]
        pygame.draw.polygon(s, (8, 4, 22), [(c.m, base)] + pts + [(c.m + c.W, base), (c.m + c.W, c.bottom + 30), (c.m, c.bottom + 30)])
        pygame.draw.lines(s, c.col(0.25 + 0.75 * u), False, pts, 2)


def viz_spectro(s, c):
    rows = c.sphist
    if len(rows) < 3:
        return
    arr = np.array(rows)  # (temps, fréquences)
    rgb = c.lutarr[np.clip((arr * 63).astype(int), 0, 63)][:, ::-1]  # graves en bas
    surf = pygame.Surface((rgb.shape[0], rgb.shape[1]), pygame.SRCALPHA)
    pygame.surfarray.blit_array(surf, np.ascontiguousarray(rgb))
    a = pygame.surfarray.pixels_alpha(surf)
    a[:] = ((np.clip(arr * 1.3, 0, 1) ** 1.5) * 255).astype(np.uint8)[:, ::-1]
    del a
    s.blit(pygame.transform.smoothscale(surf, (c.W, c.H)), (c.m, c.top))


VIZ = [("Barres LED", viz_bars), ("Miroir", viz_mirror), ("Courbe", viz_curve),
       ("Cercle", viz_circle), ("Oscilloscope", viz_wave), ("Points", viz_dots),
       ("Cascade", viz_waterfall), ("Spectrogramme", viz_spectro)]
VIZ_CATS = ["Classiques"] * len(VIZ)
LIB_CATS = ["Classiques"]
VIEW = {"yaw": 0.0, "pitch": 0.0, "zoom": 1.0, "used": False}
try:  # bibliothèque de 200+ visualiseurs (fichier specgraph_viz.py, à garder à côté)
    import specgraph_viz as _lib
    for _n, _c, _f in _lib.build():
        VIZ.append((_n, _f))
        VIZ_CATS.append(_c)
    LIB_CATS = ["Classiques"] + list(_lib.CATEGORIES)
    VIEW = _lib.VIEW
except Exception:
    log_exc("bibliothèque de visualiseurs")


import unicodedata


def _norm(t):
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(ch for ch in t if unicodedata.category(ch) != "Mn")


SORTS = ["Tri : par défaut", "Tri : A → Z", "Tri : Z → A"]


def draw_star(s, cx, cy, r, col, filled=True):
    pts = []
    for k in range(10):
        a = -math.pi / 2 + k * math.pi / 5
        rr = r if k % 2 == 0 else r * 0.45
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    if filled:
        pygame.draw.polygon(s, col, pts)
    else:
        pygame.draw.polygon(s, col, pts, 2)


def viz_icon(s, r, idx, col):
    x, y, w, h = r
    base = y + h
    hs = [.35, .6, .95, .55, .8, .4, .65]
    cw = w // 7
    if idx == 0:
        for i, v in enumerate(hs):
            pygame.draw.rect(s, col, (x + i * cw + 2, base - int(v * h), max(cw - 4, 3), int(v * h)), border_radius=2)
    elif idx == 1:
        for i, v in enumerate(hs):
            bh = int(v * h / 2)
            pygame.draw.rect(s, col, (x + i * cw + 2, y + h // 2 - bh, max(cw - 4, 3), bh * 2), border_radius=2)
    elif idx == 2:
        pts = [(x + i * w / 12, base - (0.2 + 0.7 * abs(math.sin(i * 0.65))) * h) for i in range(13)]
        pygame.draw.polygon(s, tuple(int(v * 0.45) for v in col), pts + [(x + w, base), (x, base)])
        pygame.draw.lines(s, col, False, pts, 2)
    elif idx == 3:
        cx, cy, R = x + w // 2, y + h // 2, h // 2 + 2
        for k in range(14):
            a = k / 14 * 2 * math.pi
            L = R * (0.6 + 0.4 * abs(math.sin(k * 1.7)))
            pygame.draw.line(s, col, (cx + math.cos(a) * R * 0.45, cy + math.sin(a) * R * 0.45),
                             (cx + math.cos(a) * L, cy + math.sin(a) * L), 2)
    elif idx == 4:
        pts = [(x + i * w / 24, y + h / 2 + math.sin(i * 0.9) * h * 0.4 * math.sin(i * 0.25 + 0.4)) for i in range(25)]
        pygame.draw.lines(s, col, False, pts, 2)
    elif idx == 5:
        for i, v in enumerate(hs):
            for k in range(int(v * 5) + 1):
                pygame.draw.circle(s, col, (x + i * cw + cw // 2, base - 3 - k * 6), 2)
    elif idx == 6:
        for j in range(4):
            yy = y + 6 + j * (h - 8) // 3
            pts = [(x + i * w / 10, yy - abs(math.sin(i * 0.9 + j)) * 8) for i in range(11)]
            pygame.draw.lines(s, tuple(int(v * (0.5 + j * 0.17)) for v in col), False, pts, 2)
    else:
        for i in range(12):
            for j in range(4):
                v = abs(math.sin(i * 0.8 + j * 1.3))
                pygame.draw.rect(s, tuple(int(k * (0.25 + 0.75 * v)) for k in col),
                                 (x + i * w // 12, y + j * h // 4, w // 12 - 1, h // 4 - 1))


# --------------------------------------------------------------------------
# Application
# --------------------------------------------------------------------------
def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except Exception:
        pass
    cfg["favs"] = [x for x in (cfg.get("favs") or []) if isinstance(x, str)]
    if cfg.get("look") != 4:  # retour aux couleurs : appliqué une seule fois (le noir et blanc reste en option)
        if cfg.get("look") == 3:
            cfg.update(mono=False, paper=False)
            if PALETTES[cfg.get("pal", 0) % len(PALETTES)][0] == "Monochrome":
                cfg["pal"] = 0
        cfg["look"] = 4
    return cfg


class Ns:
    def __init__(self, **kw):
        self.__dict__.update(kw)


APP_ICON_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAIlUlEQVR4Xu1bX2wcRx3+Zmb39nx25JBENNhnW21aiSBaHhoQPBDB"
    "E0TpQ6WqaSsQoL5WwEteAuKp0IoXFCoVCYF4QJWaPhQklCrhAYqESFErUiVEAbVpg+OLcVLH/+27292ZQd/s7uUcHN9/O7b7Sec7"
    "783tzvfNzO/P/BFYDQFAAtB8Hxm5/6i15gkAXwJQBFC4o/y9ihUAJQBvCSFfn5i4+gYAA0Cl7zarOAnf+dkODY0+ppT4ESC+IISA"
    "tda9thJY76zugH1ba/v85OS100CNsyOUCVB7HxkZe0kI+VxKmoWoHHtFvVhbAbW6iwSw1rw8MTH+PSqSErAklXV7FItjrymlntBa"
    "xylpEt8OYCMapZSntX69VBp/KiVlSNCN+eHh0ZcS8nEIwEuvbxeQo0du5EiumZ1z3bpYHPu6lPKMMSYC4G8X1ndBJKX0jTFHSqXx"
    "s04ZwL5oEyu3Xbr8epAJV/siuYvh4dGjUsrT1trM2O0EGCGENMY8Rgv5NCDY+lvLz3UGS87kLq3FF5F4g53Q/TNIciZ3jv9iGuP0"
    "3M/TF0vBx9jESZtN63QiMXm26Akh8p31puZA3tUwRhjG4D/8v78v19yPewRyp7/vOdjyUaRxYGQPRod2wxrrhDj/7/9Ca+vE2Cxs"
    "iABKCtxaruAbRx/Fc98/AqxUMD81j0ePnUQcR5CSYermSLAhAnC8SeVj4eY4qhffRLUc48ZsBaDnZfNvEnliQwQghPQQLX4Efb2K"
    "csWiPB9jvWZ3BjMJVB20ZpjSfWyYAGxmiiD8PKQ2kD5T87VB8jSY5UqY9BAAu/qD1IN0Fz0TQElZS6BvtyMj0LrXGmCrL6+EOHzo"
    "fjzz+CHYSugM5Qu/fhPTcyvwPdXVuYmeCECOc4vlZGhbi4FCrmlLn7S+xkOje/Hkk4eAxTIQavz8lb/hplnubvP3wgbQ4OV8hce/"
    "ehCepyA8icvvTeHd9241JwINpu9j8cZ/sPTnV7FY1gi1RVQtQ7BXddlidrUHsPVibdBfCPCbHz8NOdgHFAL88Aev4tyFyVVGbX0I"
    "wMSQ0QoQG0D3LlXpqgCudYSAiSOMv/snDBY85PsUlqYnAeXf1eordTsNqQVF/CBVOrfXOz/ZZQFSWINodgJRRSIIBHS4VLPmd4LU"
    "ZuZXoJkXWKT2IhMka/mtJgD9vpdz41/4EqJGqB7C0fKVxPFvfxn9/QH/wTv/uIrf/+VKT1zeWuhND0itf83lrQGXE1oLTykc/85h"
    "9O3fDfQH+NXJMzh19jJEXRDUS/ROgAZIOrWANQYfvP1H7N/toy+vMH3tOuDl1o0Su4mOBUgWIOqr1Op4tTDlWZichNQShpZ/A9PD"
    "jgQg7zDStThdKZH66tbgQmSlANqMNe1F79C2ACRPy/2pfQMY3MU5Feb4Gh9OzrdR2/XD416ibQHou2cXl/H8d7+GZ791GKjGuHS5"
    "hK88+0sI0fZtGyIZHemY45plw1+sj85qKhXC+SnEpYvQoUH5o1s9X0KMY4NsKpHzi/UpcztoWwC6MCF9lKfHUX1/BpXYYrEUOqPY"
    "y+mdwYEAMs00OeRWKlHyzDbRtgAJLITykxxfWMgO73Y3uBVcATevyBzjM58ehvU9vPLaOZw4+Qb2Dva7HKQddF7l+vy+1xN7QiCo"
    "3sRAxUBqBT+ag+1wOaNzATYSQmDu6nnM6gCBApanliBUrqMJkq0lAJev/BykH0B6AkJVOp4faEmATl1OV1AbcokN6hQtCZDkbxna"
    "t7zdBg1k/ZyC0aZpaRoKQF9brkZ4aGwffvvCM4nlD3I4/pPf4Q9/vdKxH+4UzjvEBgtL1Vp8tKsQuMWYZvpHQwFcR7MCvrI4sJdb"
    "hywQCBT82wHJZiFzjUPFT+DYkUcYm7tA7Oy59zG3UIGnGovQhAAMeCTi8jKunz/jVtILOaCyOAOp+PNmdO4NGACxdx584JP42U+/"
    "CZS5vUngwlMncfPWMnzPb+ghmhAghRBQLk9HYoE7iL66BwulfJQXZrDw1mmEVe2GQVheTqLFJhqneQGSwdC9uncL3P8XVWBmriJK"
    "OgCsjpqeU2hRgHsUnJTxAghmSVnc3CS2hwCJpW4rCdtJ+4LWxMcCNDlUti12vAAtGUE3FWVRm5LKbA+vu5WtOi+ZXUtXvP6vbP0O"
    "uVVl03u4bXTpfevL8vv1ntcqmhaAcU8h4Kpt8s44g5XJeQL9gYCngLyfJEj8W8gl1913XOWxgJ+WZWjN7zPUl2UZluVv+NtYC0SM"
    "b9LifAavB55wz2YdWBdec0W4L6OFPE0Ui2PrRjdu+tsmhD47kmwpVAL412QV04saD+7PYWi351plqWJwqVRFTgk8PBo4Elz4/eBG"
    "iNJMjAfu8zGyx3chexhbXJxgPg88MpJ3ZFh2YibChzciFPd4OHBfzq2Oc/7xnxNVlEODh0fyGMhLUNPJuRhXpkLs26VwcChIVtEB"
    "XJqoYCW0rp6NQreGAmQgQVYgQ96XrtWrkXUbGNxeWyHQl0sSkHI1SUn5ynvCtawrGyf7Al2PyiUmaCU0NTdOIQJfIIqtm2jNGpNl"
    "SZrETDodTqFZNtZAJbpdt760bDPgbvFys7tFXXiddnHDlkknK9Mevso+uLVNEk3HMruqW/LPWqXOljQs67bVJs9esyyvc0imjLOy"
    "jWCtrXiAKAkhHkzPC6w7eta6MYllXa8emcGsR8/KulWqRnRXV4WHiKxFib327+l2+dZusbXBHZqW3Hl64lS6Xb4F27nlwYHIHeOn"
    "SNorFkffEUJ+Lj01cvcdjNsDmqdFrDUXSqVrn6dZ4/71E+5gXXJGcLuDx2Vonk+QOwVQPD2ltf6F4vQKLKcVtiksj8355ErOaUjz"
    "8cFJF3bzVSqNHzNGvyyl5EmSbFKNB6kbBVT3Ipx3ZN3JhZzIjRwzvu67uppnn3fk4ekMLqjaScfn/wftT9ulYeHj5wAAAABJRU5E"
    "rkJggg=="
)


class App:
    PW = 340  # largeur du panneau

    def __init__(self):
        try:  # la barre des tâches regroupe la fenêtre sous « SpecGraph » (et pas sous Python)
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Joy.SpecGraph.1")
        except Exception:
            pass
        pygame.init()
        pygame.display.set_caption("SpecGraph")
        try:  # icône de l'appli (PNG 64 px intégré)
            import base64, io
            icon = pygame.image.load(io.BytesIO(base64.b64decode(APP_ICON_B64)), "icon.png").convert_alpha()
        except Exception:
            icon = pygame.Surface((32, 32), pygame.SRCALPHA)
            pygame.draw.rect(icon, (20, 10, 40), (0, 0, 32, 32), border_radius=8)
        pygame.display.set_icon(icon)
        self.cfg = load_config()
        self.w, self.h = 1280, 760
        self.win = self.screen = pygame.display.set_mode((self.w, self.h), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()
        self.fonts = Fonts()

        self.cap = Capture()
        self.cap.mode, self.cap.device = self.cfg["mode"], self.cfg["device"]
        self.cap.start()
        self.media = MediaWatcher()
        self.media.start()
        self.ana_key = self.ana_params()
        self.ana = Analyzer(*self.ana_key)

        self.bgs = [Background()]
        self.cfg["viz"] %= len(VIZ)
        self.cfg["bg"] %= len(self.bgs)
        self.cfg["pal"] %= len(PALETTES)

        self.running = True
        self.fullscreen = False
        self.wall = self.tray = None  # mode fond d'écran
        self.wall_req, self.wall_chk = False, 0.0
        self.hud = True
        self.tab = 0
        self.panel_t, self.panel_open = 0.0, False
        self.t = self.tbg = 0.0
        self.bass = 0.0
        self.frame = 0
        self.hist = deque(maxlen=30)
        self.auto_t, self.auto_n = 0.0, 0
        self.acc = (255, 120, 190)  # couleur du thème (visuels)
        self.ui = (232, 160, 64)    # accent unique de l'interface
        self.art_id = 0
        self.art_card = None
        self.mpos, self.mdown, self.mclick, self.drag = (0, 0), False, False, None
        self.last_move, self.last_click = time.time(), 0.0
        self.ui_alpha = 1.0
        self.hint = 9.0
        self.last_levels = np.zeros(self.cfg["bands"])
        self.last_viz = self.prev_viz = self.cfg["viz"]
        self.fade, self.caption = 0.0, "SpecGraph"
        self.cursor_visible, self.win_size = True, (1280, 760)
        self.panel_rect = pygame.Rect(0, 0, 0, 0)
        self.beat = BeatDetector()
        self.sphist = deque(maxlen=220)
        self.toasts, self.shot_req, self.help, self.fs_req = [], False, False, False
        self.rclick = False
        self.wheel = 0
        self.lib_open, self.lib_cat, self.lib_scroll, self.lib_target = True, 0, 0.0, 0.0  # on arrive directement sur le catalogue
        self.lib_q, self.lib_sort = "", 0
        self.vdrag, self.vmoved, self.vvel = False, False, [0.0, 0.0]
        self.thm_open, self.thm_cat, self.thm_scroll, self.thm_target = False, 0, 0.0, 0.0
        self.thm_rect = pygame.Rect(0, 0, 0, 0)
        self.lib_frames, self.lib_states, self.lib_last, self.lib_masks = {}, {}, {}, {}
        self.lib_cache, self.lib_pal, self.lib_luts, self.lib_live = {}, None, {}, (None, {})
        self.vst = {}
        self._fs_state, self._errs = {}, set()
        self._top, self.lutarr = False, None
        self.lut_f, self.splash_t, self._shift = None, 0.0, 0.0
        self.last_bg = self.prev_bg = self.cfg["bg"]
        self.bg_fade = 0.0
        self.parts, self.grain = Particles(), make_grain()
        self._wsz, self._q, self.rs = (0, 0), 0, 1.0
        self.apply_size()
        self.toast("Clique sur le bouton réglages (en haut à droite) ou appuie sur Tab", 7)

    # ---------- état / taille
    def apply_size(self):
        self.win = pygame.display.get_surface()
        ww, wh = self.win.get_size()
        self._wsz, self._q = (ww, wh), self.cfg["quality"]
        cap_h = (1080, 100000, 720)[self.cfg["quality"] % 3]  # Auto / Haute / Éco
        self.rs = min(1.0, cap_h / wh) if wh > cap_h else 1.0
        if self.rs == 1.0:
            self.w, self.h = ww, wh
            self.screen = self.win
        else:
            self.w, self.h = int(ww * self.rs), int(wh * self.rs)
            self.screen = pygame.Surface((self.w, self.h)).convert()
        self.layer = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        self.layer2 = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        self.bar = pygame.Surface((self.w, 64), pygame.SRCALPHA)
        self.bar_bg = pygame.Surface((self.w, 64), pygame.SRCALPHA)
        for y in range(64):
            pygame.draw.line(self.bar_bg, (0, 0, 0, int(120 * (1 - y / 64))), (0, y), (self.w, y))
        self.dim = pygame.Surface((self.w, self.h), pygame.SRCALPHA)
        self.bgtmp = pygame.Surface((self.w, self.h)).convert()
        self.psurf = pygame.Surface((max(self.w // 4, 16), max(self.h // 4, 16)))
        self.vign = make_vignette(self.w, self.h)
        self.bgs[self.cfg["bg"]].resize(self.w, self.h)

    def set_bg(self, i):
        self.cfg["bg"] = i % len(self.bgs)
        self.bgs[self.cfg["bg"]].resize(self.w, self.h)

    def move_win(self, x, y):
        try:
            from pygame._sdl2.video import Window
            Window.from_display_module().position = (x, y)
        except Exception:
            pass

    def toggle_fs(self):
        self.fullscreen = not self.fullscreen
        ok = False
        if os.name == "nt":
            try:
                ok = win_fullscreen(self.fullscreen, self._fs_state)
            except Exception:
                log_exc("plein écran Win32")
        if not ok:  # autres systèmes : fenêtre sans bordure
            dw, dh = pygame.display.get_desktop_sizes()[0]
            if self.fullscreen:
                self.win_size = self.win.get_size()
                pygame.display.set_mode((dw, dh), pygame.NOFRAME)
                self.move_win(0, 0)
            else:
                ww, wh = self.win_size
                pygame.display.set_mode((ww, wh), pygame.RESIZABLE)
                self.move_win(max((dw - ww) // 2, 0), max((dh - wh) // 2, 30))
        if self.fullscreen:
            self.toast("Échap ou F pour quitter le plein écran")
        else:
            pygame.mouse.set_visible(True)
            self.cursor_visible = True
        self.last_move = time.time()
        self.apply_size()

    # ---------- fond d'écran
    def toggle_wall(self):
        if self.wall:
            self.leave_wall()
        else:
            self.enter_wall()

    def enter_wall(self):
        if not wall.SUPPORTED:
            self.toast("Le mode fond d'écran nécessite Windows")
            return
        if self.fullscreen:
            self.toggle_fs()
        w, tray = wall.Wallpaper(), wall.Tray()
        ok = False
        try:  # sans icône près de l'horloge, impossible d'en sortir : on n'y entre pas
            ok = tray.open() and w.attach(pygame.display.get_wm_info()["window"])
        except Exception:
            log_exc("fond d'écran")
        if not ok:
            w.detach()
            tray.close()
            self.toast("Mode fond d'écran indisponible sur ce bureau", 4)
            return
        self.wall, self.tray = w, tray
        self._hud0, self.hud = self.hud, False
        self.lib_open = self.thm_open = self.help = self.panel_open = False
        self.panel_t = 0.0
        self.vdrag = self.mdown = False
        self.apply_size()

    def leave_wall(self):
        w, tray, self.wall, self.tray = self.wall, self.tray, None, None
        try:
            if w.alive():
                w.detach()
            else:
                self.new_window()
        finally:
            tray.close()
        self.hud, self._top = self._hud0, False
        self.last_move = time.time()
        pygame.event.pump()
        self.apply_size()

    def update_wall(self):
        """Commandes de l'icône et suivi du bureau. Renvoie False s'il est inutile de dessiner."""
        while self.wall and self.tray.cmds:
            cmd = self.tray.cmds.popleft()
            if cmd == "exit":
                self.leave_wall()
            elif cmd == "next":
                self.cfg["viz"] = (self.cfg["viz"] + 1) % len(VIZ)
            elif cmd == "rand":
                self.rand_viz(True)
            elif cmd == "quit":
                self.running = False
        if not self.wall:
            return True
        now = time.time()
        if now - self.wall_chk > 1:
            self.wall_chk = now
            if self.wall.alive():
                self.wall.fit()
            elif wall.desktop_ready():
                self.new_window()
                if not self.wall.attach(pygame.display.get_wm_info()["window"]):
                    self.leave_wall()
                    return True
                self.apply_size()
        return self.wall.alive() and not self.wall.covered()

    def new_window(self):
        """Recrée la fenêtre : un redémarrage de l'Explorateur la détruit avec l'ancien bureau."""
        pygame.display.quit()
        pygame.display.init()
        self.win = pygame.display.set_mode((1280, 760), pygame.RESIZABLE)
        pygame.display.set_caption(self.caption)

    def toast(self, msg, secs=2.6):
        self.toasts = [(msg, time.time() + secs)]

    def apply_preset(self, i):
        self.cfg.update(PRESETS[i][1])
        self.set_bg(self.cfg["bg"])
        self.toast(f"Préréglage « {PRESETS[i][0]} » appliqué")

    def save_slot(self, i):
        self.cfg["slots"][i] = {k: self.cfg[k] for k in SLOT_KEYS}
        self.toast(f"Réglages enregistrés dans le slot {i + 1}")

    def load_slot(self, i):
        self.cfg.update(self.cfg["slots"][i])
        self.set_bg(self.cfg["bg"])
        self.toast(f"Slot {i + 1} chargé")

    def reset(self):
        slots, favs = self.cfg["slots"], self.cfg["favs"]
        self.cfg.update(DEFAULTS)
        self.cfg["slots"], self.cfg["favs"] = slots, favs
        self.cap.mode, self.cap.device, self.cap.restart = DEFAULTS["mode"], "", True
        self.set_bg(self.cfg["bg"])
        self.toast("Réglages réinitialisés")

    def ana_params(self):
        c = self.cfg
        return (c["bands"], int(round(c["fmin"] / 5) * 5), int(round(c["fmax"] / 100) * 100))

    def refl_mask(self, w, rh):
        if getattr(self, "_rk", None) != (w, rh):
            m = pygame.Surface((w, rh), pygame.SRCALPHA)
            for y in range(rh):
                pygame.draw.line(m, (255, 255, 255, int(120 * (1 - y / rh) ** 1.5)), (0, y), (w, y))
            self._rk, self._rm = (w, rh), m
        return self._rm

    def safe(self, fn, *a):
        """Un fond ou un visualiseur défaillant ne fait plus planter l'application."""
        try:
            fn(*a)
        except Exception:
            name = getattr(fn, "__qualname__", str(fn))
            if name not in self._errs:
                self._errs.add(name)
                log_exc(name)

    def save_shot(self, surf):
        try:
            d = os.path.join(os.path.expanduser("~"), "Pictures", "SpecGraph")
            os.makedirs(d, exist_ok=True)
            pygame.image.save(surf, os.path.join(d, datetime.now().strftime("specgraph_%Y%m%d_%H%M%S.png")))
            self.toast("Capture enregistrée dans Images/SpecGraph")
        except Exception:
            log_exc("capture d'écran")
            self.toast("Échec de la capture d'écran")

    def set_art(self, data):
        SH.art_blur = SH.art_stops = self.art_card = None
        if not data:
            return
        try:
            img = pygame.image.load(io.BytesIO(data)).convert()
            iw, ih = img.get_size()
            sq = min(iw, ih)
            img = img.subsurface(pygame.Rect((iw - sq) // 2, (ih - sq) // 2, sq, sq)).copy()
            card = pygame.transform.smoothscale(img, (84, 84)).convert_alpha()
            card.blit(rr_mask((84, 84), 14), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            self.art_card = card
            SH.art_blur = pygame.transform.smoothscale(pygame.transform.smoothscale(img, (14, 14)), (256, 256))
            SH.art_stops = stops_from_art(img)
        except Exception:
            self.art_card = None

    # ---------- événements
    def scale_pos(self, p):
        return int(p[0] * self.rs), int(p[1] * self.rs)

    def events(self):
        self.mclick = self.rclick = False
        self.wheel = 0
        resized = False
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                self.running = False
            elif e.type == pygame.MOUSEWHEEL:
                self.wheel += e.y
                if not self.lib_open and not self.help and self.mpos[0] < self.w - self._shift and not (self.thm_open and self.thm_rect.collidepoint(self.mpos)):
                    VIEW["zoom"] = max(0.4, min(2.6, VIEW["zoom"] * (1.1 ** e.y)))
            elif e.type == pygame.VIDEORESIZE:
                resized = True
            elif e.type == pygame.MOUSEMOTION:
                old_ = self.mpos
                self.mpos = self.scale_pos(e.pos)
                self.last_move = time.time()
                if self.vdrag:
                    dx, dy = self.mpos[0] - old_[0], self.mpos[1] - old_[1]
                    if abs(self.mpos[0] - self.vstart[0]) + abs(self.mpos[1] - self.vstart[1]) > 5:
                        self.vmoved = True
                    if self.vmoved:
                        VIEW["yaw"] += dx * 0.009
                        VIEW["pitch"] = max(-1.4, min(1.4, VIEW["pitch"] + dy * 0.009))
                        self.vvel = [dx * 0.009 * 30, dy * 0.009 * 30]
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 3):
                self.mpos = self.scale_pos(e.pos)
                x_, y_ = self.mpos
                if (not self.lib_open and not self.help and x_ < self.w - self._shift and 90 < y_ < self.h - 60
                        and not self.thm_rect.collidepoint(self.mpos)
                        and not (self.hud and self.cfg["media"] and x_ < 520 and y_ > self.h - 170)):
                    self.vdrag, self.vmoved, self.vstart, self.vvel = True, False, self.mpos, [0.0, 0.0]
                    if e.button == 1:
                        self.mclick = False  # le clic est jugé au relâchement (glisser ≠ double-clic)
                if e.button == 1:
                    self.mdown, self.mclick = True, True
                else:
                    self.rclick = True
                self.last_move = time.time()
            elif e.type == pygame.MOUSEBUTTONUP and e.button in (1, 3):
                if e.button == 1:
                    self.mdown = False
                    if self.vdrag and not self.vmoved:
                        self.mclick = True
                self.vdrag = False
            elif e.type == pygame.KEYDOWN:
                self.key(e)
        if resized:
            self.apply_size()

    def key(self, e):
        k, c = e.key, self.cfg
        if self.lib_open and k != pygame.K_ESCAPE:  # la bibliothèque capte la saisie (recherche)
            if k == pygame.K_BACKSPACE:
                self.lib_q = self.lib_q[:-1]
            elif k == pygame.K_DELETE:
                self.lib_q = ""
            elif e.unicode and e.unicode.isprintable() and len(self.lib_q) < 30:
                self.lib_q += e.unicode
            else:
                return
            self.lib_target = self.lib_scroll = 0.0
            return
        if k == pygame.K_ESCAPE:
            if self.help:
                self.help = False
            elif self.lib_open:
                if self.lib_q:
                    self.lib_q = ""
                else:
                    self.lib_open = False
            elif self.thm_open:
                self.thm_open = False
            elif self.panel_open:
                self.panel_open = False
            elif self.fullscreen:
                self.fs_req = True
            else:
                self.running = False
        elif k in (pygame.K_TAB, pygame.K_s):
            self.panel_open = not self.panel_open
        elif k in (pygame.K_f, pygame.K_F11) or (k == pygame.K_RETURN and e.mod & pygame.KMOD_ALT):
            self.fs_req = True
        elif k == pygame.K_0:
            VIEW.update(yaw=0.0, pitch=0.0, zoom=1.0)
            self.vvel = [0.0, 0.0]
            self.toast("Vue réinitialisée")
        elif k == pygame.K_h:
            self.hud = not self.hud
        elif k == pygame.K_F1:
            self.help = not self.help
        elif k == pygame.K_F12:
            self.shot_req = True
        elif k == pygame.K_w:
            self.wall_req = True
        elif k == pygame.K_t:
            c["topmost"] = not c["topmost"]
            self.toast("Toujours au premier plan : " + ("activé" if c["topmost"] else "désactivé"))
        elif k == pygame.K_l:
            self.lib_open = not self.lib_open
            self.thm_open = False
        elif k == pygame.K_k:
            self.thm_open = not self.thm_open
            if self.thm_open:
                self.panel_open = False
        elif k == pygame.K_r:
            self.rand_viz()
        elif k in (pygame.K_v, pygame.K_RIGHT):
            c["viz"] = (c["viz"] + 1) % len(VIZ)
        elif k == pygame.K_LEFT:
            c["viz"] = (c["viz"] - 1) % len(VIZ)
        elif k == pygame.K_c:
            c["pal"] = (c["pal"] + 1) % len(PALETTES)
        elif k == pygame.K_a:
            c["auto"] = not c["auto"]
            self.toast("Mode auto : " + ("activé" if c["auto"] else "désactivé"))
        elif k == pygame.K_i:
            c["media"] = not c["media"]
        elif k in (pygame.K_UP, pygame.K_DOWN):
            c["gain"] = min(max(c["gain"] * (1.1 if k == pygame.K_UP else 1 / 1.1), 0.3), 4.0)
            self.toast(f"Sensibilité : {c['gain']:.1f}×")
        elif k == pygame.K_SPACE:
            self.media.cmd = "toggle"
        elif k == pygame.K_n:
            self.media.cmd = "next"
        elif k == pygame.K_p:
            self.media.cmd = "prev"

    # ---------- widgets (mode immédiat)
    def hover(self, r):
        return r.collidepoint(self.mpos)

    def click_in(self, r):
        if self.mclick and r.collidepoint(self.mpos):
            self.mclick = False
            return True
        return False

    def txt(self, s, text, pos, size=14, color=(232, 232, 233), bold=False, anchor="l", alpha=255):
        surf = self.fonts.render(text, size, color, bold)
        surf.set_alpha(alpha)
        x, y = pos
        if anchor == "r":
            x -= surf.get_width()
        elif anchor == "c":
            x -= surf.get_width() // 2
        s.blit(surf, (x, y))
        return surf.get_width()

    def fit(self, text, size, bold, maxw):
        f = self.fonts.get(size, bold)
        if f.size(text)[0] <= maxw:
            return text
        while len(text) > 1 and f.size(text + "…")[0] > maxw:
            text = text[:-1]
        return text + "…"

    def segmented(self, s, rect, labels, sel, active=True, size=13):
        fill_rr(s, rect, (255, 255, 255, 18), rect.h // 2)
        w = rect.w / len(labels)
        for i, label in enumerate(labels):
            r = pygame.Rect(int(rect.x + i * w) + 2, rect.y + 2, int(w) - 4, rect.h - 4)
            if i == sel:
                fill_rr(s, r, self.ui + (235,), r.h // 2)
            elif active and self.hover(r):
                fill_rr(s, r, (255, 255, 255, 18), r.h // 2)
            self.txt(s, label, (r.centerx, r.centery - size // 2 - 3), size, (24, 18, 8) if i == sel else (196, 196, 200), True, "c")
            if active and self.click_in(r):
                sel = i
        return sel

    def toggle(self, s, x, y, val, active=True):
        r = pygame.Rect(x, y, 40, 22)
        fill_rr(s, r, self.ui + (235,) if val else (255, 255, 255, 40), 11)
        pygame.draw.circle(s, (255, 255, 255), (r.x + (29 if val else 11), r.centery), 8)
        if active and self.click_in(r.inflate(6, 6)):
            val = not val
        return val

    def slider(self, s, wid, rect, val, lo, hi, active=True):
        hit = rect.inflate(0, 18)
        if active and self.mclick and hit.collidepoint(self.mpos):
            self.drag, self.mclick = wid, False
        if self.drag == wid:
            if self.mdown:
                val = lo + (hi - lo) * min(max((self.mpos[0] - rect.x) / rect.w, 0), 1)
            else:
                self.drag = None
        frac = (val - lo) / (hi - lo)
        fill_rr(s, (rect.x, rect.centery - 2, rect.w, 4), (255, 255, 255, 45), 2)
        fill_rr(s, (rect.x, rect.centery - 2, int(rect.w * frac), 4), self.ui + (255,), 2)
        kx = rect.x + int(rect.w * frac)
        pygame.draw.circle(s, (255, 255, 255), (kx, rect.centery), 8 if self.drag != wid else 10)
        pygame.draw.circle(s, self.ui, (kx, rect.centery), 8 if self.drag != wid else 10, 2)
        return val

    def card(self, s, rect, selected, active=True):
        hov = active and self.hover(rect)
        fill_rr(s, rect, (255, 255, 255, 34 if selected else (22 if hov else 10)), 12)
        if selected:
            pygame.draw.rect(s, self.ui, rect, 2, border_radius=6)
        return active and self.click_in(rect)

    # ---------- panneau de réglages
    def seg_row(self, s, ox, y, cw, label, labels, key, act):
        self.txt(s, label, (ox, y), 14)
        self.cfg[key] = self.segmented(s, pygame.Rect(ox, y + 22, cw, 30), labels, self.cfg[key], act)
        return y + 62

    def toggle_row(self, s, ox, y, cw, label, key, act):
        self.txt(s, label, (ox, y + 2), 14)
        self.cfg[key] = self.toggle(s, ox + cw - 40, y, self.cfg[key], act)
        return y + 34

    def button(self, s, r, label, act, selected=False):
        clicked = self.card(s, r, selected, act)
        self.txt(s, label, (r.centerx, r.y + (r.h - 18) // 2), 13, (232, 232, 233), True, "c")
        return clicked

    def draw_panel(self, s):
        p = ease(self.panel_t)
        if p < 0.01:
            self.panel_rect = pygame.Rect(0, 0, 0, 0)
            return
        pw = self.PW
        rect = pygame.Rect(int(self.w - 12 - pw * p), 64, pw, self.h - 76)
        glass(s, rect, 18)
        self.panel_rect = rect
        act = self.panel_t > 0.9
        c, ox, cw = self.cfg, rect.x + 16, pw - 32
        y = rect.y + 16
        self.tab = self.segmented(s, pygame.Rect(ox, y, cw, 34),
                                  ["Style", "Effets", "Barres", "Audio", "Options"], self.tab, act, 12)
        y += 52
        def head(text, yy):
            t_ = text.capitalize() if text.isupper() else text
            wh = self.txt(s, t_, (ox, yy), 12, (150, 150, 156), True)
            fill_rr(s, (ox + wh + 8, yy + 8, cw - wh - 8, 1), (255, 255, 255, 28), 0)

        if self.tab == 0:
            head("PRÉRÉGLAGES", y)
            y += 22
            w3 = (cw - 12) // 3
            for i, (name, _) in enumerate(PRESETS):
                r = pygame.Rect(ox + (i % 3) * (w3 + 6), y + (i // 3) * 38, w3, 32)
                if self.button(s, r, name, act):
                    self.apply_preset(i)
            y += 2 * 38 + 8
            head("VISUALISEUR · %d STYLES" % len(VIZ), y)
            y += 22
            r = pygame.Rect(ox, y, cw, 74)
            fill_rr(s, r, (255, 255, 255, 14), 14)
            vi = c["viz"]
            if self.button(s, pygame.Rect(r.x + 6, r.y + 20, 34, 34), "<", act):
                c["viz"] = (vi - 1) % len(VIZ)
            if self.button(s, pygame.Rect(r.right - 40, r.y + 20, 34, 34), ">", act):
                c["viz"] = (vi + 1) % len(VIZ)
            self.txt(s, self.fit(VIZ[vi][0], 16, True, cw - 100), (r.centerx, r.y + 14), 16, (255, 255, 255), True, "c")
            self.txt(s, "%s · %d / %d" % (VIZ_CATS[vi].upper(), vi + 1, len(VIZ)), (r.centerx, r.y + 42), 11, (140, 140, 146), False, "c")
            y += 82
            if self.button(s, pygame.Rect(ox, y, cw - 42, 34), "Ouvrir le catalogue", act, True):
                self.lib_open = True
            rf = pygame.Rect(ox + cw - 36, y, 36, 34)
            isf = VIZ[vi][0] in c["favs"]
            if self.card(s, rf, isf, act):
                self.toggle_fav(vi)
            draw_star(s, rf.centerx, rf.centery + 1, 9, (255, 214, 90) if isf else (210, 200, 235), isf)
            y += 46
            head("COULEURS · " + PALETTES[c["pal"]][0].upper(), y)
            y += 22
            r = pygame.Rect(ox + 40, y, cw - 80, 34)
            sf = pygame.Surface(r.size, pygame.SRCALPHA)
            for px in range(r.w):
                pygame.draw.line(sf, pal_color(c["pal"], px / r.w, self.t) + (255,), (px, 0), (px, r.h))
            sf.blit(rr_mask(r.size, 10), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            s.blit(sf, r.topleft)
            if act and self.hover(r):
                pygame.draw.rect(s, (255, 255, 255), r.inflate(4, 4), 2, border_radius=6)
            self.txt(s, "Catalogue des thèmes", (r.centerx, r.y + 8), 14, (10, 6, 22), True, "c")
            if act and self.click_in(r):
                self.thm_open, self.panel_open = True, False
            if self.button(s, pygame.Rect(ox, y, 34, 34), "<", act):
                c["pal"] = (c["pal"] - 1) % len(PALETTES)
            if self.button(s, pygame.Rect(ox + cw - 34, y, 34, 34), ">", act):
                c["pal"] = (c["pal"] + 1) % len(PALETTES)
            y += 42
            y = self.toggle_row(s, ox, y, cw, "Mode auto (change toutes les 20 s)", "auto", act)
            head("Mes préréglages · clic droit pour enregistrer", y + 4)
            y += 26
            for i in range(3):
                r = pygame.Rect(ox + i * (w3 + 6), y, w3, 32)
                saved = c["slots"][i] is not None
                if self.button(s, r, f"Slot {i + 1}", act):
                    self.load_slot(i) if saved else self.save_slot(i)
                if act and self.rclick and r.collidepoint(self.mpos):
                    self.rclick = False
                    self.save_slot(i)
                pygame.draw.circle(s, self.ui if saved else (96, 96, 100), (r.right - 10, r.y + 10), 3)

        elif self.tab == 1:
            head("AMBIANCE", y)
            y += 24
            y = self.slider_row(s, ox, y, cw, "Luminosité de la scène", "bright", 0.15, 1.0, f"{int(c['bright'] * 100)} %", act)
            y = self.slider_row(s, ox, y, cw, "Intensité de la lueur", "glow", 0.0, 1.0, f"{int(c['glow'] * 100)} %", act)
            y = self.slider_row(s, ox, y, cw, "Finition cinéma (vignette)", "cine", 0.0, 1.0, f"{int(c['cine'] * 100)} %", act)
            y = self.slider_row(s, ox, y, cw, "Rotation automatique", "autorot", 0.0, 1.0, "arrêtée" if c["autorot"] < 0.02 else f"{int(c['autorot'] * 100)} %", act)
            y = self.toggle_row(s, ox, y + 2, cw, "Particules lumineuses", "particles", act)
            y = self.toggle_row(s, ox, y, cw, "Mode noir et blanc", "mono", act)
            y = self.toggle_row(s, ox, y, cw, "Fond blanc (papier)", "paper", act)

        elif self.tab == 2:
            y = self.seg_row(s, ox, y, cw, "Forme des barres", ["Segmentées", "Pleines", "Fines"], "bar_style", act)
            y = self.slider_row(s, ox, y, cw, "Épaisseur", "bar_width", 0.2, 1.0, f"{int(c['bar_width'] * 100)} %", act)
            y = self.slider_row(s, ox, y, cw, "Arrondi", "bar_round", 0.0, 1.0, f"{int(c['bar_round'] * 100)} %", act)
            if c["bar_style"] == 0:
                y = self.slider_row(s, ox, y, cw, "Taille des segments", "bar_seg", 4, 18, f"{int(c['bar_seg'])} px", act)
            c["bar_seg"] = int(round(c["bar_seg"]))
            y = self.slider_row(s, ox, y, cw, "Hauteur maximale", "bar_height", 0.4, 1.0, f"{int(c['bar_height'] * 100)} %", act)
            bi = BAND_STEPS.index(c["bands"]) if c["bands"] in BAND_STEPS else 2
            self.txt(s, "Nombre de barres", (ox, y), 14)
            self.txt(s, str(BAND_STEPS[bi]), (ox + cw, y), 13, (150, 150, 156), False, "r")
            nb = int(round(self.slider(s, "bands", pygame.Rect(ox, y + 27, cw, 12), bi, 0, len(BAND_STEPS) - 1, act)))
            c["bands"] = BAND_STEPS[min(max(nb, 0), len(BAND_STEPS) - 1)]
            y += 44
            y = self.seg_row(s, ox, y, cw, "Couleurs des barres", ["Hauteur", "Position", "Unie"], "color_mode", act)
            y = self.seg_row(s, ox, y, cw, "Pics", ["Trait", "Point", "Aucun"], "peak_style", act)
            if c["peak_style"] < 2:
                y = self.slider_row(s, ox, y, cw, "Chute des pics", "peak_fall", 0.4, 3.0, f"{c['peak_fall']:.1f}×", act)
            y = self.toggle_row(s, ox, y + 4, cw, "Reflet au sol", "reflect", act)
            y = self.toggle_row(s, ox, y, cw, "Symétrie gauche / droite", "sym", act)

        elif self.tab == 3:
            head("SOURCE AUDIO", y)
            y += 22
            sel = self.segmented(s, pygame.Rect(ox, y, cw, 34), ["Son du PC", "Micro"],
                                 0 if self.cap.mode == "system" else 1, act)
            new = "system" if sel == 0 else "mic"
            if new != self.cap.mode:
                self.cap.mode, self.cap.restart = new, True
                c["device"] = self.cap.device = ""
            y += 48
            head("PÉRIPHÉRIQUE", y)
            y += 22
            names = [""] + list(self.cap.devices)
            cur = names.index(c["device"]) if c["device"] in names else 0
            r = pygame.Rect(ox, y, cw, 34)
            fill_rr(s, r, (255, 255, 255, 18), 17)
            for ar, d in ((pygame.Rect(r.x, r.y, 38, 34), -1), (pygame.Rect(r.right - 38, r.y, 38, 34), 1)):
                col = (255, 255, 255) if act and self.hover(ar) else (150, 150, 156)
                cx_, cy_ = ar.centerx, ar.centery
                pts = [(cx_ + 3, cy_ - 6), (cx_ + 3, cy_ + 6), (cx_ - 4, cy_)] if d < 0 else \
                      [(cx_ - 3, cy_ - 6), (cx_ - 3, cy_ + 6), (cx_ + 4, cy_)]
                pygame.draw.polygon(s, col, pts)
                if act and self.click_in(ar):
                    cur = (cur + d) % len(names)
                    c["device"] = self.cap.device = names[cur]
                    self.cap.restart = True
                    self.toast("Périphérique : " + (names[cur] or "par défaut"))
            self.txt(s, self.fit(names[cur] or "Par défaut", 13, False, cw - 90), (r.centerx, r.y + 8), 13, (232, 232, 233), False, "c")
            y += 46
            head("ANALYSE", y)
            y += 22
            y = self.slider_row(s, ox, y, cw, "Sensibilité", "gain", 0.3, 4.0, f"{c['gain']:.1f}×", act)
            y = self.slider_row(s, ox, y, cw, "Fluidité", "smooth", 0.0, 1.0, f"{int(c['smooth'] * 100)} %", act)
            y = self.slider_row(s, ox, y, cw, "Fréquence minimale", "fmin", 20, 300, f"{int(c['fmin'])} Hz", act)
            y = self.slider_row(s, ox, y, cw, "Fréquence maximale", "fmax", 4000, 20000, f"{c['fmax'] / 1000:.1f} kHz", act)
            head("RYTHME", y + 2)
            y += 26
            y = self.slider_row(s, ox, y, cw, "Flash sur les temps forts", "beat_flash", 0.0, 1.0, f"{int(c['beat_flash'] * 100)} %", act)
            y = self.toggle_row(s, ox, y, cw, "Afficher le tempo (BPM)", "bpm", act)

        else:
            head("FENÊTRE", y)
            y += 24
            y = self.toggle_row(s, ox, y, cw, "Toujours au premier plan", "topmost", act)
            y = self.toggle_row(s, ox, y, cw, "Masquer l'interface au repos", "autohide", act)
            y = self.toggle_row(s, ox, y, cw, "Carte du média en cours", "media", act)
            y = self.toggle_row(s, ox, y, cw, "Titre à chaque nouvelle musique", "splash", act)
            y = self.toggle_row(s, ox, y, cw, "Afficher les FPS", "fps", act)
            head("PERFORMANCES", y + 6)
            y += 30
            y = self.seg_row(s, ox, y, cw, "Qualité de rendu", ["Auto", "Haute", "Éco"], "quality", act)
            y = self.seg_row(s, ox, y, cw, "Limite d'images par seconde", ["30", "60", "120"], "fps_cap", act)
            hw = (cw - 6) // 2
            for i, (label, what) in enumerate((("Plein écran", "fs"), ("Capture (F12)", "shot"),
                                                ("Raccourcis (F1)", "help"), ("Réinitialiser", "reset"),
                                                ("Fond d'écran (W)", "wall"))):
                r = pygame.Rect(ox + (i % 2) * (hw + 6), y + 6 + (i // 2) * 42, hw, 34)
                if self.button(s, r, label, act):
                    if what == "fs":
                        self.fs_req = True
                    elif what == "shot":
                        self.shot_req = True
                    elif what == "help":
                        self.help = True
                    elif what == "wall":
                        self.wall_req = True
                    else:
                        self.reset()
        if act and rect.collidepoint(self.mpos) and self.mclick:
            self.mclick = False

    def slider_row(self, s, ox, y, cw, label, key, lo, hi, shown, act):
        self.txt(s, label, (ox, y), 14)
        self.txt(s, shown, (ox + cw, y), 13, (150, 150, 156), False, "r")
        self.cfg[key] = self.slider(s, key, pygame.Rect(ox, y + 27, cw, 12), self.cfg[key], lo, hi, act)
        return y + 44

    # ---------- carte du média
    def ctrl_icon(self, s, kind, cx, cy, col):
        if kind == "play":
            pygame.draw.polygon(s, col, [(cx - 5, cy - 8), (cx - 5, cy + 8), (cx + 8, cy)])
        elif kind == "pause":
            pygame.draw.rect(s, col, (cx - 6, cy - 8, 4, 16), border_radius=1)
            pygame.draw.rect(s, col, (cx + 2, cy - 8, 4, 16), border_radius=1)
        elif kind == "next":
            pygame.draw.polygon(s, col, [(cx - 7, cy - 7), (cx - 7, cy + 7), (cx + 3, cy)])
            pygame.draw.rect(s, col, (cx + 5, cy - 7, 3, 14))
        else:
            pygame.draw.polygon(s, col, [(cx + 7, cy - 7), (cx + 7, cy + 7), (cx - 3, cy)])
            pygame.draw.rect(s, col, (cx - 8, cy - 7, 3, 14))

    def draw_media(self, s):
        info, m = self.media.info, self.media
        cw_, ch_ = 470, 112
        r = pygame.Rect(24, self.h - ch_ - 24, cw_, ch_)
        glass(s, r, 18)
        art = pygame.Rect(r.x + 14, r.y + 14, 84, 84)
        if self.art_card is not None and info["available"]:
            s.blit(self.art_card, art.topleft)
        else:
            s.blit(preview_surf(self.ui, lerp(self.ui, (30, 30, 34), 0.75), (84, 84)), art.topleft)
            cx, cy = art.centerx, art.centery
            pygame.draw.ellipse(s, (255, 255, 255), (cx - 15, cy + 6, 16, 12))
            pygame.draw.line(s, (255, 255, 255), (cx + 0, cy + 12), (cx + 0, cy - 16), 3)
            pygame.draw.polygon(s, (255, 255, 255), [(cx, cy - 16), (cx + 14, cy - 8), (cx, cy - 6)])
        tx, tw = art.right + 16, r.right - art.right - 32
        if not m.supported:
            self.txt(s, "Détection du média indisponible", (tx, r.y + 30), 16, (232, 232, 233), True)
            self.txt(s, "Nécessite Windows 10/11", (tx, r.y + 58), 13, (140, 140, 146))
            return
        if not info["available"]:
            self.txt(s, "Aucun média détecté", (tx, r.y + 30), 17, (232, 232, 233), True)
            self.txt(s, "Lance Spotify, YouTube, VLC…", (tx, r.y + 58), 13, (140, 140, 146))
            return
        title = self.fit(info["title"] or "Titre inconnu", 18, True, tw)
        self.txt(s, title, (tx, r.y + 12), 18, (255, 255, 255), True)
        sub = " · ".join(v for v in (info["artist"], info["album"]) if v) or info["app"] or "Artiste inconnu"
        self.txt(s, self.fit(sub, 13, False, tw), (tx, r.y + 38), 13, (150, 150, 156))
        dur = info["duration"]
        pos = info["position"] + ((time.time() - info["stamp"]) if info["playing"] else 0)
        pos = min(max(pos, 0), dur) if dur > 0 else max(pos, 0)
        by = r.y + 66
        if dur > 0:
            bar = pygame.Rect(tx, by, tw, 5)
            fill_rr(s, bar, (255, 255, 255, 45), 3)
            fill_rr(s, (bar.x, bar.y, max(int(bar.w * pos / dur), 4), 5), self.ui + (255,), 3)
            pygame.draw.circle(s, (255, 255, 255), (bar.x + int(bar.w * pos / dur), by + 2), 6)
            hit = bar.inflate(0, 16)
            if self.click_in(hit):
                m.cmd = ("seek", dur * (self.mpos[0] - bar.x) / bar.w)
                info["position"], info["stamp"] = dur * (self.mpos[0] - bar.x) / bar.w, time.time()
            label = f"{fmt_time(pos)} / {fmt_time(dur)}"
        else:
            label = fmt_time(pos)
        self.txt(s, label, (tx, r.y + 80), 12, (150, 150, 156))
        names = [("prev", -1), ("toggle", 0), ("next", 1)]
        for kind, k in names:
            cx = r.right - 78 + k * 34
            br = pygame.Rect(cx - 15, r.y + 78, 30, 28)
            if self.hover(br):
                fill_rr(s, br, (255, 255, 255, 36), 14)
            icon = ("pause" if info["playing"] else "play") if kind == "toggle" else kind
            self.ctrl_icon(s, icon, br.centerx, br.centery, (255, 255, 255))
            if self.click_in(br):
                m.cmd = kind
        if info["app"]:
            self.txt(s, info["app"], (r.right - 16, r.y + 12), 11, (130, 130, 136), False, "r")

    # ---------- barre du haut
    def draw_top(self, s, lut):
        a = self.ui_alpha
        if a < 0.02:
            return
        bar = self.bar
        bar.fill((0, 0, 0, 0))
        pap = self.cfg["paper"]
        ink = (28, 28, 30) if pap else (240, 240, 242)
        sub = (96, 96, 100) if pap else (150, 150, 156)
        if not pap:
            bar.blit(self.bar_bg, (0, 0))
        wlogo = self.txt(bar, "SpecGraph", (24, 15), 20, ink, True)
        self.txt(bar, VIZ[self.cfg['viz']][0], (24 + wlogo + 14, 21), 13, sub)
        live = float(self.last_levels.max()) > 0.08
        src = "SON DU PC" if self.cap.mode == "system" else "MICRO"
        if self.cfg["fps"]:
            src += f"  ·  {self.clock.get_fps():.0f} FPS"
        wt = self.txt(bar, src, (self.w - 118, 22), 12, sub if pap else (176, 176, 182), True, "r")
        dx = self.w - 118 - wt - 12
        pygame.draw.circle(bar, (self.ui if not pap else (28, 28, 30)) if self.cfg["mono"] and live else ((80, 230, 140) if live else (110, 110, 114)), (dx, 29), 4)
        if self.cfg["bpm"] and self.beat.bpm > 0:
            wb = self.txt(bar, f"{int(round(self.beat.bpm))} BPM", (dx - 20, 22), 12, self.ui, True, "r")
            pygame.draw.circle(bar, self.ui, (dx - 20 - wb - 12, 29), int(4 + 3 * self.beat.pulse))
        btns = [(pygame.Rect(self.w - 52, 12, 40, 40), "panel"), (pygame.Rect(self.w - 100, 12, 40, 40), "fs")]
        for r, kind in btns:
            hov = self.hover(r) and a > 0.3
            fill_rr(bar, r, ((0, 0, 0) if pap else (255, 255, 255)) + (40 if hov or (kind == "panel" and self.panel_open) else 16,), 20)
            cx, cy, col = r.centerx, r.centery, ink
            if kind == "panel":
                for yy, kx in ((cy - 7, cx - 4), (cy, cx + 5), (cy + 7, cx - 2)):
                    pygame.draw.line(bar, col, (cx - 10, yy), (cx + 10, yy), 2)
                    pygame.draw.circle(bar, col, (kx, yy), 3)
            else:
                for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                    x0, y0 = cx + sx * 9, cy + sy * 9
                    pygame.draw.line(bar, col, (x0, y0), (x0 - sx * 6, y0), 2)
                    pygame.draw.line(bar, col, (x0, y0), (x0, y0 - sy * 6), 2)
            if a > 0.3 and self.click_in(r):
                if kind == "panel":
                    self.panel_open = not self.panel_open
                else:
                    self.toggle_fs()
        bar.set_alpha(int(255 * a))
        s.blit(bar, (0, 0))

    # ---------- aide et notifications
    def draw_toast(self, s):
        if not self.toasts:
            return
        msg, until = self.toasts[-1]
        left = until - time.time()
        if left <= 0:
            self.toasts = []
            return
        wmsg = self.fonts.get(14).size(msg)[0] + 40
        glass(s, (self.w // 2 - wmsg // 2, 76, wmsg, 34), 17)
        self.txt(s, msg, (self.w // 2, 84), 14, (232, 232, 233), False, "c", int(255 * min(left * 2.5, 1)))

    def draw_help(self, s):
        rows = [("Tab / S", "Ouvrir ou fermer le panneau de réglages"),
                ("F / F11 / Alt+Entrée", "Plein écran (ou double-clic)"),
                ("W", "Mettre en fond d'écran (retour : icône près de l'horloge)"),
                ("H", "Masquer toute l'interface"),
                ("V / ← →", "Visualiseur suivant / précédent"),
                ("L", "Catalogue des styles (recherche, clic droit : favori)"),
                ("K", "Catalogue des thèmes de couleurs"),
                ("Souris", "Glisser : faire tourner le graphique · molette : zoom · 0 : réinitialiser"),
                ("R", "Visualiseur aléatoire"),
                ("C", "Palette de couleurs suivante"),
                ("A", "Mode auto (change tout seul)"),
                ("↑ ↓", "Sensibilité + / −"),
                ("Espace  N  P", "Lecture-pause, titre suivant, précédent"),
                ("I", "Afficher ou masquer la carte du média"),
                ("T", "Toujours au premier plan"),
                ("F12", "Capture d'écran (dossier Images/SpecGraph)"),
                ("F1", "Cette aide"),
                ("Échap", "Fermer / quitter le plein écran / quitter")]
        w_, h_ = 600, 104 + len(rows) * 28
        r = pygame.Rect((self.w - w_) // 2, max((self.h - h_) // 2, 8), w_, h_)
        self.dim.fill((0, 0, 0, 150))
        s.blit(self.dim, (0, 0))
        glass(s, r, 20)
        self.txt(s, "Raccourcis clavier", (r.x + 28, r.y + 20), 20, (255, 255, 255), True)
        for i, (k, d) in enumerate(rows):
            yy = r.y + 64 + i * 28
            self.txt(s, k, (r.x + 28, yy), 14, self.ui, True)
            self.txt(s, d, (r.x + 220, yy), 14, (225, 220, 240))
        self.txt(s, "Clique n'importe où pour fermer", (r.centerx, r.bottom - 26), 12, (160, 150, 195), False, "c")

    # ---------- bibliothèque de visualiseurs
    LIB_TW, LIB_TH = 208, 117

    def toggle_fav(self, i):
        favs, name = self.cfg["favs"], VIZ[i][0]
        if name in favs:
            favs.remove(name)
            self.toast("Retiré des favoris")
        else:
            favs.append(name)
            self.toast("Ajouté aux favoris")

    def rand_viz(self, silent=False):
        favs = self.cfg["favs"]
        pool = [i for i, (n, _) in enumerate(VIZ) if n in favs] or list(range(len(VIZ)))
        pool = [i for i in pool if i != self.cfg["viz"]] or pool
        self.cfg["viz"] = random.choice(pool)
        if not silent:
            self.toast(VIZ[self.cfg["viz"]][0])

    def lib_tabs(self):
        return ["Tous", "Favoris"] + LIB_CATS

    def lib_list(self):
        tabs = self.lib_tabs()
        cat = tabs[min(self.lib_cat, len(tabs) - 1)]
        favs = self.cfg["favs"]
        if cat == "Tous":
            out = list(range(len(VIZ)))
        elif cat == "Favoris":
            out = [i for i, (n, _) in enumerate(VIZ) if n in favs]
        else:
            out = [i for i in range(len(VIZ)) if VIZ_CATS[i] == cat]
        q = _norm(self.lib_q)
        if q:
            out = [i for i in out if all(w in _norm(VIZ[i][0] + " " + VIZ_CATS[i]) for w in q.split())]
        if self.lib_sort == 1:
            out.sort(key=lambda i: _norm(VIZ[i][0]))
        elif self.lib_sort == 2:
            out.sort(key=lambda i: _norm(VIZ[i][0]), reverse=True)
        return out

    def lib_lut(self):
        pal = self.cfg["pal"]
        if pal not in self.lib_luts:
            self.lib_luts[pal] = [tuple(pal_color(pal, k / 63, 0.0)) for k in range(64)]
        return self.lib_luts[pal]

    @staticmethod
    def fake_levels(t, nb=72):
        x = np.linspace(0, 1, nb)
        beat = max(0.0, math.sin(t * 6.0)) ** 6
        lv = 0.72 * (1 - x) ** 0.9 * (0.55 + 0.45 * np.sin(x * 17 - t * 4.0)) + 0.22 * beat * np.exp(-x * 4) + 0.08 * np.sin(x * 40 + t * 3) ** 2
        return np.clip(lv, 0, 1)

    def lib_ctx(self, w, h, lv, t, dt, st, hist, sph, wave, lut):
        ns = Ns(w=w, h=h, t=t, dt=dt, bass=float(lv[:max(len(lv) // 9, 2)].mean()), levels=lv,
                peaks=np.clip(lv + 0.05, 0, 1), hist=hist, sphist=sph, lutarr=np.array(lut, np.uint8),
                wave=wave, o=self.cfg, st=st, col=lambda v: lut[min(max(int(v * 63), 0), 63)])
        ns.m = int(w * 0.05)
        ns.W = w - ns.m * 2
        ns.top = int(h * 0.08)
        ns.bottom = int(h * 0.92)
        ns.H = ns.bottom - ns.top
        return ns

    def lib_render(self, i, live=False):
        """Miniature d'un visualiseur (données factices, ou audio réel pour la carte survolée)."""
        TW, TH, RW, RH = self.LIB_TW, self.LIB_TH, 320, 180
        lut = self.lib_lut()
        layer = pygame.Surface((RW, RH), pygame.SRCALPHA)
        base = pygame.Surface((RW, RH))
        base.fill((12, 12, 15))
        fn = VIZ[i][1]
        try:
            if live:
                idx, st = self.lib_live
                if idx != i:
                    st = {}
                    self.lib_live = (i, st)
                lv = np.asarray(self.last_levels, float)
                ns = self.lib_ctx(RW, RH, lv, self.t, 1 / 30, st, self.hist, self.sphist, self.cap.buf[-1024:].copy(), lut)
                fn(layer, ns)
            else:
                st = {}
                hist = deque([self.fake_levels(6.0 - k * 0.14) for k in range(30, 0, -1)], maxlen=30)
                sph = deque([self.fake_levels(6.0 - k * 0.03) for k in range(220, 0, -1)], maxlen=220)
                tt = np.arange(1024) / 44100
                for f in range(5):
                    t = 6.0 + f * 0.1
                    wave = (0.4 * np.sin(tt * 6.283 * 220 + t * 9) + 0.2 * np.sin(tt * 6.283 * 880)).astype(np.float32)
                    layer.fill((0, 0, 0, 0))
                    ns = self.lib_ctx(RW, RH, self.fake_levels(t), t, 0.1, st, hist, sph, wave, lut)
                    fn(layer, ns)
                    hist.append(ns.levels)
        except Exception:
            name = "lib:" + VIZ[i][0]
            if name not in self._errs:
                self._errs.add(name)
                log_exc(name)
        base.blit(layer, (0, 0))
        return pygame.transform.smoothscale(base, (TW, TH))

    def lib_mask(self, w, h, r=6):
        key = (w, h)
        m = self.lib_masks.get(key)
        if m is None:
            m = pygame.Surface((w, h), pygame.SRCALPHA)
            m.fill((255, 255, 255, 0))
            pygame.draw.rect(m, (255, 255, 255, 255), (0, 0, w, h), border_radius=r)
            self.lib_masks[key] = m
        return m

    def lib_tick(self, vis, t0):
        """Anime en direct les miniatures visibles (tourniquet, budget de temps par image)."""
        if self.lib_pal != (self.cfg["pal"], self.cfg["mono"], self.cfg["paper"]):
            self.lib_pal = (self.cfg["pal"], self.cfg["mono"], self.cfg["paper"])
            self.lib_luts.clear()
            self.lib_frames.clear()
            self.lib_states.clear()
        now = time.time()
        order = sorted(vis, key=lambda i: self.lib_last.get(i, 0.0))
        done = 0
        for i in order:
            if done > 0 and time.time() - t0 > 0.016:
                break
            last = self.lib_last.get(i, 0.0)
            if now - last < 1 / 18 and i in self.lib_frames:
                continue
            self.lib_last[i] = now
            self.lib_frames[i] = self.lib_live_frame(i, now - last if last else 1 / 30)
            done += 1
        if len(self.lib_states) > 48:  # on garde seulement les états récents
            for i in sorted(self.lib_states, key=lambda k: self.lib_last.get(k, 0.0))[:len(self.lib_states) - 40]:
                self.lib_states.pop(i, None)
                self.lib_frames.pop(i, None)

    def lib_live_frame(self, i, dt):
        RW, RH = 288, 162
        lut = self.lib_lut()
        stt = self.lib_states.get(i)
        if stt is None:
            hist = deque([self.fake_levels(self.t - k * 0.14) for k in range(30, 0, -1)], maxlen=30)
            sph = deque([self.fake_levels(self.t - k * 0.03) for k in range(220, 0, -1)], maxlen=220)
            stt = self.lib_states[i] = {"st": {}, "hist": hist, "sph": sph}
        lv = np.asarray(self.last_levels, float)
        if lv.size < 8 or lv.max() < 0.06:  # pas d'audio : signal de démonstration
            lv = self.fake_levels(self.t)
        tt = np.arange(1024) / 44100
        wave = (0.4 * np.sin(tt * 6.283 * 220 + self.t * 9) + 0.2 * np.sin(tt * 6.283 * 880)).astype(np.float32)
        layer = pygame.Surface((RW, RH), pygame.SRCALPHA)
        base = pygame.Surface((RW, RH))
        base.fill((12, 12, 15))
        try:
            ns = self.lib_ctx(RW, RH, lv, self.t, min(max(dt, 0.01), 0.1), stt["st"], stt["hist"], stt["sph"], wave, lut)
            VIZ[i][1](layer, ns)
            stt["hist"].append(ns.levels)
            stt["sph"].append(ns.levels)
        except Exception:
            name = "lib:" + VIZ[i][0]
            if name not in self._errs:
                self._errs.add(name)
                log_exc(name)
        base.blit(layer, (0, 0))
        if self.cfg["mono"]:
            base = pygame.transform.grayscale(base)
        if self.cfg["paper"]:
            inv = pygame.Surface(base.get_size())
            inv.fill((255, 255, 255))
            inv.blit(base, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
            base = inv
        return base

    def draw_themes(self, s, click):
        """Panneau latéral : catalogue de thèmes de couleurs (clic = appliquer, aperçu en direct derrière)."""
        c = self.cfg
        pw = min(450, self.w - 40)
        r = self.thm_rect = pygame.Rect(self.w - pw - 12, 64, pw, self.h - 76)
        glass(s, r, 18, (20, 20, 23, 250))
        ox, cw = r.x + 20, r.w - 40
        self.txt(s, "Thèmes de couleurs", (ox, r.y + 16), 19, (255, 255, 255), True)
        self.txt(s, "%d thèmes · clic : appliquer · C : suivant" % len(PALETTES), (ox, r.y + 42), 12, (140, 140, 146))
        rc = pygame.Rect(r.right - 20 - 32, r.y + 12, 32, 32)
        if self.card(s, rc, False, True):
            click = False
            self.thm_open = False
        pygame.draw.line(s, (235, 235, 238), (rc.centerx - 6, rc.centery - 6), (rc.centerx + 6, rc.centery + 6), 2)
        pygame.draw.line(s, (235, 235, 238), (rc.centerx - 6, rc.centery + 6), (rc.centerx + 6, rc.centery - 6), 2)
        tabs = ["Tous"] + PAL_CAT_LIST
        x, y = ox, r.y + 70
        f12 = self.fonts.get(12, True)
        for ti, name in enumerate(tabs):
            wl = f12.size(name)[0] + 22
            if x + wl > ox + cw:
                x, y = ox, y + 32
            chip = pygame.Rect(x, y, wl, 26)
            sel = ti == self.thm_cat
            fill_rr(s, chip, self.ui + (235,) if sel else ((255, 255, 255, 34) if self.hover(chip) else (255, 255, 255, 16)), 13)
            self.txt(s, name, (chip.centerx, chip.y + 5), 12, (24, 18, 8) if sel else (214, 214, 218), True, "c")
            if click and chip.collidepoint(self.mpos):
                self.thm_cat, self.thm_target, self.thm_scroll, click = ti, 0.0, 0.0, False
            x += wl + 6
        y += 38
        grid = pygame.Rect(ox, y, cw, r.bottom - 14 - y)
        cat = tabs[min(self.thm_cat, len(tabs) - 1)]
        items = [i for i in range(len(PALETTES)) if cat == "Tous" or PAL_CATS[i] == cat]
        gap = 10
        cols = 2
        cwid = (cw - gap) // cols
        ch_ = 84
        rows = (len(items) + cols - 1) // cols
        content = rows * (ch_ + gap)
        max_s = max(0.0, content - grid.h)
        if self.wheel and r.collidepoint(self.mpos):
            self.thm_target -= self.wheel * 70
        self.thm_target = min(max(self.thm_target, 0.0), max_s)
        self.thm_scroll += (self.thm_target - self.thm_scroll) * 0.3
        old = s.get_clip()
        s.set_clip(grid)
        fl = self.fake_levels(self.t * 0.8, 16)
        for k, i in enumerate(items):
            cr = pygame.Rect(grid.x + (k % cols) * (cwid + gap), int(grid.y + (k // cols) * (ch_ + gap) - self.thm_scroll), cwid, ch_)
            if cr.bottom < grid.y or cr.y > grid.bottom:
                continue
            hov = grid.collidepoint(self.mpos) and cr.collidepoint(self.mpos)
            pr = pygame.Rect(cr.x, cr.y, cr.w, 56)
            tops = pal_color(i, 0.15, self.t), pal_color(i, 0.6, self.t)
            pv = pygame.Surface(pr.size, pygame.SRCALPHA)
            pv.blit(vgrad(pr.w, pr.h, lerp((7, 7, 9), tops[0], 0.05), lerp((12, 12, 15), tops[1], 0.09)), (0, 0))
            nb = 16
            bw_ = (pr.w - 20) / nb
            for b_ in range(nb):
                hh = max(4, int(fl[b_] * (pr.h - 14)))
                col = pal_color(i, b_ / (nb - 1), self.t)
                pygame.draw.rect(pv, col, (int(10 + b_ * bw_), pr.h - 6 - hh, max(int(bw_ - 3), 2), hh), border_radius=2)
            pv.blit(rr_mask(pr.size, 6), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            s.blit(pv, pr.topleft)
            if i == c["pal"]:
                pygame.draw.rect(s, self.ui, pr.inflate(4, 4), 3, border_radius=6)
            elif hov:
                pygame.draw.rect(s, (255, 255, 255), pr.inflate(3, 3), 2, border_radius=6)
            self.txt(s, self.fit(PALETTES[i][0], 13, True, cr.w - 4), (cr.x + 2, cr.y + 60), 13, (240, 240, 242), True)
            if hov and click:
                c["pal"] = i
                click = False
        s.set_clip(old)
        if max_s > 0:
            th_ = max(30, int(grid.h * grid.h / content))
            ty = grid.y + int((grid.h - th_) * (self.thm_scroll / max_s))
            fill_rr(s, (grid.right + 6, ty, 4, th_), (255, 255, 255, 90), 2)

    def draw_lib(self, s, click, rclick):
        c = self.cfg
        t0 = time.time()
        if self.lib_pal != (c["pal"], c["mono"], c["paper"]):
            self.lib_pal = (c["pal"], c["mono"], c["paper"])
            self.lib_luts.clear()
            self.lib_cache.clear()
        self.dim.fill((0, 0, 0, 175))
        s.blit(self.dim, (0, 0))
        pw, ph = min(self.w - 40, 1260), self.h - 40
        r = pygame.Rect((self.w - pw) // 2, 20, pw, ph)
        glass(s, r, 6, (18, 18, 21, 252))
        ox, cw = r.x + 24, r.w - 48
        SB = 200  # largeur de la barre latérale
        self.txt(s, "Catalogue", (ox, r.y + 16), 22, (255, 255, 255), True)
        rc = pygame.Rect(r.right - 24 - 36, r.y + 14, 36, 36)
        if self.card(s, rc, False, True):
            click = False
            self.lib_open = False
        cx_, cy_ = rc.center
        pygame.draw.line(s, (235, 235, 238), (cx_ - 7, cy_ - 7), (cx_ + 7, cy_ + 7), 2)
        pygame.draw.line(s, (235, 235, 238), (cx_ - 7, cy_ + 7), (cx_ + 7, cy_ - 7), 2)
        # tri
        rs_ = pygame.Rect(rc.x - 10 - 170, r.y + 14, 170, 36)
        if self.button(s, rs_, SORTS[self.lib_sort], True):
            self.lib_sort = (self.lib_sort + 1) % len(SORTS)
            self.lib_target = self.lib_scroll = 0.0
            click = False
        # recherche
        sx = ox + SB + 16
        sr_ = pygame.Rect(sx, r.y + 14, rs_.x - 10 - sx, 36)
        fill_rr(s, sr_, (255, 255, 255, 30 if self.hover(sr_) else 20), 18)
        pygame.draw.rect(s, self.ui if self.lib_q else (255, 255, 255, 60), sr_, 1, border_radius=6)
        pygame.draw.circle(s, (200, 190, 225), (sr_.x + 22, sr_.centery - 1), 6, 2)
        pygame.draw.line(s, (200, 190, 225), (sr_.x + 26, sr_.centery + 3), (sr_.x + 31, sr_.centery + 8), 2)
        if self.lib_q:
            shown = self.fit(self.lib_q, 15, False, sr_.w - 70)
            self.txt(s, shown, (sr_.x + 42, sr_.y + 9), 15, (255, 255, 255))
            if int(time.time() * 2) % 2 == 0:
                cxw = self.fonts.get(15, False).size(shown)[0]
                pygame.draw.line(s, (255, 255, 255), (sr_.x + 44 + cxw, sr_.y + 9), (sr_.x + 44 + cxw, sr_.y + 27), 2)
        else:
            self.txt(s, "Rechercher un visualiseur…", (sr_.x + 42, sr_.y + 9), 15, (120, 120, 126))
        # barre latérale des catégories
        tabs, favs = self.lib_tabs(), c["favs"]
        sb = pygame.Rect(ox, r.y + 66, SB, r.bottom - 20 - (r.y + 66))
        fill_rr(s, sb, (255, 255, 255, 10), 14)
        self.txt(s, "Catégories", (sb.x + 16, sb.y + 12), 11, (130, 130, 136), True)
        ih = min(36, (sb.h - 44) // len(tabs))
        y = sb.y + 36
        f13 = self.fonts.get(13, True)
        for ti, name in enumerate(tabs):
            if name == "Tous":
                n = len(VIZ)
            elif name == "Favoris":
                n = sum(1 for v in VIZ if v[0] in favs)
            else:
                n = sum(1 for k in VIZ_CATS if k == name)
            row = pygame.Rect(sb.x + 8, y, SB - 16, ih - 2)
            sel = ti == self.lib_cat
            if sel:
                fill_rr(s, row, self.ui + (230,), 10)
            elif self.hover(row):
                fill_rr(s, row, (255, 255, 255, 26), 10)
            tc = (24, 18, 8) if sel else (214, 214, 218)
            self.txt(s, name, (row.x + 12, row.centery - 8), 13, tc, True)
            self.txt(s, str(n), (row.right - 12, row.centery - 8), 12, tc, False, "r")
            if click and row.collidepoint(self.mpos):
                self.lib_cat, self.lib_target, self.lib_scroll, click = ti, 0.0, 0.0, False
            y += ih
        y = r.y + 66
        gx = ox + SB + 16
        gw = cw - SB - 16
        grid = pygame.Rect(gx, y + 24, gw, r.bottom - 20 - y - 24)
        items = self.lib_list()
        gap = 18
        cols = 5 if gw >= 1000 else 4 if gw >= 760 else 3 if gw >= 520 else 2 if gw >= 340 else 1
        TW = (gw - gap * (cols - 1)) // cols
        TH = TW * 9 // 16
        card_h = TH + 52
        x0 = grid.x
        rows = (len(items) + cols - 1) // cols
        content = rows * (card_h + gap)
        max_s = max(0.0, content - grid.h)
        if self.wheel:
            self.lib_target -= self.wheel * 80
        self.lib_target = min(max(self.lib_target, 0.0), max_s)
        self.lib_scroll += (self.lib_target - self.lib_scroll) * min(1.0, 0.3)
        sc = self.lib_scroll
        self.txt(s, "%d résultat%s" % (len(items), "s" if len(items) > 1 else ""), (grid.x + 2, grid.y - 22), 12, (140, 140, 146))
        if not items:
            self.txt(s, "Aucun résultat." if (self.lib_q or self.lib_cat != 1) else "Aucun favori : clic droit sur un style (ou l'étoile) pour en ajouter.",
                     (grid.centerx, grid.centery - 10), 15, (150, 150, 156), False, "c")
        old = s.get_clip()
        s.set_clip(grid)
        in_grid = grid.collidepoint(self.mpos)
        vis = []
        for k, i in enumerate(items):
            col, row = k % cols, k // cols
            cr = pygame.Rect(x0 + col * (TW + gap), int(grid.y + row * (card_h + gap) - sc), TW, card_h)
            if cr.bottom < grid.y or cr.y > grid.bottom:
                continue
            vis.append((i, cr))
        self.lib_tick([i for i, _ in vis], t0)
        mask = self.lib_mask(TW, TH)
        for i, cr in vis:
            hov = in_grid and cr.collidepoint(self.mpos)
            tr = pygame.Rect(cr.x, cr.y, TW, TH)
            th = self.lib_frames.get(i)
            if th is not None:
                if th.get_size() != (TW, TH):
                    th = pygame.transform.smoothscale(th, (TW, TH))
                th = th.convert_alpha() if th.get_flags() & pygame.SRCALPHA == 0 else th
                th = th.copy()
                th.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                s.blit(th, tr.topleft)
            else:
                fill_rr(s, tr, (255, 255, 255, 12), 12)
            if i == c["viz"]:
                pygame.draw.rect(s, self.ui, tr.inflate(6, 6), 3, border_radius=6)
                bd = pygame.Rect(tr.x + 10, tr.y + 10, 66, 22)
                fill_rr(s, bd, self.ui + (240,) if self.cfg["mono"] else (70, 200, 120, 240), 11)
                self.txt(s, "Équipé", (bd.centerx, bd.y + 4), 12, (8, 30, 16), True, "c")
            elif hov:
                pygame.draw.rect(s, (255, 255, 255), tr.inflate(4, 4), 2, border_radius=6)
            self.txt(s, self.fit(VIZ[i][0], 15, True, TW - 4), (cr.x + 2, cr.y + TH + 9), 15, (240, 240, 242), True)
            self.txt(s, VIZ_CATS[i], (cr.x + 2, cr.y + TH + 30), 12, (130, 130, 136))
            fav = VIZ[i][0] in favs
            sr = pygame.Rect(tr.right - 36, tr.y + 8, 28, 28)
            if fav or hov:
                fill_rr(s, sr, (10, 6, 24, 170), 14)
                draw_star(s, sr.centerx, sr.centery + 1, 9, (255, 214, 90) if fav else (225, 215, 245), fav)
            if hov and click:
                if sr.collidepoint(self.mpos):
                    self.toggle_fav(i)
                else:
                    c["viz"] = i
                    self.lib_open = False
                    self.toast(VIZ[i][0])
                click = False
            elif hov and rclick:
                self.toggle_fav(i)
                rclick = False
        s.set_clip(old)
        if max_s > 0:  # barre de défilement
            th_ = max(30, int(grid.h * grid.h / content))
            ty = grid.y + int((grid.h - th_) * (sc / max_s))
            fill_rr(s, (grid.right + 8, ty, 4, th_), (255, 255, 255, 90), 2)
        if click and not r.collidepoint(self.mpos):
            self.lib_open = False

    # ---------- une image
    def step(self, dt):
        dt = min(dt, 0.1)
        self.t += dt
        self.events()
        c = self.cfg
        if self.fs_req:
            self.fs_req = False
            self.toggle_fs()
        if self.wall_req:
            self.wall_req = False
            self.toggle_wall()
        if self.wall and not self.update_wall():
            return
        if self.win.get_size() != self._wsz or c["quality"] != self._q:
            self.apply_size()
        if c["topmost"] != self._top and not self.wall:
            self._top = c["topmost"]
            try:
                win_topmost(self._top)
            except Exception:
                log_exc("toujours au premier plan")

        inf = self.media.info
        ttl = f"{inf['title']} – {inf['artist']} · SpecGraph" if inf["available"] and inf["title"] else "SpecGraph"
        if ttl != self.caption:
            self.caption = ttl
            pygame.display.set_caption(ttl)
            if inf["available"] and inf["title"]:
                self.splash_t = 6.0
        if self.media.art_id != self.art_id:
            self.art_id = self.media.art_id
            self.set_art(self.media.art_bytes)

        key = self.ana_params()
        if key != self.ana_key:
            self.ana_key, self.ana = key, Analyzer(*key)
            self.hist.clear()
            self.sphist.clear()
        lv, pk = self.ana.update(self.cap.buf.copy(), dt, c["gain"], 2.6 - 2.4 * c["smooth"], c["peak_fall"])
        self.last_levels = lv
        braw = float(lv[:max(len(lv) // 9, 2)].mean())
        self.bass += (braw - self.bass) * min(dt * 12, 1)
        self.beat.update(braw, time.time(), dt)
        self.frame += 1
        if self.frame % 2 == 0:
            self.hist.append(lv)
        self.sphist.append(lv)

        if c["auto"]:
            self.auto_t += dt
            if self.auto_t > 20:
                self.auto_t, self.auto_n = 0.0, self.auto_n + 1
                self.rand_viz(True)

        self.panel_t += (1 if self.panel_open else -1) * dt * 4
        self.panel_t = min(max(self.panel_t, 0.0), 1.0)
        self.splash_t = max(self.splash_t - dt, 0.0)
        idle = time.time() - self.last_move
        show_ui = self.hud and (not c["autohide"] or idle < 4 or self.panel_open)
        self.ui_alpha += ((1.0 if show_ui else 0.0) - self.ui_alpha) * min(dt * 8, 1)
        hide = self.fullscreen and idle > 3 and not self.panel_open
        if hide == self.cursor_visible:
            self.cursor_visible = not hide
            pygame.mouse.set_visible(self.cursor_visible)

        SH.mono = bool(c["mono"])
        tgt = np.array([pal_color(c["pal"], i / 63, self.t) for i in range(64)], dtype=np.float32)
        if self.lut_f is None:
            self.lut_f = tgt
        else:  # transition douce quand on change de palette
            self.lut_f += (tgt - self.lut_f) * min(dt * 5, 1)
        self.lutarr = SH.lutarr = self.lut_f.astype(np.uint8)
        lut = [tuple(r) for r in self.lutarr.tolist()]
        self.acc = lut[44]
        self.ui = (236, 236, 238) if c["mono"] else (232, 160, 64)

        s = self.screen
        self.tbg += dt * c["speed"]
        bg = self.bgs[c["bg"]]
        if c["bg"] != self.last_bg:  # fondu enchaîné entre deux fonds
            self.prev_bg, self.last_bg, self.bg_fade = self.last_bg, c["bg"], 1.0
        self.bg_fade = max(self.bg_fade - dt / 0.6, 0.0)
        bg.cols = (lerp((7, 7, 9), tuple(int(v) for v in self.lut_f[8]), 0.05),
                   lerp((12, 12, 15), tuple(int(v) for v in self.lut_f[36]), 0.09))
        self.safe(bg.draw, s, self.tbg, dt * c["speed"], self.bass)
        if self.bg_fade > 0:
            self.safe(self.bgs[self.prev_bg].draw, self.bgtmp, self.tbg, dt * c["speed"], self.bass)
            self.bgtmp.set_alpha(int(255 * ease(self.bg_fade)))
            s.blit(self.bgtmp, (0, 0))
        if c["beat_flash"] > 0.02 and self.beat.pulse > 0.02:
            f = self.beat.pulse * c["beat_flash"] * 0.3
            s.fill(tuple(int(v * f) for v in self.acc), special_flags=pygame.BLEND_RGB_ADD)
        dimv = int((1 - c["bright"]) * 255)
        if dimv > 4:
            self.dim.fill((0, 0, 0, dimv))
            s.blit(self.dim, (0, 0))
        if c["particles"]:
            self.parts.draw(self.psurf, dt, self.t, self.bass, self.beat.pulse, lut)
            s.blit(pygame.transform.smoothscale(self.psurf, (self.w, self.h)), (0, 0),
                   special_flags=pygame.BLEND_RGB_ADD)

        shift = self._shift = (self.PW + 12) * ease(self.panel_t)
        ns = Ns(w=self.w, h=self.h, t=self.t, bass=self.bass, levels=lv, peaks=pk, hist=self.hist,
                sphist=self.sphist, lutarr=self.lutarr, wave=self.cap.buf[-1024:].copy(), o=c, dt=dt, st=None,
                col=lambda v: lut[min(max(int(v * 63), 0), 63)])
        ns.m = int(self.w * 0.05)
        ns.W = int(self.w - ns.m * 2 - shift)
        ns.top = 96
        card_on = self.hud and c["media"]
        ns.bottom = max(min(bg.floor or int(self.h * 0.92), self.h - 160 if card_on else self.h - 50), ns.top + 120)
        ns.H = ns.bottom - ns.top

        if c["sym"] and c["viz"] in (0, 1, 2, 5):
            hl, hp = lv[::2], pk[::2]
            ns.levels, ns.peaks = np.concatenate((hl[::-1], hl)), np.concatenate((hp[::-1], hp))
        if c["viz"] != self.last_viz:
            self.prev_viz, self.last_viz, self.fade = self.last_viz, c["viz"], 1.0
            for k_ in [k_ for k_ in self.vst if k_ not in (self.prev_viz, c["viz"])]:
                del self.vst[k_]
        self.fade = max(self.fade - dt / 0.35, 0.0)
        self.layer.fill((0, 0, 0, 0))
        ns.st = self.vst.setdefault(c["viz"], {})
        if not self.vdrag and (abs(self.vvel[0]) > 0.02 or abs(self.vvel[1]) > 0.02):  # inertie après lancer
            VIEW["yaw"] += self.vvel[0] * dt
            VIEW["pitch"] = max(-1.4, min(1.4, VIEW["pitch"] + self.vvel[1] * dt))
            k_ = math.exp(-dt * 3.0)
            self.vvel = [self.vvel[0] * k_, self.vvel[1] * k_]
        self.update_icon(dt, lut)
        if not self.vdrag:  # rotation automatique douce (la souris reprend la main quand on glisse)
            VIEW["yaw"] += c["autorot"] * 0.45 * dt
        VIEW["used"] = False
        self.safe(VIZ[c["viz"]][1], self.layer, ns)
        if (not VIEW["used"] and VIZ_CATS[c["viz"]] in ("Radial", "Géométrie", "Particules", "Studio")
                and (abs(VIEW["yaw"]) > 0.004 or abs(VIEW["zoom"] - 1) > 0.01)):
            ar = pygame.Rect(ns.m, ns.top, ns.W, ns.H).clip(self.layer.get_rect())  # vue 2D : on tourne / zoome la zone
            if ar.w > 8 and ar.h > 8:
                part = self.layer.subsurface(ar).copy()
                rot = pygame.transform.rotozoom(part, -math.degrees(VIEW["yaw"]), VIEW["zoom"])
                self.layer.fill((0, 0, 0, 0), ar)
                old_ = self.layer.get_clip()
                self.layer.set_clip(ar)
                self.layer.blit(rot, rot.get_rect(center=ar.center))
                self.layer.set_clip(old_)
        if c["reflect"] and c["viz"] in (0, 2, 5):
            rh = min(int(ns.H * 0.32), self.h - ns.bottom - 2)
            if rh > 10:
                refl = pygame.transform.flip(self.layer.subsurface((0, ns.bottom - rh, self.w, rh)).copy(), False, True)
                refl.blit(self.refl_mask(self.w, rh), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
                self.layer.blit(refl, (0, ns.bottom + 2))
        if c["glow"] > 0.02 and not c["paper"]:  # sur fond blanc, l'inversion ferait des taches d'encre
            self.bloom(s, c["glow"])
        if self.fade > 0:  # fondu enchaîné entre deux visualiseurs
            self.layer2.fill((0, 0, 0, 0))
            ns.st = self.vst.setdefault(self.prev_viz, {})
            self.safe(VIZ[self.prev_viz][1], self.layer2, ns)
            self.layer2.set_alpha(int(255 * self.fade))
            self.layer.set_alpha(int(255 * (1 - self.fade)))
            s.blit(self.layer2, (0, 0))
        s.blit(self.layer, (0, 0))
        self.layer.set_alpha(255)
        self.draw_finish(s)
        self.post_mono(s)

        if self.shot_req:  # capture sans l'interface
            self.shot_req = False
            self.save_shot(s)

        help_click = False
        if self.help:
            help_click, self.mclick = self.mclick, False
        lib_click = lib_rclick = False
        if self.lib_open:  # la bibliothèque capte les clics
            lib_click, lib_rclick = self.mclick, self.rclick
            self.mclick = self.rclick = False
        thm_click = False
        if self.thm_open and self.mclick and self.thm_rect.collidepoint(self.mpos):
            thm_click, self.mclick = True, False
        if self.hud:
            if card_on:
                self.draw_media(s)
            self.draw_splash(s)
            self.draw_panel(s)
            self.draw_top(s, lut)
            self.draw_toast(s)
            if self.cap.error:
                self.txt(s, "Aucun périphérique audio : " + self.cap.error[:70], (24, self.h - 22), 12, (255, 120, 120))
        if self.thm_open:
            self.draw_themes(s, thm_click)
        elif self.thm_rect.w:
            self.thm_rect = pygame.Rect(0, 0, 0, 0)
        if self.lib_open:
            self.draw_lib(s, lib_click, lib_rclick)
        if self.help:
            self.draw_help(s)
            if help_click:
                self.help = False

        if self.mclick:  # clic non consommé : double-clic = plein écran
            now = time.time()
            if now - self.last_click < 0.35:
                self.fs_req = True
                self.last_click = 0
            else:
                self.last_click = now
        if self.rs != 1.0:
            try:
                pygame.transform.smoothscale(self.screen, self._wsz, self.win)
            except Exception:
                self.win.blit(pygame.transform.smoothscale(self.screen, self._wsz), (0, 0))
        pygame.display.flip()

    def update_icon(self, dt, lut):
        """Icône de la barre des tâches animée : les barres suivent la musique et la palette."""
        self.icon_t = getattr(self, "icon_t", 0.0) + dt
        if self.icon_t < 0.11 or self.wall or not self.cfg.get("anim_icon", True):
            return
        self.icon_t = 0.0
        try:
            n = 8
            lv = np.asarray(self.last_levels, float)
            if lv.size < n or lv.max() < 0.04:  # silence : petite vague au repos
                vals = [0.22 + 0.12 * math.sin(self.t * 2.0 + i * 0.8) for i in range(n)]
            else:
                idx = np.linspace(0, lv.size - 1, n).astype(int)
                vals = [min(1.0, float(lv[max(j - 1, 0):j + 2].max()) * 1.05 + 0.08) for j in idx]
            sm = getattr(self, "icon_vals", vals)
            sm = [a + (b - a) * 0.6 for a, b in zip(sm, vals)]
            self.icon_vals = sm
            S = 64
            ic = pygame.Surface((S, S), pygame.SRCALPHA)
            pygame.draw.rect(ic, (26, 26, 29), (0, 0, S, S), border_radius=10)
            pul = min(self.beat.pulse, 1.0)
            if pul > 0.05:
                pygame.draw.rect(ic, self.acc + (int(170 * pul),), (0, 0, S, S), 3, border_radius=10)
            bw, gap, m = 5, 2, 6
            for i, v in enumerate(sm):
                h = max(4, int(v * (S - 2 * m - 4)))
                col = lut[min(int(i / (n - 1) * 63), 63)]
                x = m + i * (bw + gap) + 1
                pygame.draw.rect(ic, col, (x, S - m - h, bw, h), border_radius=2)
                pygame.draw.rect(ic, lerp(col, (255, 255, 255), 0.55), (x, S - m - h, bw, 2), border_radius=1)
            pygame.display.set_icon(ic)
        except Exception:
            self.cfg["anim_icon"] = False
            log_exc("icône animée")

    @staticmethod
    def _gain(g, k):
        """Multiplie une petite surface par k (>1 par additions successives)."""
        if k <= 1.0:
            o = g.copy()
            o.fill((int(255 * max(k, 0)),) * 3, special_flags=pygame.BLEND_RGB_MULT)
            return o
        o = g.copy()
        for _ in range(int(k) - 1):
            o.blit(g, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        fr = k - int(k)
        if fr > 0.05:
            t = g.copy()
            t.fill((int(255 * fr),) * 3, special_flags=pygame.BLEND_RGB_MULT)
            o.blit(t, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        return o

    def bloom(self, s, gl):
        """Lueur cinéma : 5 niveaux de flou en cascade (serré -> très large) + traînée horizontale."""
        w, h = self.w, self.h
        sizes, g = [], self.layer
        levels = []
        for div in (6, 12, 24, 48, 96):
            sz = (max(w // div, 4), max(h // div, 4))
            g = pygame.transform.smoothscale(g, sz)
            levels.append(g)
        wts = [0.45 + gl * 0.8, 0.55 + gl * 1.1, 0.55 + gl * 1.3, 0.55 + gl * 1.5, 0.5 + gl * 1.6]
        acc = None
        for g, k in zip(reversed(levels), reversed(wts)):  # du plus flou au plus net
            cur = self._gain(g, k)
            if acc is not None:
                up = pygame.transform.smoothscale(acc, g.get_size())
                cur.blit(up, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            acc = cur
        s.blit(pygame.transform.smoothscale(acc, (w, h)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        if gl > 0.45:  # traînée anamorphique horizontale sur les zones les plus brillantes
            g8 = levels[1]
            st = pygame.transform.smoothscale(g8, (g8.get_width(), max(g8.get_height() // 7, 2)))
            st = self._gain(st, 0.6 + gl * 1.4)
            s.blit(pygame.transform.smoothscale(st, (w, h)), (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def post_mono(self, s):
        """Noir et blanc intégral (et fond blanc « papier » par inversion) appliqués à la scène, pas à l'interface."""
        c = self.cfg
        if c["mono"]:
            try:
                s.blit(pygame.transform.grayscale(s), (0, 0))
            except Exception:
                arr = pygame.surfarray.pixels3d(s)
                g = (arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114).astype(np.uint8)
                arr[:, :, 0] = arr[:, :, 1] = arr[:, :, 2] = g
                del arr
        if c["paper"]:
            inv = pygame.Surface(s.get_size())
            inv.fill((255, 255, 255))
            inv.blit(s, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
            s.blit(inv, (0, 0))

    def draw_finish(self, s):
        if self.cfg["paper"]:
            return
        k = self.cfg["cine"]
        if k <= 0.02:
            return
        self.vign.set_alpha(int(255 * k))
        s.blit(self.vign, (0, 0))

    def draw_splash(self, s):
        inf = self.media.info
        if self.splash_t <= 0 or not self.cfg["splash"] or not inf["available"]:
            return
        a = max(min((6.0 - self.splash_t) / 0.8, self.splash_t / 1.2, 1.0), 0.0)
        cx, y = int((self.w - self._shift) / 2), int(self.h * 0.12)
        title = self.fit(inf["title"], 44, True, int(self.w * 0.7))
        for dx, dy, col, al in ((3, 3, (0, 0, 0), 0.55), (0, 0, (255, 255, 255), 1.0)):
            self.txt(s, title, (cx + dx, y + dy), 44, col, True, "c", int(255 * a * al))
        if inf["artist"]:
            self.txt(s, inf["artist"], (cx, y + 62), 18, (235, 235, 235), True, "c", int(235 * a))
        fill_rr(s, (cx - 30, y + 92, 60, 3), self.ui + (int(255 * a),), 2)

    def shutdown(self):
        try:
            if self.wall:
                self.leave_wall()
        except Exception:
            log_exc("fond d'écran")
        try:
            if self.fullscreen:
                win_fullscreen(False, self._fs_state)
        except Exception:
            pass
        try:
            pygame.mouse.set_visible(True)
        except Exception:
            pass
        try:
            self.cfg["mode"] = self.cap.mode
            with open(CONFIG, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f)
        except Exception:
            pass
        self.cap.running = self.media.running = False
        pygame.quit()

    def run(self):
        fails = 0
        while self.running:
            try:
                self.step(self.clock.tick((30, 60, 120)[self.cfg["fps_cap"] % 3]) / 1000)
                fails = 0
            except Exception:
                log_exc("boucle principale")
                fails += 1
                if fails > 20:
                    break
                time.sleep(0.05)
        self.shutdown()


if __name__ == "__main__":
    app = App()
    app.wall_req = "--wallpaper" in sys.argv[1:]  # pratique dans un raccourci de démarrage
    app.run()
