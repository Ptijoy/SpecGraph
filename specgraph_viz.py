# by Ptijoy
"""
SpecGraph - bibliothèque de visualiseurs (plus de 200).

Toutes les implémentations sont originales ; elles s'inspirent de grands classiques
(pulsar de Joy Division, Lissajous, spirographe, attracteur de Lorenz, pluie Matrix,
métaballes, VU-mètres...). Chaque visualiseur est une fonction f(surface, contexte).
Le contexte (c) fournit : levels, peaks, hist, sphist, wave, t, dt, bass, col(v), lutarr,
m, W, top, bottom, H, o (réglages) et st (dictionnaire d'état propre au visualiseur).
"""
import copy
import math
import random

import numpy as np
import pygame

TAU = math.pi * 2
PHI = (1 + 5 ** 0.5) / 2
REG = []
# Vue utilisateur (glisser à la souris) : rotation / inclinaison / zoom appliqués par cam()
VIEW = {"yaw": 0.0, "pitch": 0.0, "zoom": 1.0, "used": False}


def add(name, cat, fn):
    REG.append((name, cat, fn))


# --------------------------------------------------------------------------
# Utilitaires
# --------------------------------------------------------------------------
def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def tint(col, k):
    return lerp(col, (255, 255, 255), k)


def shade(col, k):
    return tuple(max(0, min(255, int(v * k))) for v in col)


def rgba(col, a):
    return (int(col[0]), int(col[1]), int(col[2]), max(0, min(255, int(a))))


def geo(c):
    return c.m + c.W / 2, (c.top + c.bottom) / 2, min(c.W, c.H) / 2


def bnd(c, n, src=None):
    a = c.levels if src is None else src
    if len(a) == n:
        return np.asarray(a, float)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)


def thirds(c):
    lv = c.levels
    n = len(lv)
    return float(lv[:n // 4].mean()), float(lv[n // 4:n * 5 // 8].mean()), float(lv[n * 5 // 8:].mean())


def wv(c, n):
    w = c.wave
    return w[np.linspace(0, len(w) - 1, n).astype(int)].astype(float)


def smooth(a, k=5):
    a = np.asarray(a, float)
    if k <= 1:
        return a
    ker = np.hanning(k + 2)[1:-1]
    ker /= ker.sum()
    pad = np.pad(a, k, mode="edge")
    return np.convolve(pad, ker, mode="same")[k:-k]


def curve(c, a, n=None, k=5):
    n = n or max(int(c.W / 4), 8)
    a = smooth(a, k)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)


def onbeat(c):
    st = c.st
    b = float(c.levels[:max(len(c.levels) // 9, 2)].mean())
    avg = st.get("_avg", b)
    st["_avg"] = avg * 0.93 + b * 0.07
    hit = b > avg * 1.25 + 0.05 and c.t - st.get("_bt", -9) > 0.22
    if hit:
        st["_bt"] = c.t
    return hit


def dot(s, col, x, y, r):
    pygame.draw.circle(s, col, (int(x), int(y)), max(int(r), 1))


def line(s, col, pts, w=2, closed=False):
    if isinstance(pts, np.ndarray):
        pts = pts.tolist()
    if len(pts) >= 2:
        pygame.draw.lines(s, col, closed, pts, w)


def poly(s, col, pts, w=0):
    if isinstance(pts, np.ndarray):
        pts = pts.tolist()
    if len(pts) >= 3:
        pygame.draw.polygon(s, col, pts, w)


def posfn(col):
    return lambda t: lerp(shade(col, .55), tint(col, .5), min(max(t, 0), 1))


def rot3(p, ax=0.0, ay=0.0, az=0.0):
    cx_, sx_ = math.cos(ax), math.sin(ax)
    cy_, sy_ = math.cos(ay), math.sin(ay)
    cz_, sz_ = math.cos(az), math.sin(az)
    rx = np.array([[1, 0, 0], [0, cx_, -sx_], [0, sx_, cx_]])
    ry = np.array([[cy_, 0, sy_], [0, 1, 0], [-sy_, 0, cy_]])
    rz = np.array([[cz_, -sz_, 0], [sz_, cz_, 0], [0, 0, 1]])
    return p @ (rz @ ry @ rx).T


def cam(c, pts, tilt=0.0, yaw=0.0, roll=0.0, dist=3.2, sc=0.62, ox=0.0, oy=0.0):
    """Projection en perspective : renvoie (points écran Nx2, profondeur Nx)."""
    cx, cy, _ = geo(c)
    VIEW["used"] = True
    tilt += VIEW["pitch"]
    yaw += VIEW["yaw"]
    sc = sc * VIEW["zoom"]
    p = rot3(np.asarray(pts, float), tilt, yaw, roll)
    z = p[:, 2] + dist
    f = min(c.W, c.H) * sc / np.maximum(z, 0.15)
    return np.stack([cx + ox + p[:, 0] * f, cy + oy - p[:, 1] * f], 1), z


def depth_a(z, near, far):
    return int(max(0.0, min(1.0, (far - z) / max(far - near, 1e-3))) * 235) + 20


# --------------------------------------------------------------------------
# BARRES  (formes + dispositions)
# --------------------------------------------------------------------------
def bar_shape(s, shape, bx, by, dx, dy, length, bw, cfn, full):
    """Barre partant de (bx,by) dans la direction unitaire (dx,dy)."""
    if length < 2:
        return
    nx, ny = -dy, dx
    hw = bw / 2

    def P(u, w):
        return (bx + dx * u + nx * w, by + dy * u + ny * w)

    top = cfn(min(length / full, 1))
    if shape == "block":
        pygame.draw.polygon(s, top, [P(0, -hw), P(0, hw), P(length, hw), P(length, -hw)])
    elif shape == "round":
        r = max(int(hw), 1)
        a, b = P(r, 0), P(max(length - r, r), 0)
        pygame.draw.line(s, top, a, b, max(int(bw), 2))
        for q in (a, b):
            pygame.draw.circle(s, top, (int(q[0]), int(q[1])), r)
    elif shape == "thin":
        a, b = P(0, 0), P(length, 0)
        pygame.draw.line(s, top, a, b, max(int(bw * .22), 2))
        pygame.draw.circle(s, tint(top, .6), (int(b[0]), int(b[1])), max(int(bw * .4), 2))
    elif shape == "dots":
        step, r, u = max(bw * 1.25, 4), max(int(hw * .8), 1), hw
        while u < length:
            q = P(u, 0)
            pygame.draw.circle(s, cfn(u / full), (int(q[0]), int(q[1])), r)
            u += step
    elif shape == "diamonds":
        step, u = max(bw * 1.3, 5), hw
        while u < length:
            pygame.draw.polygon(s, cfn(u / full), [P(u - hw, 0), P(u, hw), P(u + hw, 0), P(u, -hw)])
            u += step
    elif shape == "outline":
        pygame.draw.polygon(s, top, [P(0, -hw), P(0, hw), P(length, hw), P(length, -hw)], 2)
    elif shape == "grad":
        u = 0.0
        while u < length:
            e = min(u + 5, length)
            pygame.draw.polygon(s, cfn(u / full), [P(u, -hw), P(u, hw), P(e, hw), P(e, -hw)])
            u += 4
    elif shape == "segm":
        seg = max(bw * .55, 5)
        gap = max(seg * .3, 2)
        u = 0.0
        while u < length:
            e = min(u + seg, length)
            pygame.draw.polygon(s, cfn(u / full), [P(u, -hw), P(u, hw), P(e, hw), P(e, -hw)])
            u += seg + gap
    elif shape == "capsule":
        r = max(int(hw), 1)
        a, b = P(r, 0), P(max(full - r, r), 0)
        pygame.draw.line(s, shade(top, .2), a, b, max(int(bw), 2))
        for q in (a, b):
            pygame.draw.circle(s, shade(top, .2), (int(q[0]), int(q[1])), r)
        b2 = P(max(length - r, r), 0)
        pygame.draw.line(s, top, a, b2, max(int(bw), 2))
        for q in (a, b2):
            pygame.draw.circle(s, top, (int(q[0]), int(q[1])), r)
    elif shape == "pixel":
        sz, u = max(bw, 4), 0.0
        while u < length:
            pygame.draw.polygon(s, cfn(u / full), [P(u + 1, -hw + 1), P(u + 1, hw - 1), P(u + sz - 1, hw - 1), P(u + sz - 1, -hw + 1)])
            u += sz
    elif shape == "bubbles":
        u = hw
        while u < length:
            q = P(u, 0)
            pygame.draw.circle(s, cfn(u / full), (int(q[0]), int(q[1])), max(int(hw * (.35 + .65 * u / length)), 1), 2)
            u += hw * 1.5
    elif shape == "comb":
        k = max(int(bw // 3), 2)
        for j in range(k):
            w_ = -hw + (j + .5) * bw / k
            pygame.draw.line(s, cfn(.3 * j / k + .7 * length / full), P(0, w_), P(length, w_), 1)
    elif shape == "arch":
        r = max(int(hw), 1)
        pygame.draw.polygon(s, top, [P(0, -hw), P(0, hw), P(max(length - r, 0), hw), P(max(length - r, 0), -hw)])
        q = P(max(length - r, 0), 0)
        pygame.draw.circle(s, tint(top, .25), (int(q[0]), int(q[1])), r)
    elif shape == "tri":
        pygame.draw.polygon(s, top, [P(0, -hw), P(0, hw), P(length, 0)])


def bar_geoms(layout, i, nb, width, c, cx, cy):
    out = []
    if layout in ("bottom", "top", "center", "wavy", "stair", "slant", "split"):
        slot = c.W / (nb * (2 if layout == "split" else 1))
        bw = max(slot * width, 2)
        xs = [c.m + (i + .5) * slot] if layout != "split" else [cx - (i + .5) * slot, cx + (i + .5) * slot]
        for x in xs:
            if layout in ("bottom", "split"):
                out.append((x, c.bottom, 0, -1, c.H * .95, bw))
            elif layout == "top":
                out.append((x, c.top, 0, 1, c.H * .95, bw))
            elif layout == "center":
                out.append((x, cy, 0, -1, c.H * .48, bw))
                out.append((x, cy, 0, 1, c.H * .48, bw))
            elif layout == "wavy":
                y0 = c.bottom - c.H * .25 + math.sin(i * .22 + c.t * 1.6) * c.H * .08
                out.append((x, y0, 0, -1, c.H * .62, bw))
            elif layout == "stair":
                out.append((x, c.bottom - (i / nb) * c.H * .42, 0, -1, c.H * .55, bw))
            else:
                out.append((x, c.bottom, .34, -.94, c.H * .9, bw))
    else:
        slot = c.H / nb
        bw = max(slot * width, 2)
        y = c.top + (i + .5) * slot
        if layout == "hleft":
            out.append((c.m, y, 1, 0, c.W * .95, bw))
        elif layout == "hright":
            out.append((c.m + c.W, y, -1, 0, c.W * .95, bw))
        else:
            out.append((cx, y, 1, 0, c.W * .48, bw))
            out.append((cx, y, -1, 0, c.W * .48, bw))
    return out


def bars_fn(layout, shape, nb=64, width=.75, cmode="h", trail=False):
    def f(s, c):
        lv = bnd(c, nb)
        old = bnd(c, nb, c.hist[-7]) if (trail and len(c.hist) > 7) else None
        cx, cy, _ = geo(c)
        for i in range(nb):
            cfn = c.col if cmode == "h" else posfn(c.col(i / max(nb - 1, 1)))
            for bx, by, dx, dy, full, bw in bar_geoms(layout, i, nb, width, c, cx, cy):
                if old is not None:
                    bar_shape(s, "thin", bx, by, dx, dy, old[i] * full, bw, lambda t: shade(cfn(t), .45), full)
                bar_shape(s, shape, bx, by, dx, dy, lv[i] * full, bw, cfn, full)
    return f


for _n, _l, _sh, _nb, _w, _cm, _tr in [
    ("Barres classiques", "bottom", "block", 64, .75, "h", False),
    ("Barres suspendues", "top", "block", 64, .75, "h", False),
    ("Barres centrées", "center", "round", 56, .75, "h", False),
    ("Piliers arrondis", "bottom", "round", 40, .8, "h", False),
    ("Fils fins", "bottom", "thin", 96, .9, "h", False),
    ("Colonnes de points", "bottom", "dots", 48, .75, "h", False),
    ("Colonnes de losanges", "bottom", "diamonds", 40, .75, "h", False),
    ("Barres contour", "bottom", "outline", 48, .75, "pos", False),
    ("Barres dégradées", "bottom", "grad", 56, .85, "h", False),
    ("Barres LED segmentées", "bottom", "segm", 48, .75, "h", False),
    ("Capsules", "bottom", "capsule", 32, .7, "pos", False),
    ("Matrice de pixels", "bottom", "pixel", 32, .85, "h", False),
    ("Bulles montantes", "bottom", "bubbles", 40, .75, "pos", False),
    ("Peignes", "bottom", "comb", 48, .9, "pos", False),
    ("Arches", "bottom", "arch", 36, .8, "pos", False),
    ("Pics triangulaires", "bottom", "tri", 48, .9, "pos", False),
    ("Barres horizontales", "hleft", "round", 32, .75, "pos", False),
    ("Barres horizontales centrées", "hcenter", "block", 40, .75, "h", False),
    ("Barres inversées", "hright", "segm", 32, .75, "h", False),
    ("Barres miroir central", "split", "round", 48, .75, "pos", False),
    ("Barres sur vague", "wavy", "thin", 72, .9, "pos", False),
    ("Escalier sonore", "stair", "block", 40, .8, "pos", False),
    ("Barres penchées", "slant", "round", 48, .7, "pos", False),
    ("Colonnes de points miroir", "center", "dots", 44, .75, "h", False),
    ("Barres à traînée", "bottom", "round", 48, .75, "pos", True),
    ("Fils à traînée", "bottom", "thin", 80, .9, "h", True),
]:
    add(_n, "Barres", bars_fn(_l, _sh, _nb, _w, _cm, _tr))


# --------------------------------------------------------------------------
# RADIAL
# --------------------------------------------------------------------------
def radial_fn(mode, n=72, shape="thin", inward=False, half=False, k=6, spin=.2, folds=12, fill=True):
    def f(s, c):
        cx, cy, R = geo(c)
        lv = bnd(c, n)
        a0 = c.t * spin
        bass, mid, hi = thirds(c)
        cfn = c.col
        if half:
            cy += R * .5
            R *= 1.25
        if mode == "rays":
            span = math.pi if half else TAU
            r0 = R * (.3 + .05 * bass)
            rb = R * .95 if inward else r0
            full = R * .62 if inward else R - r0
            bw = max(span * rb / n * .7, 2)
            for i in range(n):
                a = (-math.pi + (i + .5) / n * span) if half else (a0 + (i + .5) / n * span)
                dx, dy = math.cos(a), math.sin(a)
                bx, by = cx + dx * rb, cy + dy * rb
                if inward:
                    dx, dy = -dx, -dy
                bar_shape(s, shape, bx, by, dx, dy, float(lv[i]) * full, bw, cfn, full)
        elif mode == "blob":
            r0 = R * .35
            lvc = smooth(np.concatenate((lv, lv, lv)), 5)[n:2 * n]
            ang = a0 + (np.arange(n) + .5) / n * TAU
            rr = r0 + lvc * R * .6
            pts = np.stack([cx + np.cos(ang) * rr, cy + np.sin(ang) * rr], 1)
            col = cfn(.55)
            if fill:
                poly(s, rgba(col, 90), pts)
                line(s, tint(col, .4), pts, 3, True)
            else:
                rr2 = r0 + lvc * R * .3
                pts2 = np.stack([cx + np.cos(ang) * rr2, cy + np.sin(ang) * rr2], 1)
                line(s, tint(col, .4), pts, 3, True)
                line(s, cfn(.9), pts2, 2, True)
                pygame.draw.circle(s, shade(col, .6), (int(cx), int(cy)), int(r0), 1)
        elif mode == "spiral":
            m_ = n * 3
            prev = None
            for j in range(m_):
                u = j / m_
                a = u * 4 * TAU + a0
                r = R * (.1 + .85 * u) + float(lv[min(int(u * n), n - 1)]) * R * .16
                p = (cx + math.cos(a) * r, cy + math.sin(a) * r)
                if prev:
                    pygame.draw.line(s, cfn(u), prev, p, 3)
                prev = p
        elif mode == "double":
            r1 = R * .55
            full = R * .4
            bw = max(TAU * r1 / n * .7, 2)
            for i in range(n):
                a = a0 + (i + .5) / n * TAU
                dx, dy = math.cos(a), math.sin(a)
                bar_shape(s, "round", cx + dx * r1, cy + dy * r1, dx, dy, float(lv[i]) * full, bw, cfn, full)
                bar_shape(s, "round", cx + dx * r1, cy + dy * r1, -dx, -dy, float(lv[i]) * full * .8, bw, lambda t: cfn(.2 + .5 * t), full)
        elif mode == "petals":
            m_ = 260
            th = np.linspace(0, TAU, m_, endpoint=False)
            v = np.interp((th / TAU * (n - 1)), np.arange(n), lv)
            v = .5 * (v + v[::-1])
            rr = R * (.2 + .75 * (.25 + .75 * v) * np.abs(np.cos(k * (th + a0) / 2)))
            pts = np.stack([cx + np.cos(th) * rr, cy + np.sin(th) * rr], 1)
            poly(s, rgba(cfn(.5), 70), pts)
            line(s, cfn(.9), pts, 3, True)
        elif mode == "gear":
            teeth = 28
            r_in = R * .55
            pts = []
            for i in range(teeth):
                a = a0 + i / teeth * TAU
                w = TAU / teeth * .5
                v = float(lv[int(i / teeth * (n - 1))])
                ro = r_in + R * (.05 + v * .38)
                for aa, rr in ((a - w * .5, r_in), (a - w * .32, ro), (a + w * .32, ro), (a + w * .5, r_in)):
                    pts.append((cx + math.cos(aa) * rr, cy + math.sin(aa) * rr))
            poly(s, rgba(cfn(.5), 60), pts)
            line(s, cfn(.85), pts, 3, True)
            pygame.draw.circle(s, cfn(.3), (int(cx), int(cy)), int(r_in * .45), 3)
        elif mode == "star":
            pts = []
            for i in range(n):
                a = a0 + i / n * TAU
                v = float(lv[i])
                pts.append((cx + math.cos(a) * R * (.3 + .65 * v), cy + math.sin(a) * R * (.3 + .65 * v)))
                a2 = a + TAU / n * .5
                pts.append((cx + math.cos(a2) * R * .22, cy + math.sin(a2) * R * .22))
            poly(s, rgba(cfn(.6), 70), pts)
            line(s, cfn(.95), pts, 2, True)
        elif mode == "rings":
            m_ = 18
            for j in range(m_):
                v = float(lv[min(int(j / m_ * n), n - 1)])
                pygame.draw.circle(s, cfn(v), (int(cx), int(cy)), max(int(R * (.1 + .88 * j / m_)), 2), int(2 + v * 11))
        elif mode == "pulse":
            for q, v in enumerate((bass, mid, hi)):
                r = R * (.25 + q * .22 + v * .45)
                pygame.draw.circle(s, rgba(cfn(.3 + q * .3), 70), (int(cx), int(cy)), int(r))
                pygame.draw.circle(s, cfn(.4 + q * .3), (int(cx), int(cy)), int(r), 3)
        elif mode == "radar":
            sweep = (c.t * 1.3) % TAU
            for q in (.33, .66, 1.0):
                pygame.draw.circle(s, rgba(cfn(.4), 90), (int(cx), int(cy)), int(R * q * .95), 1)
            for j in range(4):
                a = j * math.pi / 2
                pygame.draw.line(s, rgba(cfn(.4), 70), (cx, cy), (cx + math.cos(a) * R * .95, cy + math.sin(a) * R * .95), 1)
            for j in range(26):
                a = sweep - j * .035
                pygame.draw.line(s, rgba(cfn(.8), 255 * (1 - j / 26)), (cx, cy), (cx + math.cos(a) * R * .95, cy + math.sin(a) * R * .95), 3)
            for i in range(n):
                v = float(lv[i])
                if v > .3:
                    a = (i + .5) / n * TAU
                    br = max(0.0, 1 - ((sweep - a) % TAU) / TAU * 1.4)
                    if br > .02:
                        r = R * (.15 + .8 * v)
                        dot(s, rgba(tint(cfn(v), .3), 255 * br), cx + math.cos(a) * r, cy + math.sin(a) * r, 3 + 6 * v)
        elif mode == "mandala":
            m_ = 16
            for j in range(folds):
                a = j * TAU / folds + a0 * .3
                for i in range(m_):
                    r = R * (.12 + .85 * i / m_)
                    w = (.5 * TAU / folds) * (.25 + .75 * float(lv[int(i / m_ * (n - 1))]))
                    p1 = (cx + math.cos(a - w) * r, cy + math.sin(a - w) * r)
                    p2 = (cx + math.cos(a + w) * r, cy + math.sin(a + w) * r)
                    pygame.draw.line(s, cfn(i / m_), p1, p2, 2)
        elif mode == "orbits":
            m_ = 24
            for j in range(m_):
                r = R * (.12 + .86 * j / m_)
                v = float(lv[min(int(j / m_ * n), n - 1)])
                pygame.draw.circle(s, rgba(cfn(.3), 60), (int(cx), int(cy)), int(r), 1)
                a = c.t * (.4 + 1.8 * v) * (1 if j % 2 else -1) + j
                dot(s, cfn(v), cx + math.cos(a) * r, cy + math.sin(a) * r, 3 + 8 * v)
        elif mode == "sunflower":
            N = 260
            for i in range(N):
                r = R * .95 * math.sqrt(i / N)
                a = i * 2.39996 + a0
                v = float(lv[int(i / N * (n - 1))])
                dot(s, cfn(.2 + .8 * v), cx + math.cos(a) * r, cy + math.sin(a) * r, 1.5 + v * 7)
        elif mode == "logspiral":
            pts = []
            for j in range(420):
                th = j / 420 * 4 * math.pi
                v = float(lv[min(int(j / 420 * n), n - 1)])
                r = R * .05 * math.exp(.24 * th) * (1 + .35 * v)
                pts.append((cx + math.cos(th + a0) * r, cy + math.sin(th + a0) * r))
            line(s, cfn(.9), pts, 3)
            line(s, rgba(cfn(.4), 120), [(x * .94 + cx * .06, y * .94 + cy * .06) for x, y in pts], 2)
        elif mode == "hexrings":
            m_ = 10
            for j in range(m_):
                v = float(lv[min(int(j / m_ * n), n - 1)])
                r = R * (.1 + .88 * j / m_) * (1 + .12 * v)
                ph = a0 * (1 if j % 2 else -1) + j * .2
                line(s, cfn(.2 + .8 * v), [(cx + math.cos(ph + q * TAU / 6) * r, cy + math.sin(ph + q * TAU / 6) * r) for q in range(6)], 2, True)
    return f


for _n, _kw in [
    ("Soleil à rayons fins", dict(mode="rays", shape="thin")),
    ("Couronne de blocs", dict(mode="rays", shape="block", n=60)),
    ("Roue de capsules", dict(mode="rays", shape="round", n=48)),
    ("Cercle de points", dict(mode="rays", shape="dots", n=56)),
    ("Étoile à pointes", dict(mode="rays", shape="tri", n=40)),
    ("Horloge segmentée", dict(mode="rays", shape="segm", n=60)),
    ("Rayons intérieurs fins", dict(mode="rays", shape="thin", inward=True)),
    ("Rayons intérieurs ronds", dict(mode="rays", shape="round", inward=True, n=56)),
    ("Arc-en-ciel sonore", dict(mode="rays", shape="thin", half=True, n=64)),
    ("Éventail de blocs", dict(mode="rays", shape="block", half=True, n=40)),
    ("Bulle organique", dict(mode="blob")),
    ("Bulle double contour", dict(mode="blob", fill=False)),
    ("Spirale vivante", dict(mode="spiral", n=48)),
    ("Double couronne", dict(mode="double", n=60)),
    ("Fleur à six pétales", dict(mode="petals", k=6)),
    ("Fleur à huit pétales", dict(mode="petals", k=8)),
    ("Engrenage", dict(mode="gear")),
    ("Étoile palpitante", dict(mode="star", n=24)),
    ("Anneaux concentriques", dict(mode="rings", n=40)),
    ("Cercles pulsants", dict(mode="pulse")),
    ("Radar", dict(mode="radar", n=72)),
    ("Mandala 12", dict(mode="mandala", folds=12)),
    ("Mandala 8", dict(mode="mandala", folds=8)),
    ("Orbites", dict(mode="orbits", n=48)),
    ("Tournesol", dict(mode="sunflower")),
    ("Spirale logarithmique", dict(mode="logspiral")),
    ("Hexagones concentriques", dict(mode="hexrings")),
]:
    add(_n, "Radial", radial_fn(**_kw))


# --------------------------------------------------------------------------
# LIGNES ET ONDES
# --------------------------------------------------------------------------
def _wave_pts(c, n=300, amp=.42, off=0, gain=4.0):
    cx, cy, R = geo(c)
    y = np.clip(wv(c, n + off)[off:off + n] * gain, -1, 1) * c.H * amp + cy
    return np.stack([np.linspace(c.m, c.m + c.W, n), y], 1)


def _span_pts(c, ys):
    return np.stack([np.linspace(c.m, c.m + c.W, len(ys)), ys], 1)


def v_neon(s, c):
    pts = _wave_pts(c)
    k = len(pts) // 20
    for w_, a in ((13, 45), (8, 110)):
        for j in range(0, len(pts) - 1, k):
            line(s, rgba(c.col(j / len(pts)), a), pts[j:j + k + 1], w_)
    for j in range(0, len(pts) - 1, k):
        line(s, c.col(j / len(pts)), pts[j:j + k + 1], 4)
    line(s, (255, 255, 255), pts, 2)


def v_wmirror(s, c):
    cx, cy, R = geo(c)
    pts = _wave_pts(c, 260, .4)
    mir = pts.copy()
    mir[:, 1] = 2 * cy - pts[:, 1]
    poly(s, rgba(c.col(.5), 80), np.concatenate((pts, mir[::-1])))
    line(s, c.col(.9), pts, 3)
    line(s, c.col(.3), mir, 3)


def v_wfill(s, c):
    pts = _wave_pts(c, 260, .3)
    pts[:, 1] += c.H * .1
    poly(s, rgba(c.col(.4), 100), np.concatenate((pts, [[pts[-1][0], c.bottom], [pts[0][0], c.bottom]])))
    line(s, c.col(.9), pts, 3)


def v_triple(s, c):
    for j, (off, amp, v) in enumerate(((0, .38, .2), (120, .3, .55), (260, .22, .9))):
        line(s, c.col(v), _wave_pts(c, 260, amp, off), 3)


def v_liss(s, c):
    cx, cy, R = geo(c)
    w = c.wave.astype(float)
    d = 48
    n = len(w) - d
    sc = R * .95 / max(float(np.abs(w).max()), .15)
    pts = np.stack([cx + w[:n:2] * sc, cy + w[d:d + n:2] * sc], 1)
    k = len(pts) // 8
    for j in range(0, len(pts) - 1, k):
        line(s, c.col(j / len(pts)), pts[j:j + k + 1], 2)


def v_polar(s, c):
    cx, cy, R = geo(c)
    n = 360
    w = wv(c, n)
    th = np.linspace(0, TAU, n, endpoint=False) + c.t * .15
    r = R * np.clip(.55 + w * 2.4, .1, 1)
    pts = np.stack([cx + np.cos(th) * r, cy + np.sin(th) * r], 1)
    line(s, rgba(c.col(.4), 120), pts, 7, True)
    line(s, c.col(.9), pts, 2, True)


def v_curve(s, c):
    ys = curve(c, c.levels, 240, 7)
    pts = _span_pts(c, c.bottom - ys * c.H * .95)
    poly(s, rgba(c.col(.4), 90), np.concatenate((pts, [[pts[-1][0], c.bottom], [pts[0][0], c.bottom]])))
    line(s, c.col(.95), pts, 3)


def v_hills(s, c):
    for k, (sm, sh, v) in enumerate(((16, 14, .2), (9, 8, .5), (4, 0, .85))):
        ys = curve(c, np.roll(c.levels, sh * 2), 160, sm)
        pts = _span_pts(c, c.bottom - c.H * (.12 + .8 * ys) + (2 - k) * -6)
        poly(s, rgba(c.col(v), 150), np.concatenate((pts, [[pts[-1][0], c.bottom], [pts[0][0], c.bottom]])))
        line(s, tint(c.col(v), .4), pts, 2)


def v_ribbon(s, c):
    rows = list(c.hist)
    for j in range(7):
        if len(rows) <= j * 3:
            break
        row = rows[-1 - j * 3]
        ys = curve(c, row, 140, 5)
        pts = _span_pts(c, c.bottom - c.H * .15 - j * c.H * .06 - ys * c.H * .55)
        line(s, rgba(c.col(.9 - j * .12), 255 - j * 28), pts, 3)


def v_joy(s, c):
    rows = list(c.hist)[-16:]
    nR, n = 16, 90
    xs = np.linspace(c.m, c.m + c.W, n)
    env = np.sin(np.linspace(0, math.pi, n)) ** .6
    for j in range(nR):
        idx = j - (nR - len(rows))
        if idx < 0:
            continue
        r = smooth(rows[idx], 3)
        row = np.interp(np.linspace(0, len(r) - 1, n), np.arange(len(r)), r)
        base = c.top + (j + 1) * c.H / (nR + 1) + c.H * .06
        pts = np.stack([xs, base - row * env * c.H * .22], 1)
        poly(s, (10, 6, 22, 255), np.concatenate((pts, [[xs[-1], base + 3], [xs[0], base + 3]])))
        line(s, c.col(.3 + .7 * j / nR), pts, 2)


def v_seismo(s, c):
    if len(c.sphist) < 3:
        return
    cx, cy, R = geo(c)
    ts = np.array([float(r.mean()) for r in c.sphist])
    pts = _span_pts(c, cy - (ts - .22) * c.H * 1.7)
    pts[:, 1] = np.clip(pts[:, 1], c.top, c.bottom)
    pygame_line = pygame.draw.line
    pygame_line(s, rgba(c.col(.3), 90), (c.m, cy), (c.m + c.W, cy), 1)
    line(s, rgba(c.col(.5), 70), pts, 8)
    line(s, c.col(.95), pts, 2)


def v_ecg(s, c):
    st = c.st
    buf = st.setdefault("buf", [0.0] * 240)
    q = st.setdefault("q", [])
    if onbeat(c) or c.t - st.get("last", -9) > 1.2:
        st["last"] = c.t
        q.extend([.1, .25, .1, -.15, .2, 1.0, -.55, .12, 0, .08, .2, .1, 0, 0])
    buf.append(q.pop(0) if q else random.uniform(-.02, .02))
    del buf[0]
    cx, cy, R = geo(c)
    pts = _span_pts(c, cy - np.array(buf) * c.H * .38)
    line(s, rgba(c.col(.4), 80), pts, 9)
    line(s, c.col(.9), pts, 3)
    dot(s, (255, 255, 255), pts[-1][0], pts[-1][1], 5)


def v_string(s, c):
    cx, cy, R = geo(c)
    n = 220
    x = np.linspace(0, 1, n)
    lv = bnd(c, 8)
    y = sum(float(lv[k]) / (k + 1) ** .5 * np.sin((k + 1) * math.pi * x) * math.sin(c.t * (k + 1) * 2.6) for k in range(8))
    for j, (amp, a) in enumerate(((1.0, 255), (.7, 120), (.4, 60))):
        line(s, rgba(c.col(.9 - j * .3), a), _span_pts(c, cy - y * c.H * .3 * amp), 4 - j)
    dot(s, (255, 255, 255), c.m, cy, 5)
    dot(s, (255, 255, 255), c.m + c.W, cy, 5)


def v_harm(s, c):
    cx, cy, R = geo(c)
    n = 260
    x = np.linspace(0, 1, n)
    lv = bnd(c, 12)
    y = sum(float(lv[k]) * np.sin(k * x * TAU * .6 + c.t * (k + 1) * .7 + k) for k in range(1, 12))
    y = y / max(float(np.abs(y).max()), 1.0)
    pts = _span_pts(c, cy - y * c.H * .4)
    poly(s, rgba(c.col(.5), 60), np.concatenate((pts, [[pts[-1][0], cy], [pts[0][0], cy]])))
    line(s, c.col(.9), pts, 3)


def v_water(s, c):
    cx, cy, R = geo(c)
    b, m_, h = thirds(c)
    n = 200
    x = np.linspace(0, TAU, n)
    for j in range(5):
        amp = (b, m_, h, m_, b)[j] * .4 + .05
        y = cy + (j - 2) * c.H * .13 - np.sin(x * (1 + j * .6) + c.t * (1.2 + j * .3) + j) * c.H * amp * .35
        line(s, rgba(c.col(.2 + j * .18), 220), _span_pts(c, y), 3)


def v_curtain(s, c):
    cx, cy, R = geo(c)
    ys = curve(c, c.levels, int(c.W / 6), 5)
    n = len(ys)
    for i in range(n):
        x = c.m + i / (n - 1) * c.W
        h = c.H * (.15 + .6 * ys[i]) * (.7 + .3 * math.sin(i * .35 + c.t * 1.3))
        pygame.draw.line(s, rgba(c.col(i / n), 70), (x, c.top), (x, c.top + h), 5)
        pygame.draw.line(s, rgba(tint(c.col(i / n), .4), 200), (x, c.top + h * .6), (x, c.top + h), 3)


def v_mount(s, c):
    for k in range(4):
        ys = curve(c, np.roll(c.levels, k * 11), 120, 9 - k * 2)
        x = np.linspace(c.m, c.m + c.W, len(ys))
        ridge = c.bottom - c.H * (.12 + .18 * (3 - k)) - ys * c.H * .35 - np.abs(np.sin(x * (.012 + k * .005) + k)) * c.H * .1
        pts = np.stack([x, ridge], 1)
        poly(s, rgba(shade(c.col(.2 + k * .25), .55 + k * .15), 235), np.concatenate((pts, [[x[-1], c.bottom], [x[0], c.bottom]])))
        line(s, tint(c.col(.2 + k * .25), .35), pts, 2)


def v_helix2(s, c):
    cx, cy, R = geo(c)
    n = 200
    x = np.linspace(0, 1, n)
    b = thirds(c)[0]
    A = c.H * (.18 + .22 * b)
    y1 = cy + A * np.sin(x * TAU * 3 + c.t * 2)
    y2 = cy - A * np.sin(x * TAU * 3 + c.t * 2)
    lv = bnd(c, 40)
    for i in range(0, n, 5):
        xx = c.m + x[i] * c.W
        pygame.draw.line(s, rgba(c.col(float(lv[int(x[i] * 39)])), 170), (xx, y1[i]), (xx, y2[i]), 2)
    line(s, c.col(.9), _span_pts(c, y1), 4)
    line(s, c.col(.3), _span_pts(c, y2), 4)


def v_minis(s, c):
    cols, rows = 3, 4
    w = c.W / cols
    h = c.H / rows
    for r in range(rows):
        for q in range(cols):
            idx = r * cols + q
            seg = wv(c, 40 + idx * 20)[idx * 20:]
            n = 40
            seg = seg[:n]
            x0, y0 = c.m + q * w, c.top + r * h
            pts = np.stack([np.linspace(x0 + 8, x0 + w - 8, len(seg)), y0 + h / 2 + np.clip(seg * 5, -1, 1) * h * .36], 1)
            line(s, c.col((idx + 1) / 12), pts, 2)


def v_peaks(s, c):
    pk = bnd(c, 60, c.peaks)
    ys = c.bottom - pk * c.H * .92
    pts = _span_pts(c, ys)
    line(s, rgba(c.col(.5), 120), pts, 2)
    for i, (x, y) in enumerate(pts):
        dot(s, tint(c.col(float(pk[i])), .4), x, y, 3)


def v_steps(s, c):
    lv = bnd(c, 36)
    pts = []
    slot = c.W / 36
    for i in range(36):
        y = c.bottom - float(lv[i]) * c.H * .92
        pts += [(c.m + i * slot, y), (c.m + (i + 1) * slot, y)]
    poly(s, rgba(c.col(.4), 90), pts + [(c.m + c.W, c.bottom), (c.m, c.bottom)])
    line(s, c.col(.95), pts, 3)


def v_saw(s, c):
    lv = bnd(c, 40)
    slot = c.W / 40
    pts = []
    for i in range(40):
        pts += [(c.m + (i + .5) * slot, c.bottom - float(lv[i]) * c.H * .92), (c.m + (i + 1) * slot, c.bottom)]
    line(s, c.col(.9), pts, 3)
    line(s, rgba(c.col(.3), 90), pts, 9)


def v_lolli(s, c):
    lv = bnd(c, 36)
    slot = c.W / 36
    for i in range(36):
        x = c.m + (i + .5) * slot
        y = c.bottom - float(lv[i]) * c.H * .9
        col = c.col(float(lv[i]))
        pygame.draw.line(s, shade(col, .6), (x, c.bottom), (x, y), 2)
        dot(s, col, x, y, 5 + 8 * float(lv[i]))
        dot(s, tint(col, .6), x - 1, y - 1, 2 + 3 * float(lv[i]))


def v_cross(s, c):
    cx, cy, R = geo(c)
    bass = thirds(c)[0]
    for fam in range(2):
        for j in range(32):
            u = j / 31
            x = np.linspace(c.m, c.m + c.W, 60)
            ph = fam * 1.6 + c.t * (.5 if fam else -.5)
            y = c.top + u * c.H + np.sin(x * .016 * (1 + fam * .5) + ph + u * 4) * c.H * (.06 + .12 * bass)
            line(s, rgba(c.col(u if fam else 1 - u), 150), _span_pts(c, y)[::1] if False else np.stack([x, y], 1), 1)


for _n, _f in [
    ("Onde néon arc-en-ciel", v_neon), ("Onde miroir", v_wmirror), ("Onde remplie", v_wfill),
    ("Triple onde", v_triple), ("Lissajous audio", v_liss), ("Onde polaire", v_polar),
    ("Courbe spectrale lisse", v_curve), ("Collines parallaxe", v_hills), ("Rubans de temps", v_ribbon),
    ("Pulsar (Joy Division)", v_joy), ("Sismographe", v_seismo), ("Électrocardiogramme", v_ecg),
    ("Corde vibrante", v_string), ("Harmoniques sinus", v_harm), ("Ondulations d'eau", v_water),
    ("Rideaux d'aurore", v_curtain), ("Chaînes de montagnes", v_mount), ("Double hélice plate", v_helix2),
    ("Mini oscilloscopes", v_minis), ("Ligne des crêtes", v_peaks), ("Spectre en escalier", v_steps),
    ("Dents de scie", v_saw), ("Sucettes sonores", v_lolli), ("Ondes croisées", v_cross),
]:
    add(_n, "Lignes", _f)


# --------------------------------------------------------------------------
# PARTICULES (visualiseurs à état)
# --------------------------------------------------------------------------
def p_rain(s, c):
    drops = c.st.setdefault("d", [])
    lv = bnd(c, 48)
    hi = thirds(c)[2]
    for _ in range(int(2 + hi * 14)):
        i = random.randrange(48)
        if random.random() < float(lv[i]) + .15:
            drops.append([c.m + (i + .5) / 48 * c.W, c.top, 140 + 420 * float(lv[i]), i / 48])
    live = []
    for d in drops:
        d[1] += d[2] * c.dt
        if d[1] < c.bottom:
            pygame.draw.line(s, c.col(d[3]), (d[0], d[1] - 16), (d[0], d[1]), 2)
            live.append(d)
    c.st["d"] = live[-500:]


def _burst(st, x, y, n, speed, ncol):
    for _ in range(n):
        a = random.uniform(0, TAU)
        v = random.uniform(.25, 1) * speed
        st.append([x, y, math.cos(a) * v, math.sin(a) * v, random.uniform(.8, 1.6), ncol])


def p_fireworks(s, c):
    ps = c.st.setdefault("p", [])
    if onbeat(c) or c.t - c.st.get("last", -9) > 1.3:
        c.st["last"] = c.t
        _burst(ps, c.m + random.uniform(.15, .85) * c.W, c.top + random.uniform(.15, .55) * c.H, 70, c.H * .5, random.random())
    live = []
    for p in ps:
        p[0] += p[2] * c.dt
        p[1] += p[3] * c.dt
        p[3] += c.H * .45 * c.dt
        p[2] *= .985
        p[4] -= c.dt
        if p[4] > 0:
            dot(s, rgba(tint(c.col(p[5]), .3), 255 * min(p[4], 1)), p[0], p[1], 2 + 2 * p[4])
            live.append(p)
    c.st["p"] = live[-900:]


def p_fireflies(s, c):
    st = c.st
    if "f" not in st:
        st["f"] = [[random.random(), random.random(), random.uniform(.3, 1.2), random.uniform(0, 6.3), i] for i in range(70)]
    lv = bnd(c, 70)
    for x, y, sp, ph, i in st["f"]:
        px = c.m + (x + .06 * math.sin(c.t * sp + ph)) * c.W
        py = c.top + (y + .06 * math.cos(c.t * sp * .8 + ph)) * c.H
        v = float(lv[i])
        col = c.col(i / 70)
        dot(s, rgba(col, 40), px, py, 12 + 16 * v)
        dot(s, rgba(col, 120), px, py, 6 + 8 * v)
        dot(s, tint(col, .7), px, py, 2 + 2 * v)


def p_snow(s, c):
    st = c.st
    if "f" not in st:
        st["f"] = [[random.random(), random.random(), random.uniform(.03, .12), random.uniform(1.5, 4)] for _ in range(160)]
    wind = thirds(c)[1]
    for f in st["f"]:
        f[1] += (f[2] + wind * .15) * c.dt
        f[0] += math.sin(c.t + f[3] * 5) * .02 * c.dt + wind * .03 * c.dt
        if f[1] > 1:
            f[1], f[0] = 0, random.random()
        dot(s, rgba(c.col(f[3] / 4), 230), c.m + (f[0] % 1) * c.W, c.top + f[1] * c.H, f[3] * (1 + thirds(c)[0] * .8))


def p_bubbles(s, c):
    bs = c.st.setdefault("b", [])
    b = thirds(c)[0]
    if random.random() < .15 + b * 1.2:
        bs.append([c.m + random.random() * c.W, c.bottom, random.uniform(6, 26), random.uniform(.2, 1), random.random()])
    live = []
    for q in bs:
        q[1] -= (40 + q[2] * 4 + b * 120) * c.dt
        q[0] += math.sin(c.t * 2 + q[3] * 9) * 20 * c.dt
        if q[1] > c.top - 30:
            pygame.draw.circle(s, rgba(c.col(q[4]), 200), (int(q[0]), int(q[1])), int(q[2]), 2)
            dot(s, rgba((255, 255, 255), 160), q[0] - q[2] * .35, q[1] - q[2] * .35, q[2] * .18)
            live.append(q)
    c.st["b"] = live[-120:]


def p_confetti(s, c):
    ps = c.st.setdefault("p", [])
    if onbeat(c) or c.t - c.st.get("last", -9) > .9:
        c.st["last"] = c.t
        for _ in range(40):
            ps.append([c.m + random.random() * c.W, c.top, random.uniform(-60, 60), random.uniform(60, 220), random.uniform(0, 6), random.uniform(-6, 6), random.random()])
    live = []
    for p in ps:
        p[0] += p[2] * c.dt
        p[1] += p[3] * c.dt
        p[4] += p[5] * c.dt
        if p[1] < c.bottom:
            w, h = 9, 5
            a = p[4]
            pts = [(p[0] + math.cos(a) * dx - math.sin(a) * dy, p[1] + math.sin(a) * dx + math.cos(a) * dy) for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
            pygame.draw.polygon(s, c.col(p[6]), pts)
            live.append(p)
    c.st["p"] = live[-300:]


def p_swarm(s, c):
    cx, cy, R = geo(c)
    st = c.st
    if "p" not in st:
        st["p"] = [[cx + random.uniform(-R, R), cy + random.uniform(-R, R), random.uniform(-40, 40), random.uniform(-40, 40)] for _ in range(100)]
    b = thirds(c)[0]
    for i, p in enumerate(st["p"]):
        dx, dy = cx - p[0], cy - p[1]
        d = math.hypot(dx, dy) + .01
        k = (140 + b * 700) * c.dt
        p[2] += (dx / d * k + dy / d * k * .9) + random.uniform(-30, 30) * c.dt * 10
        p[3] += (dy / d * k - dx / d * k * .9) + random.uniform(-30, 30) * c.dt * 10
        p[2] *= .96
        p[3] *= .96
        ox, oy = p[0], p[1]
        p[0] += p[2] * c.dt
        p[1] += p[3] * c.dt
        pygame.draw.line(s, c.col((i % 20) / 20), (ox, oy), (p[0], p[1]), 3)


def p_galaxy(s, c):
    cx, cy, R = geo(c)
    st = c.st
    if "g" not in st:
        g = []
        for i in range(700):
            arm = i % 3
            r = random.random() ** .7
            a = arm * TAU / 3 + r * 5 + random.gauss(0, .18)
            g.append((a, r))
        st["g"] = g
    b = thirds(c)[0]
    rot = c.t * .25
    for a, r in st["g"]:
        aa = a + rot * (1.2 - r)
        x = cx + math.cos(aa) * r * R * 1.3
        y = cy + math.sin(aa) * r * R * .8
        col = c.col(r)
        sz = 2 if r > .3 else 3
        s.fill(tint(col, .5 * (1 - r) + b * .3), (int(x), int(y), sz, sz))


def p_sparks(s, c):
    sp = c.st.setdefault("p", [])
    lv = bnd(c, 40)
    for i in range(40):
        if random.random() < float(lv[i]) * .5:
            x = c.m + (i + .5) / 40 * c.W
            sp.append([x, c.bottom - float(lv[i]) * c.H * .8, random.uniform(-40, 40), random.uniform(-260, -80), random.uniform(.5, 1.2), i / 40])
    live = []
    for p in sp:
        p[0] += p[2] * c.dt
        p[1] += p[3] * c.dt
        p[3] += 420 * c.dt
        p[4] -= c.dt
        if p[4] > 0 and p[1] < c.bottom:
            pygame.draw.line(s, rgba(tint(c.col(p[5]), .4), 255 * min(p[4] * 1.5, 1)), (p[0], p[1]), (p[0] - p[2] * .03, p[1] - p[3] * .03), 2)
            live.append(p)
    c.st["p"] = live[-500:]
    for i in range(0, 40):
        x = c.m + (i + .5) / 40 * c.W
        pygame.draw.line(s, rgba(c.col(i / 40), 160), (x, c.bottom), (x, c.bottom - float(lv[i]) * c.H * .8), 3)


def p_dust(s, c):
    st = c.st
    if "p" not in st:
        st["p"] = [[random.random(), random.random(), random.random()] for _ in range(240)]
    hi = thirds(c)[2]
    for p in st["p"]:
        p[0] = (p[0] + random.uniform(-1, 1) * .02 * (.3 + hi * 3) * c.dt * 10) % 1
        p[1] = (p[1] + random.uniform(-1, 1) * .02 * (.3 + hi * 3) * c.dt * 10 - .01 * c.dt) % 1
        s.fill(tint(c.col(p[2]), .3), (int(c.m + p[0] * c.W), int(c.top + p[1] * c.H), 2, 2))


def p_meteors(s, c):
    ms = c.st.setdefault("m", [])
    if onbeat(c) or c.t - c.st.get("last", -9) > .7:
        c.st["last"] = c.t
        ms.append([c.m + random.uniform(.2, 1.1) * c.W, c.top - 10, -random.uniform(250, 450), random.uniform(250, 450), 1.5, random.random()])
    live = []
    for m_ in ms:
        m_[0] += m_[2] * c.dt
        m_[1] += m_[3] * c.dt
        m_[4] -= c.dt
        if m_[4] > 0 and m_[1] < c.bottom:
            for k in range(6):
                a = 255 * (1 - k / 6)
                pygame.draw.line(s, rgba(c.col(m_[5]), a), (m_[0] - m_[2] * .03 * k, m_[1] - m_[3] * .03 * k), (m_[0] - m_[2] * .03 * (k + 1), m_[1] - m_[3] * .03 * (k + 1)), 4 - k // 2)
            dot(s, (255, 255, 255), m_[0], m_[1], 4)
            live.append(m_)
    c.st["m"] = live[-40:]


def _bolt(x0, y0, y1, jag):
    pts = [(x0, y0)]
    x, y = x0, y0
    while y < y1:
        y += random.uniform(14, 32)
        x += random.uniform(-jag, jag)
        pts.append((x, y))
    return pts


def p_lightning(s, c):
    bs = c.st.setdefault("b", [])
    if onbeat(c) or c.t - c.st.get("last", -9) > 1.1:
        c.st["last"] = c.t
        x0 = c.m + random.uniform(.15, .85) * c.W
        main = _bolt(x0, c.top, c.bottom, 26)
        branches = [_bolt(p[0], p[1], p[1] + random.uniform(60, 160), 22) for p in main[2::3]]
        bs.append([main, branches, .35, random.random()])
    live = []
    for b in bs:
        b[2] -= c.dt
        if b[2] > 0:
            a = 255 * min(b[2] * 4, 1)
            for path in [b[0]] + b[1]:
                line(s, rgba(c.col(b[3]), a * .4), path, 9)
                line(s, rgba((255, 255, 255), a), path, 2)
            live.append(b)
    c.st["b"] = live


def p_ripples(s, c):
    rs = c.st.setdefault("r", [])
    if onbeat(c) or c.t - c.st.get("last", -9) > .8:
        c.st["last"] = c.t
        rs.append([c.m + random.uniform(.1, .9) * c.W, c.top + random.uniform(.15, .85) * c.H, 0.0, random.random()])
    live = []
    for r in rs:
        r[2] += (120 + thirds(c)[0] * 300) * c.dt
        a = 255 * max(0, 1 - r[2] / (c.H * .8))
        if a > 4:
            for k in range(3):
                if r[2] - k * 14 > 1:
                    pygame.draw.circle(s, rgba(c.col(r[3] + k * .1), a * (1 - k * .3)), (int(r[0]), int(r[1])), int(r[2] - k * 14), 2)
            live.append(r)
    c.st["r"] = live[-24:]


def p_dotgrid(s, c):
    cols, rows = 36, 18
    lv = bnd(c, cols)
    for i in range(cols):
        for j in range(rows):
            x = c.m + (i + .5) / cols * c.W
            y = c.top + (j + .5) / rows * c.H
            v = float(lv[i]) * (.5 + .5 * math.sin(c.t * 2 + j * .5 + i * .2))
            dot(s, c.col(float(lv[i])), x, y, 1.5 + v * 9)


def p_constel(s, c):
    cx, cy, R = geo(c)
    st = c.st
    if "n" not in st:
        st["n"] = [[random.random(), random.random(), random.uniform(-1, 1) * .04, random.uniform(-1, 1) * .04] for _ in range(60)]
    thr = 90 + thirds(c)[0] * 140
    pts = []
    for n in st["n"]:
        n[0] = (n[0] + n[2] * c.dt) % 1
        n[1] = (n[1] + n[3] * c.dt) % 1
        pts.append((c.m + n[0] * c.W, c.top + n[1] * c.H))
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            d = math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])
            if d < thr:
                pygame.draw.line(s, rgba(c.col(i / 60), 255 * (1 - d / thr)), pts[i], pts[j], 1)
    for i, p in enumerate(pts):
        dot(s, tint(c.col(i / 60), .5), p[0], p[1], 3)


def p_plasma(s, c):
    cx, cy, R = geo(c)
    lv = bnd(c, 6)
    for i in range(6):
        a = c.t * (.3 + i * .12) + i * 1.05
        x = cx + math.cos(a) * R * (.35 + .35 * (i % 3) / 2) * 1.5
        y = cy + math.sin(a * 1.3) * R * .6
        r = R * (.12 + float(lv[i]) * .35)
        col = c.col(i / 6)
        for q, al in ((1.0, 40), (.7, 70), (.45, 120), (.22, 230)):
            pygame.draw.circle(s, rgba(tint(col, 1 - q), al), (int(x), int(y)), int(r * q + 2))


def p_vortex(s, c):
    cx, cy, R = geo(c)
    st = c.st
    if "p" not in st:
        st["p"] = [[random.uniform(0, TAU), random.uniform(.1, 1), random.uniform(.5, 1.5)] for _ in range(240)]
    b = thirds(c)[0]
    for p in st["p"]:
        p[0] += p[2] * c.dt * (1 + 3 * b) * (2.2 - p[1])
        p[1] -= c.dt * (.12 + b * .3)
        if p[1] < .05:
            p[1] = 1.0
        r = p[1] * R
        dot(s, rgba(c.col(p[1]), 255 * min(p[1] * 2, 1)), cx + math.cos(p[0]) * r, cy + math.sin(p[0]) * r * .8, 1 + 3 * p[1])


def p_rise(s, c):
    lv = bnd(c, 40)
    for i in range(40):
        v = float(lv[i])
        x = c.m + (i + .5) / 40 * c.W
        span = max(v * c.H, 6)
        for k in range(int(span / 18) + 1):
            y = c.bottom - ((k * 18 + c.t * (50 + 180 * v)) % span)
            dot(s, c.col(float(1 - (c.bottom - y) / c.H)), x, y, 2 + 3 * v)


for _n, _f in [
    ("Pluie de notes", p_rain), ("Feux d'artifice", p_fireworks), ("Lucioles", p_fireflies),
    ("Neige", p_snow), ("Bulles", p_bubbles), ("Confettis", p_confetti), ("Essaim", p_swarm),
    ("Galaxie à bras", p_galaxy), ("Étincelles", p_sparks), ("Poussière d'étoiles", p_dust),
    ("Météores", p_meteors), ("Éclairs", p_lightning), ("Ondes de choc", p_ripples),
    ("Grille de points", p_dotgrid), ("Constellation", p_constel), ("Boules de plasma", p_plasma),
    ("Tourbillon de particules", p_vortex), ("Pluie inversée", p_rise),
]:
    add(_n, "Particules", _f)


# --------------------------------------------------------------------------
# GÉOMÉTRIE
# --------------------------------------------------------------------------
def _gline(s, c, pts, w=2, closed=False, a=255, n=10, glow=True):
    pts = np.asarray(pts, float)
    if len(pts) < 2:
        return
    if glow:
        line(s, rgba(c.col(.5), 38), pts, w + 6, closed)
    k = max(2, len(pts) // n)
    for j in range(0, len(pts) - 1, k):
        line(s, rgba(c.col(j / len(pts)), a), pts[j:j + k + 1], w)
    if closed:
        line(s, rgba(c.col(1.0), a), [pts[-1], pts[0]], w)


def g_liss(a, b):
    def f(s, c):
        cx, cy, R = geo(c)
        bs = thirds(c)[0]
        t = np.linspace(0, TAU, 420)
        k = R * (.72 + .3 * bs)
        pts = np.stack([cx + np.sin(a * t + c.t * .4) * k * 1.4, cy + np.sin(b * t) * k * .95], 1)
        _gline(s, c, pts, 2)
    return f


def g_spiro(R0, r, d):
    def f(s, c):
        cx, cy, R = geo(c)
        bs = thirds(c)
        t = np.linspace(0, TAU * r, 700)
        dd = d * (1 + .35 * bs[0])
        x = (R0 - r) * np.cos(t) + dd * np.cos((R0 - r) / r * t)
        y = (R0 - r) * np.sin(t) - dd * np.sin((R0 - r) / r * t)
        m_ = (R0 - r) + d * 1.35
        rot = c.t * .25
        xr = x * math.cos(rot) - y * math.sin(rot)
        yr = x * math.sin(rot) + y * math.cos(rot)
        _gline(s, c, np.stack([cx + xr / m_ * R * 1.05, cy + yr / m_ * R * 1.05], 1), 2, False, 255, 14)
    return f


def g_rose(k, d):
    def f(s, c):
        cx, cy, R = geo(c)
        lv = bnd(c, 64)
        th = np.linspace(0, TAU * d, 600)
        mod = 1 + .3 * np.interp(np.abs(np.sin(th * .5)) * 63, np.arange(64), lv)
        r = np.cos(k * th) * R * .88 * mod / 1.3
        a = th + c.t * .2
        _gline(s, c, np.stack([cx + np.cos(a) * r, cy + np.sin(a) * r], 1), 2, False, 255, 14)
    return f


def g_polys(sides):
    def f(s, c):
        cx, cy, R = geo(c)
        lv = bnd(c, 14)
        for i in range(14):
            rr = R * (i + 1) / 14 * (1 + .45 * float(lv[i]))
            a0 = c.t * (.15 + i * .02) * (1 if i % 2 else -1)
            pts = [(cx + math.cos(a0 + TAU * k / sides) * rr, cy + math.sin(a0 + TAU * k / sides) * rr) for k in range(sides)]
            line(s, rgba(c.col(i / 14), 235), pts, 2, True)
    return f


def g_kaleido(n):
    def f(s, c):
        cx, cy, R = geo(c)
        m_ = 60
        w = wv(c, m_)
        r = np.linspace(R * .08, R, m_)
        off = np.clip(w * 4, -1, 1) * .35 + .25
        for k in range(n):
            for sg in (1, -1):
                a = TAU * k / n + sg * off + c.t * .1 * sg
                pts = np.stack([cx + np.cos(a) * r, cy + np.sin(a) * r], 1)
                line(s, rgba(c.col(k / n), 220), pts, 2)
    return f


def g_mandala(s, c):
    cx, cy, R = geo(c)
    lv = bnd(c, 18)
    for layer, (cnt, rad) in enumerate(((6, .3), (12, .6), (18, .88))):
        for k in range(cnt):
            a = TAU * k / cnt + c.t * .12 * (1 if layer % 2 else -1)
            x, y = cx + math.cos(a) * R * rad, cy + math.sin(a) * R * rad
            rr = R * (.08 + .12 * float(lv[k % 18])) * (1 + layer * .1)
            pygame.draw.circle(s, rgba(c.col((layer * .3 + k / cnt * .3)), 230), (int(x), int(y)), max(2, int(rr)), 2)
    dot(s, tint(c.col(.9), .4), cx, cy, 6 + 12 * thirds(c)[0])


def g_tree(s, c):
    cx, cy, R = geo(c)
    bs = thirds(c)
    spread = .35 + .35 * bs[0] + .08 * math.sin(c.t)

    def rec(x, y, a, ln, d):
        if d == 0:
            return
        x2, y2 = x + math.cos(a) * ln, y - math.sin(a) * ln
        pygame.draw.line(s, rgba(c.col(1 - d / 8), 235), (x, y), (x2, y2), max(1, d // 2))
        rec(x2, y2, a + spread, ln * .76, d - 1)
        rec(x2, y2, a - spread, ln * .76, d - 1)
    rec(cx, c.bottom - 4, math.pi / 2, c.H * .22, 8)


def g_moire(s, c):
    cx, cy, R = geo(c)
    off = R * (.12 + .2 * thirds(c)[0]) * math.sin(c.t * .6)
    for k in range(34):
        r = R * (k + 1) / 34 * 1.25
        pygame.draw.circle(s, rgba(c.col(.2), 150), (int(cx - off), int(cy)), int(r), 1)
        pygame.draw.circle(s, rgba(c.col(.8), 150), (int(cx + off), int(cy)), int(r), 1)


def g_hex(s, c):
    rad = max(26, int(c.H / 9))
    dx, dy = rad * 1.5, rad * math.sqrt(3)
    cols = int(c.W / dx) + 2
    rows = int(c.H / dy) + 2
    lv = bnd(c, cols)
    for i in range(cols):
        for j in range(rows):
            x = c.m + i * dx
            y = c.top + j * dy + (dy / 2 if i % 2 else 0)
            v = float(lv[i]) * (.6 + .4 * math.sin(c.t * 2 + j))
            pts = [(x + math.cos(TAU * k / 6) * rad * (.55 + .4 * v), y + math.sin(TAU * k / 6) * rad * (.55 + .4 * v)) for k in range(6)]
            poly(s, rgba(c.col(v), 60 + 170 * v), pts)
            line(s, rgba(tint(c.col(v), .3), 200), pts, 1, True)


def g_warp(s, c):
    nx, ny = 26, 14
    bs = thirds(c)[0]
    for j in range(ny + 1):
        pts = []
        for i in range(nx + 1):
            u, v = i / nx, j / ny
            x = c.m + u * c.W + math.sin(c.t * 1.2 + v * 6 + u * 3) * c.H * (.03 + .05 * bs)
            y = c.top + v * c.H + math.cos(c.t * 1.1 + u * 7) * c.H * (.03 + .05 * bs)
            pts.append((x, y))
        line(s, rgba(c.col(j / ny), 220), pts, 2)
    for i in range(nx + 1):
        pts = []
        for j in range(ny + 1):
            u, v = i / nx, j / ny
            x = c.m + u * c.W + math.sin(c.t * 1.2 + v * 6 + u * 3) * c.H * (.03 + .05 * bs)
            y = c.top + v * c.H + math.cos(c.t * 1.1 + u * 7) * c.H * (.03 + .05 * bs)
            pts.append((x, y))
        line(s, rgba(c.col(i / nx), 150), pts, 1)


def g_golden(s, c):
    cx, cy, R = geo(c)
    lv = bnd(c, 40)
    th = np.linspace(0, TAU * 3.2, 300)
    r = R * .04 * PHI ** (th * 2 / math.pi) / 1.0
    r = np.minimum(r, R * 1.3)
    a = th + c.t * .3
    _gline(s, c, np.stack([cx + np.cos(a) * r, cy + np.sin(a) * r * .85], 1), 3)
    for k in range(1, 22):
        t_ = k * 2.399963
        rr = R * min(1.2, .04 * math.sqrt(k) * 2.4)
        dot(s, c.col(k / 22), cx + math.cos(t_ + c.t * .3) * rr, cy + math.sin(t_ + c.t * .3) * rr * .85, 3 + 8 * float(lv[k % 40]))


def g_flower(s, c):
    cx, cy, R = geo(c)
    bs = thirds(c)
    r = R * (.26 + .06 * bs[0])
    pos = [(0, 0)] + [(math.cos(TAU * k / 6 + c.t * .1) * r, math.sin(TAU * k / 6 + c.t * .1) * r) for k in range(6)] + \
          [(math.cos(TAU * k / 6 + c.t * .1 + math.pi / 6) * r * math.sqrt(3), math.sin(TAU * k / 6 + c.t * .1 + math.pi / 6) * r * math.sqrt(3)) for k in range(6)] + \
          [(math.cos(TAU * k / 6 + c.t * .1) * r * 2, math.sin(TAU * k / 6 + c.t * .1) * r * 2) for k in range(6)]
    for i, (x, y) in enumerate(pos):
        pygame.draw.circle(s, rgba(c.col(i / len(pos)), 230), (int(cx + x), int(cy + y)), int(r), 2)


def g_sier(s, c):
    cx, cy, R = geo(c)
    a0 = c.t * .2 * (1 + thirds(c)[0])
    base = [(cx + math.cos(a0 + TAU * k / 3 - math.pi / 2) * R * 1.05, cy + math.sin(a0 + TAU * k / 3 - math.pi / 2) * R * 1.05) for k in range(3)]

    def rec(p, d):
        if d == 0:
            poly(s, rgba(c.col((p[0][0] * .001 + p[0][1] * .0013) % 1), 210), p)
            return
        m01 = ((p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2)
        m12 = ((p[1][0] + p[2][0]) / 2, (p[1][1] + p[2][1]) / 2)
        m20 = ((p[2][0] + p[0][0]) / 2, (p[2][1] + p[0][1]) / 2)
        rec([p[0], m01, m20], d - 1)
        rec([m01, p[1], m12], d - 1)
        rec([m20, m12, p[2]], d - 1)
    rec(base, 4)


def g_nested(s, c):
    cx, cy, R = geo(c)
    lv = bnd(c, 18)
    for i in range(18):
        rr = R * (1.05 - i * .055) * (1 + .15 * float(lv[i]))
        a = c.t * .3 + i * (.09 + .05 * math.sin(c.t * .4))
        pts = [(cx + math.cos(a + k * math.pi / 2 + math.pi / 4) * rr, cy + math.sin(a + k * math.pi / 2 + math.pi / 4) * rr) for k in range(4)]
        line(s, rgba(c.col(i / 18), 235), pts, 2, True)


def g_gram(s, c):
    cx, cy, R = geo(c)
    n = 14
    lv = bnd(c, n)
    pts = [(cx + math.cos(TAU * k / n + c.t * .2) * R * (.55 + .5 * float(lv[k])), cy + math.sin(TAU * k / n + c.t * .2) * R * (.55 + .5 * float(lv[k]))) for k in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            pygame.draw.line(s, rgba(c.col((i + j) / (2 * n)), 120), pts[i], pts[j], 1)
    for p in pts:
        dot(s, (255, 255, 255), p[0], p[1], 3)


for _n, _f in [
    ("Lissajous 3:2", g_liss(3, 2)), ("Lissajous 5:4", g_liss(5, 4)), ("Lissajous 7:6", g_liss(7, 6)),
    ("Spirographe étoilé", g_spiro(5, 3, 5)), ("Spirographe dense", g_spiro(8, 3, 4)), ("Spirographe fleur", g_spiro(7, 2, 5)),
    ("Rosace 4 pétales", g_rose(2, 1)), ("Rosace 5 pétales", g_rose(5, 1)), ("Rosace 7/3", g_rose(7 / 3, 3)),
    ("Triangles concentriques", g_polys(3)), ("Carrés concentriques", g_polys(4)), ("Hexagones emboîtés", g_polys(6)),
    ("Kaléidoscope 6", g_kaleido(6)), ("Kaléidoscope 12", g_kaleido(12)),
    ("Mandala de cercles", g_mandala), ("Arbre fractal", g_tree), ("Moiré", g_moire),
    ("Pavage hexagonal", g_hex), ("Grille déformée", g_warp), ("Spirale d'or", g_golden),
    ("Fleur de vie", g_flower), ("Sierpinski", g_sier), ("Carrés imbriqués", g_nested), ("Graphe complet", g_gram),
]:
    add(_n, "Géométrie", _f)


# --------------------------------------------------------------------------
# 3D
# --------------------------------------------------------------------------
def _rs(a, n):
    a = np.asarray(a, float)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a)


def mesh(s, c, P, mode="wire", cf=None, tilt=.95, yaw=0.0, roll=0.0, dist=3.4, sc=.78, oy=0.0, wrap_v=False):
    R, C, _ = P.shape
    pts, z = cam(c, P.reshape(-1, 3), tilt, yaw, roll, dist, sc, 0, oy)
    pts = pts.reshape(R, C, 2)
    z = z.reshape(R, C)
    zmin, zmax = float(z.min()), float(z.max())
    cf = cf or (lambda i, j: c.col(i / max(R - 1, 1)))
    if mode == "dots":
        order = sorted(((z[i, j], i, j) for i in range(R) for j in range(C)), reverse=True)
        for zz, i, j in order:
            dot(s, rgba(cf(i, j), depth_a(zz, zmin, zmax)), pts[i, j, 0], pts[i, j, 1], 2.4)
        return
    if mode == "fill":
        quads = []
        for i in range(R - 1):
            for j in range(C - 1 + (1 if wrap_v else 0)):
                quads.append((z[i, j] + z[i + 1, (j + 1) % C], i, j))
        quads.sort(reverse=True)
        for _, i, j in quads:
            j2 = (j + 1) % C
            q = [pts[i, j], pts[i + 1, j], pts[i + 1, j2], pts[i, j2]]
            col = cf(i, j)
            sh = .45 + .55 * (1 - (float(z[i, j]) - zmin) / max(zmax - zmin, 1e-3))
            poly(s, rgba(shade(col, sh), 240), q)
            line(s, rgba(tint(col, .35), 130), q, 1, True)
        return
    for i in range(R):
        line(s, rgba(cf(i, 0), depth_a(float(z[i].mean()), zmin, zmax)), pts[i], 2, wrap_v)
    step = 1 if C <= 24 else 2
    for j in range(0, C, step):
        line(s, rgba(cf(R // 2, j), 130), pts[:, j], 1)


def _lv(c, n, sym=True):
    lv = bnd(c, n)
    return lv


def sf_terrain(c):
    R, C = 22, 32
    rows = list(c.hist)[-R:]
    H = np.zeros((R, C))
    for k, r in enumerate(rows):
        H[R - len(rows) + k] = _rs(r, C)
    x = np.linspace(-1.5, 1.5, C)
    z = np.linspace(-1.1, 1.3, R)
    P = np.zeros((R, C, 3))
    P[:, :, 0] = x[None, :]
    P[:, :, 2] = z[:, None]
    P[:, :, 1] = H * 1.0 - .35
    return P


def sf_sphere(c):
    R, C = 17, 36
    lv = _rs(bnd(c, 18), C // 2 + 1)
    m_ = np.concatenate((lv[:-1], lv[::-1][:-1]))[:C]
    th = np.linspace(.05, math.pi - .05, R)
    ph = np.linspace(0, TAU, C, endpoint=False)
    r = .62 + .55 * m_[None, :] * np.sin(th)[:, None] ** .5
    P = np.zeros((R, C, 3))
    P[:, :, 0] = r * np.sin(th)[:, None] * np.cos(ph)[None, :]
    P[:, :, 1] = r * np.cos(th)[:, None]
    P[:, :, 2] = r * np.sin(th)[:, None] * np.sin(ph)[None, :]
    return P


def sf_torus(c):
    R, C = 16, 44
    lv = _rs(bnd(c, 22), C // 2 + 1)
    m_ = np.concatenate((lv[:-1], lv[::-1][:-1]))[:C]
    u = np.linspace(0, TAU, C, endpoint=False)
    v = np.linspace(0, TAU, R, endpoint=False)
    rr = .26 + .22 * m_[None, :]
    P = np.zeros((R, C, 3))
    P[:, :, 0] = (.85 + rr * np.cos(v)[:, None]) * np.cos(u)[None, :]
    P[:, :, 2] = (.85 + rr * np.cos(v)[:, None]) * np.sin(u)[None, :]
    P[:, :, 1] = rr * np.sin(v)[:, None]
    return P


def sf_cyl(c):
    R, C = 14, 36
    rows = list(c.hist)[-R:]
    P = np.zeros((R, C, 3))
    ph = np.linspace(0, TAU, C, endpoint=False)
    for i in range(R):
        r_ = _rs(rows[i - (R - len(rows))], 18) if i >= R - len(rows) else np.zeros(18)
        m_ = np.concatenate((r_, r_[::-1]))[:C]
        rad = .5 + .5 * m_
        P[i, :, 0] = rad * np.cos(ph)
        P[i, :, 2] = rad * np.sin(ph)
        P[i, :, 1] = -1 + 2 * i / (R - 1)
    return P


def sf_mobius(c):
    R, C = 7, 70
    lv = _rs(bnd(c, 35), C // 2 + 1)
    m_ = np.concatenate((lv[:-1], lv[::-1][:-1]))[:C]
    u = np.linspace(0, TAU, C, endpoint=False)
    v = np.linspace(-1, 1, R)[:, None] * (.28 + .25 * m_[None, :])
    P = np.zeros((R, C, 3))
    P[:, :, 0] = (1 + v * np.cos(u[None, :] / 2)) * np.cos(u[None, :])
    P[:, :, 2] = (1 + v * np.cos(u[None, :] / 2)) * np.sin(u[None, :])
    P[:, :, 1] = v * np.sin(u[None, :] / 2)
    return P


def sf_flag(c):
    R, C = 14, 22
    x = np.linspace(-1.4, 1.4, C)
    y = np.linspace(-.8, .8, R)
    bs = thirds(c)[0]
    P = np.zeros((R, C, 3))
    P[:, :, 0] = x[None, :]
    P[:, :, 1] = y[:, None]
    P[:, :, 2] = np.sin(x[None, :] * 2.6 - c.t * 3.5 + y[:, None] * 1.5) * (.12 + .38 * bs) * ((x[None, :] + 1.4) / 2.8)
    return P


def sf_water(c):
    R, C = 22, 28
    x = np.linspace(-1.5, 1.5, C)
    z = np.linspace(-1.5, 1.5, R)
    d = np.sqrt(x[None, :] ** 2 + z[:, None] ** 2)
    bs = thirds(c)[0]
    P = np.zeros((R, C, 3))
    P[:, :, 0] = x[None, :]
    P[:, :, 2] = z[:, None]
    P[:, :, 1] = np.sin(d * 6 - c.t * 4) * (.04 + .22 * bs) / (1 + d) - .3
    return P


def sf_cone(c):
    R, C = 16, 40
    lv = _rs(bnd(c, 24), R)
    v = np.linspace(0, 1, R)
    ph = np.linspace(0, TAU, C, endpoint=False)
    P = np.zeros((R, C, 3))
    rad = (1 - v)[:, None] * (.9 + .5 * lv[:, None])
    P[:, :, 0] = rad * np.cos(ph[None, :] + v[:, None] * 3)
    P[:, :, 2] = rad * np.sin(ph[None, :] + v[:, None] * 3)
    P[:, :, 1] = v[:, None] * 1.8 - .9 + 0 * ph[None, :]
    return P


def sf_vase(c):
    R, C = 16, 36
    lv = _rs(bnd(c, 24), R)
    v = np.linspace(0, 1, R)
    ph = np.linspace(0, TAU, C, endpoint=False)
    prof = .45 + .3 * np.sin(v * 5 + c.t) + .4 * lv
    P = np.zeros((R, C, 3))
    P[:, :, 0] = prof[:, None] * np.cos(ph)[None, :]
    P[:, :, 2] = prof[:, None] * np.sin(ph)[None, :]
    P[:, :, 1] = (v * 2 - 1)[:, None] + 0 * ph[None, :]
    return P


def sf_disc(c):
    R, C = 12, 80
    ph = np.linspace(0, TAU, C, endpoint=False)
    w = _rs(wv(c, 200), C)
    P = np.zeros((R, C, 3))
    for i in range(R):
        r = .18 + 1.05 * i / (R - 1)
        P[i, :, 0] = r * np.cos(ph)
        P[i, :, 2] = r * np.sin(ph)
        P[i, :, 1] = w * .35 * (i / R) * (1 if i % 2 else -1)
    return P


def sf_stack(c):
    R, C = 14, 48
    ph = np.linspace(0, TAU, C, endpoint=False)
    rows = list(c.hist)[-R:]
    P = np.zeros((R, C, 3))
    for i in range(R):
        r_ = _rs(rows[i - (R - len(rows))], 24) if i >= R - len(rows) else np.zeros(24)
        m_ = np.concatenate((r_, r_[::-1]))[:C]
        rad = .45 + .55 * m_
        P[i, :, 0] = rad * np.cos(ph)
        P[i, :, 2] = rad * np.sin(ph)
        P[i, :, 1] = -.9 + i * .14
    return P


def sf_hearth(c):
    R, C = 18, 30
    x = np.linspace(-1.4, 1.4, C)
    z = np.linspace(-1.4, 1.4, R)
    lv = _rs(bnd(c, 24), C)
    P = np.zeros((R, C, 3))
    P[:, :, 0] = x[None, :]
    P[:, :, 2] = z[:, None]
    P[:, :, 1] = lv[None, :] * np.cos(z[:, None] * 1.1) * 1.3 - .3
    return P


def surf_fn(kind, mode, tilt=.95, spin=.35, wrap=False, oy=0.0, sc=.78, colmode="row"):
    gens = dict(terrain=sf_terrain, sphere=sf_sphere, torus=sf_torus, cyl=sf_cyl, mobius=sf_mobius, flag=sf_flag,
                water=sf_water, cone=sf_cone, vase=sf_vase, disc=sf_disc, stack=sf_stack, hearth=sf_hearth)[kind]

    def f(s, c):
        P = gens(c)
        R, C, _ = P.shape
        yaw = c.t * spin if spin else 0.0
        if colmode == "col":
            cf = lambda i, j: c.col(j / C)
        elif colmode == "h":
            cf = lambda i, j: c.col(max(0.0, min(1.0, float(P[i, j, 1]) * .5 + .55)))
        else:
            cf = lambda i, j: c.col(i / max(R - 1, 1))
        mesh(s, c, P, mode, cf, tilt, yaw, 0.0, 3.4, sc * 1.55, oy, wrap)
    return f


def _prism(s, c, x, z, h, rad, sides, col, tilt, yaw, scale=1.0, oy=0.0):
    a0 = math.pi / sides
    ring = np.array([(math.cos(a0 + TAU * k / sides) * rad, math.sin(a0 + TAU * k / sides) * rad) for k in range(sides)])
    P = np.zeros((sides * 2, 3))
    P[:sides, 0] = ring[:, 0] + x
    P[:sides, 2] = ring[:, 1] + z
    P[:sides, 1] = -.55
    P[sides:, 0] = ring[:, 0] + x
    P[sides:, 2] = ring[:, 1] + z
    P[sides:, 1] = -.55 + h
    pts, zz = cam(c, P, tilt, yaw, 0, 3.6, .62 * scale, 0, oy)
    faces = []
    for k in range(sides):
        k2 = (k + 1) % sides
        faces.append(((zz[k] + zz[k2] + zz[sides + k] + zz[sides + k2]) / 4, [pts[k], pts[k2], pts[sides + k2], pts[sides + k]], .45 + .35 * ((k * 2) % 3) / 2))
    faces.sort(key=lambda q: -q[0])
    for _, q, sh in faces:
        poly(s, rgba(shade(col, sh), 245), q)
        line(s, rgba(tint(col, .2), 110), q, 1, True)
    top = pts[sides:]
    poly(s, rgba(tint(col, .12), 250), top)
    line(s, rgba(tint(col, .6), 255), top, 1, True)


def prisms_fn(layout, sides):
    def f(s, c):
        tilt, yaw = .9, c.t * .22
        items = []
        if layout == "grid":
            n = 9
            lv = _rs(bnd(c, 24), n * n)
            for i in range(n):
                for j in range(n):
                    v = float(lv[(i * 3 + j * 2) % (n * n)]) * (.5 + .5 * math.sin(i * .6 + j * .4 + c.t))
                    items.append(((i - n / 2 + .5) * .3, (j - n / 2 + .5) * .3, .08 + v * .95, .12, v))
        elif layout == "ring":
            n = 32
            lv = bnd(c, n // 2)
            for k in range(n):
                a = TAU * k / n
                v = float(lv[min(k, n - 1 - k) % (n // 2)])
                items.append((math.cos(a) * 1.15, math.sin(a) * 1.15, .1 + v * 1.1, .15, v))
        elif layout == "row":
            n = 24
            lv = bnd(c, n)
            for k in range(n):
                v = float(lv[k])
                items.append(((k - n / 2 + .5) * .13, 0.0, .06 + v * 1.4, .055, v))
        elif layout == "spiral":
            n = 40
            lv = bnd(c, n)
            for k in range(n):
                a = k * .55
                r = .15 + k * .028
                v = float(lv[k])
                items.append((math.cos(a) * r, math.sin(a) * r, .08 + v * .9, .08, v))
        # dessiner du plus lointain au plus proche
        _, zz = cam(c, np.array([[it[0], 0, it[1]] for it in items]), tilt, yaw, 0, 3.6, 1.6, 0, c.H * .16)
        order = np.argsort(-zz)
        for idx in order:
            x, z, h, r, v = items[idx]
            _prism(s, c, x, z, h, r, sides, c.col(min(1.0, v + .08)), tilt, yaw, 1.6, c.H * .16)
    return f


def tunnel_fn(sides, speed=.25, twist=.0):
    def f(s, c):
        cx, cy, R = geo(c)
        n = 16
        bs = thirds(c)[0]
        lv = bnd(c, sides)
        prog = (c.t * (speed + bs * .25)) % 1.0
        rings = []
        for k in range(n):
            d = ((k + prog) / n)
            rings.append(d)
        for d in sorted(rings, reverse=True):
            f_ = 1 / (.08 + d * 2.6) * .25
            pts = []
            for q in range(sides):
                a = TAU * q / sides + twist * d * 6 + c.t * .1
                rr = (.5 + .6 * float(lv[q])) * R * f_ * 1.25
                pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr * .85))
            al = int(255 * (1 - d) ** 1.2) + 10
            line(s, rgba(c.col(1 - d), min(255, al)), pts, 3 if d < .3 else 2, True)
    return f


def poly_data(kind):
    if kind == "cube":
        V = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) / 1.4
    elif kind == "tetra":
        V = np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)], float) / 1.5
    elif kind == "octa":
        V = np.array([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)], float)
    elif kind == "icosa":
        V = np.array([(0, 1, PHI), (0, -1, PHI), (0, 1, -PHI), (0, -1, -PHI), (1, PHI, 0), (-1, PHI, 0), (1, -PHI, 0), (-1, -PHI, 0),
                      (PHI, 0, 1), (-PHI, 0, 1), (PHI, 0, -1), (-PHI, 0, -1)], float) / 1.9
    else:
        V = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        V += [(0, s_ / PHI, t_ * PHI) for s_ in (-1, 1) for t_ in (-1, 1)]
        V += [(s_ / PHI, t_ * PHI, 0) for s_ in (-1, 1) for t_ in (-1, 1)]
        V += [(s_ * PHI, 0, t_ / PHI) for s_ in (-1, 1) for t_ in (-1, 1)]
        V = np.array(V, float) / 1.75
    d = np.linalg.norm(V[:, None] - V[None], axis=2)
    d[d < 1e-6] = 9
    mn = d.min()
    E = [(i, j) for i in range(len(V)) for j in range(i + 1, len(V)) if d[i, j] < mn * 1.05]
    return V, E


def polyhedron_fn(kind, layers=1):
    V, E = poly_data(kind)

    def f(s, c):
        bs = thirds(c)
        lv = bnd(c, len(V))
        for L in range(layers):
            k = 1.0 - L * .38
            sc = (.75 + .5 * bs[0]) * k
            P = V * sc
            P = P * (1 + .25 * lv[:, None])
            yaw = c.t * (.7 + L * .4) * (1 if L % 2 == 0 else -1)
            pts, z = cam(c, P, c.t * .4 + L, yaw, c.t * .2, 3.6, 1.15)
            zmin, zmax = float(z.min()), float(z.max())
            for i, j in E:
                col = c.col((i + j) / (2 * len(V)) + L * .2)
                a = depth_a((z[i] + z[j]) / 2, zmin, zmax)
                line(s, rgba(col, 60), [pts[i], pts[j]], 7)
                line(s, rgba(tint(col, .3), a), [pts[i], pts[j]], 2)
            for i in range(len(V)):
                dot(s, (255, 255, 255), pts[i][0], pts[i][1], 3)
    return f


def x_warp(s, c):
    cx, cy, R = geo(c)
    st = c.st
    if "p" not in st:
        st["p"] = [[random.uniform(-1, 1), random.uniform(-1, 1), random.random()] for _ in range(260)]
    bs = thirds(c)[0]
    sp = (.25 + bs * 1.4) * c.dt
    for p in st["p"]:
        pz = p[2]
        p[2] -= sp
        if p[2] <= .02:
            p[0], p[1], p[2] = random.uniform(-1, 1), random.uniform(-1, 1), 1.0
            pz = 1.0
        f1, f2 = .5 / p[2], .5 / max(pz, .02)
        x1, y1 = cx + p[0] * f1 * R * .5, cy + p[1] * f1 * R * .5
        x2, y2 = cx + p[0] * f2 * R * .5, cy + p[1] * f2 * R * .5
        a = int(255 * (1 - p[2]))
        pygame.draw.line(s, rgba(c.col(1 - p[2]), a), (x1, y1), (x2, y2), 1 + int((1 - p[2]) * 2))


def x_vortex(s, c):
    n = 320
    i = np.arange(n)
    bs = thirds(c)[0]
    lv = bnd(c, 40)
    a = i * .22 + c.t * 2
    r = .15 + i / n * (1.2 + .4 * bs)
    P = np.stack([np.cos(a) * r, np.sin(a) * r, i / n * 4 - 1.5], 1)
    pts, z = cam(c, P, 0, 0, 0, 3.2, .7)
    order = np.argsort(-z)
    for k in order:
        dot(s, rgba(c.col(k / n), depth_a(z[k], z.min(), z.max())), pts[k][0], pts[k][1], 1.5 + 3 * float(lv[k % 40]))


def x_dna(s, c):
    n = 36
    t = np.linspace(-1, 1, n)
    lv = bnd(c, n)
    amp = .55 + .3 * thirds(c)[0]
    a = t * 6 + c.t * 1.6
    A = np.stack([np.cos(a) * amp, t * 1.3, np.sin(a) * amp], 1)
    B = np.stack([-np.cos(a) * amp, t * 1.3, -np.sin(a) * amp], 1)
    pa, za = cam(c, A, .25, c.t * .2, .9, 3.4, .8)
    pb, zb = cam(c, B, .25, c.t * .2, .9, 3.4, .8)
    for i in range(n):
        pygame.draw.line(s, rgba(c.col(float(lv[i])), 170), pa[i], pb[i], 2)
    line(s, c.col(.9), pa, 4)
    line(s, c.col(.2), pb, 4)
    for i in range(0, n, 2):
        dot(s, tint(c.col(.9), .4), pa[i][0], pa[i][1], 4 + 4 * float(lv[i]))
        dot(s, tint(c.col(.2), .4), pb[i][0], pb[i][1], 4 + 4 * float(lv[i]))


def x_trefoil(s, c):
    n = 160
    t = np.linspace(0, TAU, n, endpoint=False)
    lv = _rs(bnd(c, 40), n)
    k = .35 + .25 * lv
    P = np.stack([(np.sin(t) + 2 * np.sin(2 * t)) * .3, (np.cos(t) - 2 * np.cos(2 * t)) * .3, -np.sin(3 * t) * .3 * (1 + 2 * k)], 1)
    pts, z = cam(c, P, c.t * .3, c.t * .5, 0, 3.4, .9)
    line(s, rgba(c.col(.5), 60), pts, 14, True)
    _gline(s, c, pts, 5, True, 255, 16, False)
    line(s, (255, 255, 255), pts, 1, True)


def x_lorenz(s, c):
    st = c.st
    if "pts" not in st:
        x, y, z = .1, 0.0, 0.0
        L = []
        for _ in range(2600):
            dx = 10 * (y - x)
            dy = x * (28 - z) - y
            dz = x * y - 8 / 3 * z
            x += dx * .006
            y += dy * .006
            z += dz * .006
            L.append((x, y, z - 25))
        st["pts"] = np.array(L[200:]) / 22
    P = st["pts"] * (1 + .3 * thirds(c)[0])
    pts, z = cam(c, P, .3, c.t * .4, 0, 3.0, .95)
    _gline(s, c, pts, 1, False, 230, 40, False)


def x_road(s, c):
    cx, cy, R = geo(c)
    hz = c.top + c.H * .38
    bs = thirds(c)[0]
    lv = bnd(c, 10)
    for k in range(-6, 7):
        xb = cx + k * c.W * .16
        pygame.draw.line(s, rgba(c.col(.5 + k * .06), 150), (cx + k * c.W * .018, hz), (xb * 1.0 + (xb - cx) * .6, c.bottom), 2)
    for j in range(14):
        d = ((j + c.t * (.9 + bs)) % 14) / 14
        y = hz + (c.bottom - hz) * d * d
        pygame.draw.line(s, rgba(c.col(1 - d), int(60 + 190 * d)), (c.m, y), (c.m + c.W, y), 2)
    for i in range(10):
        x = cx + (i - 4.5) * c.W * .09
        h = float(lv[i]) * c.H * .35
        pygame.draw.line(s, rgba(c.col(i / 10), 220), (x, hz), (x, hz - h), 5)
    dot(s, rgba(c.col(.9), 200), cx, hz - 20, 20 + 25 * bs)


def x_floorceil(s, c):
    for sg in (1, -1):
        R_, C_ = 14, 22
        x = np.linspace(-2.2, 2.2, C_)
        z = (np.linspace(0, 1, R_) + (c.t * .4 % (1.0 / (R_ - 1)))) * 5 - .5
        P = np.zeros((R_, C_, 3))
        P[:, :, 0] = x[None, :]
        P[:, :, 2] = z[:, None]
        lv = _rs(bnd(c, 22), C_)
        P[:, :, 1] = sg * (-.8 + lv[None, :] * .45 * np.exp(-z[:, None] * .3))
        pts, zz = cam(c, P.reshape(-1, 3), 0, 0, 0, .7, 1.1)
        pts = pts.reshape(R_, C_, 2)
        for i in range(R_):
            line(s, rgba(c.col(.3 + .4 * (sg > 0)), 200 - i * 9), pts[i], 2)
        for j in range(0, C_, 2):
            line(s, rgba(c.col(.7), 110), pts[:, j], 1)


def x_crystals(s, c):
    n = 7
    lv = bnd(c, n)
    items = []
    for k in range(n):
        a = TAU * k / n + c.t * .2
        items.append((math.cos(a) * 1.1, math.sin(a) * 1.1, k, float(lv[k])))
    _, zz = cam(c, np.array([[i[0], 0, i[1]] for i in items]), .8, 0, 0, 3.6, 1.0)
    for idx in np.argsort(-zz):
        x, z, k, v = items[idx]
        h = .4 + v * 1.1
        top = np.array([[x, -.5 + h * 1.4, z]])
        base = [[x + math.cos(TAU * q / 5) * .2, -.5 + h * .35, z + math.sin(TAU * q / 5) * .2] for q in range(5)]
        bot = np.array([[x, -.55, z]])
        P = np.vstack((top, np.array(base), bot))
        pts, _z = cam(c, P, .8, 0, 0, 3.6, 1.0, 0, c.H * .1)
        col = c.col(k / n)
        for q in range(5):
            q2 = (q + 1) % 5
            poly(s, rgba(shade(col, .5 + .5 * ((q * 3) % 5) / 4), 235), [pts[0], pts[1 + q], pts[1 + q2]])
            poly(s, rgba(shade(col, .35 + .3 * ((q * 2) % 5) / 4), 235), [pts[6], pts[1 + q], pts[1 + q2]])
            line(s, rgba(tint(col, .5), 160), [pts[0], pts[1 + q], pts[6]], 1)


def x_galaxy3(s, c):
    st = c.st
    if "g" not in st:
        g = []
        for i in range(900):
            arm = i % 3
            r = random.random() ** .8
            a = arm * TAU / 3 + r * 5.5 + random.gauss(0, .15)
            g.append((math.cos(a) * r * 1.5, random.gauss(0, .06) * (1.2 - r), math.sin(a) * r * 1.5, r))
        st["g"] = np.array(g)
    G = st["g"]
    ang = c.t * .15
    P = rot3(G[:, :3], 0, ang, 0) * (1 + .15 * thirds(c)[0])
    pts, z = cam(c, P, .9, 0, 0, 3.4, .9)
    order = np.argsort(-z)
    for k in order[::1]:
        r = G[k, 3]
        s.fill(tint(c.col(r), .4 * (1 - r)), (int(pts[k][0]), int(pts[k][1]), 2, 2))


def x_cage(s, c):
    n = 220
    i = np.arange(n) + .5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** .5) * i
    lv = _rs(bnd(c, 40), n)
    r = .75 + .5 * lv
    P = np.stack([np.cos(th) * np.sin(phi) * r, np.cos(phi) * r, np.sin(th) * np.sin(phi) * r], 1)
    pts, z = cam(c, P, .3, c.t * .5, 0, 3.4, .85)
    for k in np.argsort(-z):
        dot(s, rgba(c.col(float(lv[k])), depth_a(z[k], z.min(), z.max())), pts[k][0], pts[k][1], 2.5)


def x_urchin(s, c):
    n = 160
    i = np.arange(n) + .5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** .5) * i
    lv = _rs(bnd(c, 40), n)
    D = np.stack([np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)], 1)
    A = D * .4
    B = D * (.5 + 1.0 * lv[:, None])
    pa, za = cam(c, A, .3, c.t * .5, 0, 3.6, .8)
    pb, zb = cam(c, B, .3, c.t * .5, 0, 3.6, .8)
    for k in np.argsort(-zb):
        col = c.col(float(lv[k]))
        pygame.draw.line(s, rgba(col, depth_a(zb[k], zb.min(), zb.max())), pa[k], pb[k], 2)
        dot(s, tint(col, .5), pb[k][0], pb[k][1], 2.5)


def x_ribbon3(s, c):
    n = 120
    t = np.linspace(0, TAU * 2, n)
    lv = _rs(bnd(c, 30), n)
    r = 1 + .25 * np.sin(t * 1.5 + c.t)
    w = .05 + .22 * lv
    C0 = np.stack([np.cos(t) * r, np.sin(t * 2 + c.t) * .5, np.sin(t) * r], 1)
    A = C0 + np.stack([np.zeros(n), w, np.zeros(n)], 1)
    B = C0 - np.stack([np.zeros(n), w, np.zeros(n)], 1)
    pa, za = cam(c, A, .6, c.t * .3, 0, 3.4, .8)
    pb, zb = cam(c, B, .6, c.t * .3, 0, 3.4, .8)
    zz = (za + zb) / 2
    for k in np.argsort(-zz[:-1]):
        poly(s, rgba(shade(c.col(k / n), .5 + .5 * (1 - (zz[k] - zz.min()) / max(zz.max() - zz.min(), 1e-3))), 235), [pa[k], pa[k + 1], pb[k + 1], pb[k]])


for _n, _f in [
    ("Terrain filaire", surf_fn("terrain", "wire", .95, 0, False, 20)),
    ("Terrain plein", surf_fn("terrain", "fill", .95, 0, False, 20, colmode="h")),
    ("Terrain de points", surf_fn("terrain", "dots", .95, 0, False, 20)),
    ("Sphère filaire", surf_fn("sphere", "wire", .3, .4, True)),
    ("Sphère de points", surf_fn("sphere", "dots", .3, .4, True)),
    ("Sphère pleine", surf_fn("sphere", "fill", .3, .4, True, colmode="col")),
    ("Tore filaire", surf_fn("torus", "wire", .8, .35, True, sc=.7)),
    ("Tore plein", surf_fn("torus", "fill", .8, .35, True, colmode="col", sc=.7)),
    ("Cylindre filaire", surf_fn("cyl", "wire", .35, .4, True)),
    ("Cylindre plein", surf_fn("cyl", "fill", .35, .4, True)),
    ("Ruban de Möbius", surf_fn("mobius", "wire", .7, .4, True, sc=.8)),
    ("Möbius plein", surf_fn("mobius", "fill", .7, .4, True, colmode="col", sc=.8)),
    ("Drapeau ondulant", surf_fn("flag", "fill", .1, .0, False, colmode="col")),
    ("Drapeau filaire", surf_fn("flag", "wire", .1, .15, False, colmode="col")),
    ("Nappe d'eau", surf_fn("water", "wire", .85, .1, False, 10)),
    ("Nappe d'eau pleine", surf_fn("water", "fill", .85, .1, False, 10, colmode="h")),
    ("Nappe de points", surf_fn("water", "dots", .85, .1, False, 10)),
    ("Cône spiralé", surf_fn("cone", "wire", .25, .4, True)),
    ("Vase ondulant", surf_fn("vase", "wire", .25, .4, True)),
    ("Vase plein", surf_fn("vase", "fill", .25, .4, True, colmode="h")),
    ("Vinyle 3D", surf_fn("disc", "wire", 1.0, .25, True, 0, .72)),
    ("Anneaux empilés", surf_fn("stack", "wire", .55, .3, True, 20, .7)),
    ("Tuile d'onde", surf_fn("hearth", "fill", .85, .2, False, 20, colmode="col")),
    ("Tunnel rond", tunnel_fn(48)), ("Tunnel carré", tunnel_fn(4, .3, .08)),
    ("Tunnel hexagonal", tunnel_fn(6, .25, .1)), ("Tunnel triangulaire", tunnel_fn(3, .3, .1)),
    ("Colonnes en grille", prisms_fn("grid", 4)), ("Colonnes hexagonales", prisms_fn("grid", 6)),
    ("Arène de colonnes", prisms_fn("ring", 4)), ("Arène hexagonale", prisms_fn("ring", 6)),
    ("Rangée 3D", prisms_fn("row", 4)), ("Spirale de colonnes", prisms_fn("spiral", 4)),
    ("Spirale de prismes", prisms_fn("spiral", 3)),
    ("Cube neurone", polyhedron_fn("cube", 2)), ("Octaèdre", polyhedron_fn("octa", 2)),
    ("Icosaèdre", polyhedron_fn("icosa", 2)), ("Dodécaèdre", polyhedron_fn("dodeca", 1)),
    ("Tétraèdre", polyhedron_fn("tetra", 3)),
    ("Hyperespace", x_warp), ("Entonnoir", x_vortex), ("ADN 3D", x_dna), ("Nœud de trèfle", x_trefoil),
    ("Attracteur de Lorenz", x_lorenz), ("Autoroute", x_road), ("Sol et plafond", x_floorceil),
    ("Cristaux", x_crystals), ("Galaxie 3D", x_galaxy3), ("Cage de points", x_cage),
    ("Oursin", x_urchin), ("Ruban 3D", x_ribbon3),
]:
    add(_n, "3D", _f)


# --------------------------------------------------------------------------
# RÉTRO / INSTRUMENTS
# --------------------------------------------------------------------------
def r_vu(s, c):
    cx, cy, R = geo(c)
    lv = c.levels
    half = len(lv) // 2
    vals = (float(np.mean(lv[:half])), float(np.mean(lv[half:])))
    st = c.st
    nd = st.setdefault("n", [0.0, 0.0])
    for q in (0, 1):
        nd[q] += (vals[q] * 1.9 - nd[q]) * min(1.0, c.dt * 9)
    for q in (0, 1):
        x0 = c.m + c.W * (.27 + .46 * q)
        y0 = c.bottom - c.H * .12
        rr = min(c.W * .22, c.H * .62)
        poly(s, (236, 222, 170, 235), [(x0 + math.cos(a) * rr, y0 - math.sin(a) * rr) for a in np.linspace(.2, math.pi - .2, 24)] + [(x0, y0)])
        for k in range(11):
            a = math.pi - .55 - k / 10 * (math.pi - 1.1)
            col = (200, 40, 40) if k > 7 else (40, 30, 20)
            pygame.draw.line(s, col, (x0 + math.cos(a) * rr * .8, y0 - math.sin(a) * rr * .8), (x0 + math.cos(a) * rr * .92, y0 - math.sin(a) * rr * .92), 3)
        a = math.pi - .55 - min(max(nd[q], 0), 1.05) * (math.pi - 1.1)
        pygame.draw.line(s, (30, 20, 20), (x0, y0), (x0 + math.cos(a) * rr * .9, y0 - math.sin(a) * rr * .9), 3)
        dot(s, (30, 20, 20), x0, y0, 8)


def r_sliders(s, c):
    n = 16
    lv = bnd(c, n)
    slot = c.W / n
    for i in range(n):
        x = c.m + (i + .5) * slot
        pygame.draw.line(s, rgba((20, 20, 30), 230), (x, c.top + 10), (x, c.bottom - 10), 6)
        y = c.bottom - 14 - float(lv[i]) * (c.H - 40)
        pygame.draw.line(s, rgba(c.col(i / n), 200), (x, c.bottom - 14), (x, y), 3)
        rr = pygame.Rect(0, 0, slot * .6, 14)
        rr.center = (int(x), int(y))
        pygame.draw.rect(s, (225, 225, 235), rr, 0, 3)
        pygame.draw.line(s, c.col(i / n), (rr.left + 3, rr.centery), (rr.right - 3, rr.centery), 2)


def r_crt(s, c):
    cx, cy, R = geo(c)
    rect = pygame.Rect(c.m + c.W * .08, c.top + c.H * .05, c.W * .84, c.H * .9)
    pygame.draw.rect(s, (6, 24, 12, 235), rect, 0, 26)
    for gx in range(1, 10):
        pygame.draw.line(s, (20, 90, 40, 90), (rect.left + gx * rect.w / 10, rect.top + 6), (rect.left + gx * rect.w / 10, rect.bottom - 6), 1)
    for gy in range(1, 6):
        pygame.draw.line(s, (20, 90, 40, 90), (rect.left + 6, rect.top + gy * rect.h / 6), (rect.right - 6, rect.top + gy * rect.h / 6), 1)
    w = np.clip(wv(c, 300) * 4, -1, 1)
    pts = np.stack([np.linspace(rect.left + 8, rect.right - 8, len(w)), rect.centery - w * rect.h * .42], 1)
    line(s, (40, 255, 120, 60), pts, 9)
    line(s, (120, 255, 170, 255), pts, 2)
    for y in range(rect.top + 4, rect.bottom - 4, 5):
        pygame.draw.line(s, (0, 0, 0, 70), (rect.left, y), (rect.right, y), 1)
    pygame.draw.rect(s, (60, 70, 60, 255), rect, 6, 26)


def r_matrix(s, c):
    st = c.st
    cw = 18
    n = max(8, int(c.W / cw))
    if "y" not in st or len(st["y"]) != n:
        st["y"] = [random.uniform(0, 1) for _ in range(n)]
        st["sp"] = [random.uniform(.25, .8) for _ in range(n)]
    lv = bnd(c, n)
    glyphs = "0123456789ABCDEF<>+*=#$%"
    font = st.get("font")
    if font is None:
        try:
            font = pygame.font.SysFont("consolas,couriernew,monospace", 16, bold=True)
        except Exception:
            font = None
        st["font"] = font
    for i in range(n):
        st["y"][i] = (st["y"][i] + st["sp"][i] * c.dt * (.4 + float(lv[i]) * 3)) % 1.6
        head = st["y"][i] * c.H + c.top
        for k in range(14):
            y = head - k * 18
            if c.top <= y <= c.bottom:
                a = int(255 * (1 - k / 14))
                col = (255, 255, 255) if k == 0 else c.col(max(0.0, 1 - k / 14))
                if font:
                    g = font.render(glyphs[(i * 7 + k * 3 + int(c.t * 8 * (k % 3 == 0))) % len(glyphs)], True, col)
                    g.set_alpha(a)
                    s.blit(g, (c.m + i * cw, y))
                else:
                    s.fill(rgba(col, a), (int(c.m + i * cw), int(y), 8, 12))


def r_piano(s, c):
    n = 28
    lv = bnd(c, n)
    kw = c.W / n
    top = c.top + c.H * .45
    for i in range(n):
        v = float(lv[i])
        r = pygame.Rect(c.m + i * kw + 1, top, kw - 2, c.H * .5)
        pygame.draw.rect(s, (235, 235, 240, 255) if v < .35 else rgba(c.col(v), 255), r, 0, 4)
    for i in range(n - 1):
        if i % 7 in (2, 6):
            continue
        v = float(lv[i])
        r = pygame.Rect(c.m + (i + .68) * kw, top, kw * .62, c.H * .3)
        pygame.draw.rect(s, rgba(c.col(v), 255) if v > .55 else (18, 18, 24, 255), r, 0, 3)
    for i in range(n):
        v = float(lv[i])
        h = v * c.H * .4
        pygame.draw.rect(s, rgba(c.col(v), 200), (c.m + i * kw + 3, top - h, kw - 6, h), 0, 3)


def r_knobs(s, c):
    n = 6
    lv = bnd(c, n)
    rr = min(c.W / n * .4, c.H * .3)
    for i in range(n):
        x = c.m + (i + .5) * c.W / n
        y = c.top + c.H * .5
        v = float(lv[i])
        pygame.draw.circle(s, (30, 30, 40, 255), (int(x), int(y)), int(rr * 1.18))
        pygame.draw.circle(s, (70, 70, 85, 255), (int(x), int(y)), int(rr))
        pygame.draw.arc(s, rgba(c.col(v), 255), (x - rr * 1.12, y - rr * 1.12, rr * 2.24, rr * 2.24), math.pi * 1.25 - v * math.pi * 1.5, math.pi * 1.25, 5)
        a = math.pi * .75 + v * math.pi * 1.5
        pygame.draw.line(s, (240, 240, 240), (x, y), (x + math.cos(a) * rr * .8, y + math.sin(a) * rr * .8), 4)


def r_fire(s, c):
    n = 48
    lv = bnd(c, n)
    slot = c.W / n
    for layer, (k, col_v) in enumerate(((1.0, .2), (.72, .55), (.45, .9))):
        pts = [(c.m, c.bottom)]
        for i in range(n):
            h = float(lv[i]) * k * c.H * (.9 + .15 * math.sin(c.t * 9 + i * 1.7 + layer))
            pts.append((c.m + (i + .5) * slot, c.bottom - h))
        pts.append((c.m + c.W, c.bottom))
        poly(s, rgba(c.col(col_v), 150 + layer * 40), pts)


def r_meta(s, c):
    cx, cy, R = geo(c)
    lv = bnd(c, 8)
    for i in range(8):
        a = c.t * (.4 + i * .1) + i
        x = cx + math.cos(a) * R * (.35 + .5 * (i % 3) / 2) * 1.4
        y = cy + math.sin(a * 1.2) * R * .55
        rr = R * (.2 + float(lv[i]) * .4)
        col = c.col(i / 8)
        for q, al in ((1.0, 28), (.78, 40), (.56, 60), (.34, 110)):
            pygame.draw.circle(s, rgba(col, al), (int(x), int(y)), int(rr * q))


def r_flow(s, c):
    cols, rows = 40, 20
    bs = thirds(c)
    for i in range(cols):
        for j in range(rows):
            x = c.m + (i + .5) / cols * c.W
            y = c.top + (j + .5) / rows * c.H
            a = math.sin(i * .25 + c.t) + math.cos(j * .3 - c.t * .8) + bs[0] * 3
            ln = 6 + 12 * (bs[1] + .2)
            pygame.draw.line(s, rgba(c.col((math.sin(a) + 1) / 2), 220), (x, y), (x + math.cos(a) * ln, y + math.sin(a) * ln), 2)


def r_glitch(s, c):
    cx, cy, R = geo(c)
    w = np.clip(wv(c, 300) * 4, -1, 1)
    xs = np.linspace(c.m, c.m + c.W, len(w))
    bs = thirds(c)[0]
    for k, col in enumerate(((255, 40, 80), (40, 255, 160), (60, 120, 255))):
        off = (k - 1) * (4 + 26 * bs) + (random.uniform(-14, 14) if bs > .6 else 0)
        pts = np.stack([xs + off, cy - w * c.H * .4 + (k - 1) * 3], 1)
        line(s, rgba(col, 210), pts, 3)


def r_heat(s, c):
    rows = list(c.hist)
    nc, nr = 48, 24
    cw, ch = c.W / nc, c.H / nr
    for j in range(nr):
        idx = len(rows) - 1 - j
        if idx < 0:
            break
        r_ = _rs(rows[idx], nc)
        for i in range(nc):
            v = float(r_[i])
            if v > .03:
                pygame.draw.rect(s, rgba(c.col(v), 70 + 185 * v), (c.m + i * cw + 1, c.top + j * ch + 1, cw - 2, ch - 2), 0, 2)


def r_stereo(s, c):
    n = 24
    lv = bnd(c, n)
    h = c.H * .36
    for ch_, y0 in enumerate((c.top + c.H * .12, c.top + c.H * .56)):
        for i in range(n):
            v = float(lv[(i * 2 + ch_) % n])
            v = v * (.8 + .2 * ch_)
            x = c.m + c.W * .05 + i * (c.W * .9 / n)
            lit = int(v * 12)
            for k in range(12):
                on = k < lit
                col = c.col(k / 12) if on else (40, 40, 52)
                pygame.draw.rect(s, rgba(col, 255 if on else 140), (x, y0 + h - (k + 1) * h / 12 + 2, c.W * .9 / n - 4, h / 12 * .72), 0, 2)


def r_tubes(s, c):
    n = 8
    lv = bnd(c, n)
    w = c.W / n * .5
    for i in range(n):
        x = c.m + (i + .5) * c.W / n
        v = float(lv[i])
        col = c.col(i / n)
        r = pygame.Rect(0, 0, w, c.H * .8)
        r.center = (int(x), int(c.top + c.H * .5))
        pygame.draw.rect(s, rgba(col, 28 + 100 * v), r.inflate(26, 26), 0, int(w / 2 + 12))
        pygame.draw.rect(s, rgba(col, 60), r, 3, int(w / 2))
        h = max(8, v * r.h)
        fr = pygame.Rect(r.left + 6, r.bottom - h, r.w - 12, h - 4)
        pygame.draw.rect(s, rgba(tint(col, .4), 255), fr, 0, int(w / 2 - 6))


def r_ledrain(s, c):
    cols = 36
    rows = 18
    lv = bnd(c, cols)
    cw, ch = c.W / cols, c.H / rows
    for i in range(cols):
        for j in range(rows):
            ph = (j / rows - c.t * (.2 + float(lv[i]))) % 1
            v = (1 - ph) ** 3 * (.2 + float(lv[i]))
            if v > .06:
                pygame.draw.circle(s, rgba(c.col(float(lv[i])), min(255, 40 + 330 * v)), (int(c.m + (i + .5) * cw), int(c.top + (j + .5) * ch)), int(min(cw, ch) * .35))


def r_clock(s, c):
    cx, cy, R = geo(c)
    bs = thirds(c)[0]
    pygame.draw.circle(s, rgba(c.col(.5), 230), (int(cx), int(cy)), int(R * 1.0), 3)
    lv = bnd(c, 60)
    for k in range(60):
        a = TAU * k / 60 - math.pi / 2
        l0, l1 = R * .86, R * (.93 + .12 * float(lv[k]))
        pygame.draw.line(s, rgba(c.col(k / 60), 230), (cx + math.cos(a) * l0, cy + math.sin(a) * l0), (cx + math.cos(a) * l1, cy + math.sin(a) * l1), 4 if k % 5 == 0 else 2)
    import time as _t
    lt = _t.localtime()
    for val, ln, w, col in (((lt.tm_hour % 12 + lt.tm_min / 60) / 12, .5, 6, c.col(.2)), (lt.tm_min / 60, .72, 4, c.col(.6)), ((lt.tm_sec + (c.t % 1)) / 60, .8, 2, (255, 255, 255))):
        a = TAU * val - math.pi / 2
        pygame.draw.line(s, col, (cx, cy), (cx + math.cos(a) * R * ln, cy + math.sin(a) * R * ln), w)
    dot(s, c.col(.9), cx, cy, 6 + 8 * bs)


def r_reels(s, c):
    cx, cy, R = geo(c)
    bs = thirds(c)[0]
    rot = c.st.setdefault("r", [0.0])
    rot[0] += c.dt * (1.5 + 8 * bs)
    for sg in (-1, 1):
        x = cx + sg * R * .85
        rr = R * .5
        pygame.draw.circle(s, rgba(c.col(.3), 220), (int(x), int(cy)), int(rr), 4)
        pygame.draw.circle(s, rgba(c.col(.7), 120), (int(x), int(cy)), int(rr * .35))
        for k in range(6):
            a = rot[0] * sg + TAU * k / 6
            pygame.draw.line(s, (240, 240, 240), (x + math.cos(a) * rr * .35, cy + math.sin(a) * rr * .35), (x + math.cos(a) * rr * .85, cy + math.sin(a) * rr * .85), 4)
    pygame.draw.line(s, rgba(c.col(.5), 200), (cx - R * .85, cy + R * .5), (cx + R * .85, cy + R * .5), 3)


def r_blinds(s, c):
    n = 18
    lv = bnd(c, n)
    bh = c.H / n
    for i in range(n):
        v = float(lv[i])
        h = bh * (.15 + .8 * v)
        w = c.W * (.2 + .8 * v)
        y = c.top + i * bh + (bh - h) / 2
        pygame.draw.rect(s, rgba(c.col(i / n), 240), (c.m + (c.W - w) / 2, y, w, h), 0, 3)


def r_web(s, c):
    cx, cy, R = geo(c)
    n = 16
    lv = bnd(c, n)
    for k in range(1, 6):
        pts = [(cx + math.cos(TAU * i / n - math.pi / 2) * R * k / 5, cy + math.sin(TAU * i / n - math.pi / 2) * R * k / 5) for i in range(n)]
        line(s, rgba(c.col(.3), 90), pts, 1, True)
    for i in range(n):
        a = TAU * i / n - math.pi / 2
        pygame.draw.line(s, rgba(c.col(.3), 90), (cx, cy), (cx + math.cos(a) * R, cy + math.sin(a) * R), 1)
    pts = [(cx + math.cos(TAU * i / n - math.pi / 2) * R * (.1 + .9 * float(lv[i])), cy + math.sin(TAU * i / n - math.pi / 2) * R * (.1 + .9 * float(lv[i]))) for i in range(n)]
    poly(s, rgba(c.col(.6), 100), pts)
    line(s, c.col(.95), pts, 3, True)


def r_barcode(s, c):
    n = 70
    lv = bnd(c, n)
    x = c.m
    for i in range(n):
        w = 2 + int(float(lv[i]) * 9)
        if i % 2 == 0:
            pygame.draw.rect(s, rgba(c.col(i / n), 245), (x, c.top + c.H * .15, w, c.H * .7))
        x += w + 2
        if x > c.m + c.W:
            break


def r_tvbars(s, c):
    cx, cy, R = geo(c)
    colors = [(235, 235, 235), (235, 235, 30), (30, 235, 235), (30, 235, 30), (235, 30, 235), (235, 30, 30), (30, 30, 235)]
    lv = bnd(c, 7)
    bw = c.W / 7
    for i, col in enumerate(colors):
        h = c.H * (.25 + .7 * float(lv[i]))
        pygame.draw.rect(s, rgba(col, 235), (c.m + i * bw + 2, c.bottom - h, bw - 4, h), 0, 2)


def r_pixelart(s, c):
    cols, rows = 32, 16
    lv = bnd(c, cols)
    cw, ch = c.W / cols, c.H / rows
    for i in range(cols):
        top = int(float(lv[i]) * rows)
        for j in range(top):
            col = c.col(j / rows)
            pygame.draw.rect(s, rgba(col, 255), (c.m + i * cw + 1, c.bottom - (j + 1) * ch + 1, cw - 2, ch - 2))
        if top < rows:
            pygame.draw.rect(s, rgba((255, 255, 255), 230), (c.m + i * cw + 1, c.bottom - (top + 1) * ch + 1, cw - 2, ch - 2))


for _n, _f in [
    ("VU-mètres analogiques", r_vu), ("Égaliseur à curseurs", r_sliders), ("Écran CRT", r_crt),
    ("Pluie Matrix", r_matrix), ("Clavier de piano", r_piano), ("Boutons rotatifs", r_knobs),
    ("Flammes", r_fire), ("Métaballes", r_meta), ("Champ de flux", r_flow), ("Glitch RGB", r_glitch),
    ("Carte de chaleur", r_heat), ("LED stéréo", r_stereo), ("Tubes néon", r_tubes),
    ("Pluie de LED", r_ledrain), ("Horloge sonore", r_clock), ("Bobines de cassette", r_reels),
    ("Stores vénitiens", r_blinds), ("Toile d'araignée", r_web), ("Code-barres", r_barcode),
    ("Mire TV", r_tvbars), ("Pixel art", r_pixelart),
]:
    add(_n, "Rétro", _f)
# --------------------------------------------------------------------------
# STUDIO  (rendus « vitrine » : ruban, métaballes, polyèdres, bokeh, disque 3D...)
# --------------------------------------------------------------------------
def _hash01(i, k=0):
    x = math.sin(i * 12.9898 + k * 78.233) * 43758.5453
    return x - math.floor(x)


def _glow_sprite(c, col, key="_gs"):
    """Petit sprite lumineux (dégradé radial) mis en cache par couleur quantifiée."""
    cache = c.st.setdefault(key, {})
    q = (col[0] // 24, col[1] // 24, col[2] // 24)
    sp = cache.get(q)
    if sp is None:
        n = 48
        sp = pygame.Surface((n, n), pygame.SRCALPHA)
        for r in range(n // 2, 0, -1):
            k = r / (n / 2)
            a = int(255 * (1 - k) ** 1.6)
            pygame.draw.circle(sp, (col[0], col[1], col[2], a), (n // 2, n // 2), r)
        pygame.draw.circle(sp, (255, 255, 255, 235), (n // 2, n // 2), max(n // 10, 2))
        cache[q] = sp
    return sp


def _blit_sprite(s, sp, x, y, size):
    size = max(int(size), 2)
    img = pygame.transform.smoothscale(sp, (size, size)) if size != sp.get_width() else sp
    s.blit(img, (int(x - size / 2), int(y - size / 2)))


# ---- Ruban de lumière -----------------------------------------------------
def make_ribbon(freq, twist, width, name_variant=0):
    def f(s, c):
        lv = bnd(c, 64)
        t = c.t
        N = 150
        u = np.linspace(0, 1, N)
        a, b, d = freq
        th = u * TAU
        amp = 1 + .35 * c.bass
        x = np.sin(a * th + t * .35) * 1.15 * amp
        y = np.sin(b * th + t * .27 + 1.3) * .8 * amp
        z = np.cos(d * th + t * .21) * .8
        wob = np.interp(u * 63, np.arange(64), lv)
        y += np.sin(th * 7 + t * 2) * wob * .22
        P = np.stack([x, y, z], 1)
        T = np.gradient(P, axis=0)
        T /= np.linalg.norm(T, axis=1, keepdims=True) + 1e-6
        B1 = np.cross(T, np.array([0.0, 1.0, .25]))
        B1 /= np.linalg.norm(B1, axis=1, keepdims=True) + 1e-6
        B2 = np.cross(T, B1)
        tw = th * twist + t * .6
        Nn = np.cos(tw)[:, None] * B1 + np.sin(tw)[:, None] * B2
        w = (width + .10 * wob + .06 * c.bass)[:, None]
        Lp, Rp = P + Nn * w, P - Nn * w
        allp = np.concatenate([Lp, Rp, P])
        pts, zz = cam(c, allp, tilt=.5 + .2 * math.sin(t * .2), yaw=t * .18, roll=.15 * math.sin(t * .13),
                      dist=3.0, sc=.95)
        L, R_, M = pts[:N], pts[N:2 * N], pts[2 * N:]
        zL, zR = zz[:N], zz[N:2 * N]
        tris = []
        for i in range(N - 1):
            tris.append(((zL[i] + zR[i] + zL[i + 1]) / 3, i, 0))
            tris.append(((zR[i] + zL[i + 1] + zR[i + 1]) / 3, i, 1))
        tris.sort(reverse=True)
        for _, i, k in tris:
            if k == 0:
                q = (L[i], R_[i], L[i + 1])
            else:
                q = (R_[i], L[i + 1], R_[i + 1])
            hv = _hash01(i, k + name_variant * 3)
            col = tint(c.col(hv), .08 + .30 * _hash01(i, 9))
            poly(s, rgba(col, 235), q)
        line(s, (255, 255, 255, 190), M, 3)
    return f


# ---- Métaballes liquides ----------------------------------------------------
def make_meta(nballs, v0, v1, spd=1.0):
    def f(s, c):
        gw = 96
        gh = max(int(gw * c.H / max(c.W, 1)), 24)
        st = c.st
        lut = st.get("_lut")
        if lut is None or st.get("_lk") != (v0, v1, id(c.lutarr)):
            lut = np.array([c.col(v0 + (v1 - v0) * i / 63) for i in range(64)], np.uint8)
            st["_lut"], st["_lk"] = lut, (v0, v1, id(c.lutarr))
        lv = bnd(c, nballs)
        asp = c.W / max(c.H, 1)
        xs = (np.arange(gw) + .5) / gw * asp
        ys = (np.arange(gh) + .5) / gh
        X, Y = np.meshgrid(xs, ys, indexing="ij")
        F = np.zeros((gw, gh))
        t = c.t * spd
        for k in range(nballs):
            ph = k * 2.399
            bx = asp * (.5 + .36 * math.sin(t * (.31 + .07 * k) + ph))
            by = .5 + .33 * math.sin(t * (.43 + .05 * k) + ph * 1.7)
            r = (.075 + .10 * float(lv[k]) + .035 * c.bass) * (1.25 if k == 0 else 1.0)
            F += r * r / ((X - bx) ** 2 + (Y - by) ** 2 + 1e-4)
        v = np.clip(F / 3.2, 0, 1)
        idx = (v * 63).astype(int)
        rgb = lut[idx]
        al = np.clip((F - .92) * 7, 0, 1) * 235
        small = pygame.Surface((gw, gh), pygame.SRCALPHA)
        pygame.surfarray.blit_array(small, rgb)
        pa = pygame.surfarray.pixels_alpha(small)
        pa[:] = al.astype(np.uint8)
        del pa
        big = pygame.transform.smoothscale(small, (int(c.W), int(c.H)))
        s.blit(big, (int(c.m), int(c.top)))
    return f


# ---- Polyèdres flottants ----------------------------------------------------
_SOL = {}


def _solids():
    if _SOL:
        return _SOL
    cube = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
    cf = [(0, 1, 3, 2), (4, 5, 7, 6), (0, 1, 5, 4), (2, 3, 7, 6), (0, 2, 6, 4), (1, 3, 7, 5)]
    tet = np.array([[1, 1, 1], [1, -1, -1], [-1, 1, -1], [-1, -1, 1]], float)
    tf = [(0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)]
    octa = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float) * 1.3
    of = [(0, 2, 4), (0, 2, 5), (0, 3, 4), (0, 3, 5), (1, 2, 4), (1, 2, 5), (1, 3, 4), (1, 3, 5)]
    _SOL["cube"] = (cube, cf)
    _SOL["tet"] = (tet * 1.15, tf)
    _SOL["octa"] = (octa, of)
    return _SOL


def make_poly(count, fill_n=2, filled=True):
    def f(s, c):
        sol = _solids()
        names = list(sol)
        lv = bnd(c, count)
        t = c.t
        items = []
        for k in range(count):
            nm = names[k % 3]
            V, F = sol[nm]
            ox = (((_hash01(k, 1) * 2 - 1) * 1.25) + .25 * math.sin(t * .3 + k)) * (c.W / max(c.H, 1)) * 1.25
            oy = (_hash01(k, 2) * 2 - 1) * .95 + .15 * math.sin(t * .4 + k * 1.7)
            oz = (_hash01(k, 3) - .5) * 1.2
            sz = (.22 + .26 * _hash01(k, 4)) * (1 + .75 * float(lv[k]) + .25 * c.bass)
            ang = (t * (.3 + _hash01(k, 5)) * (1 if k % 2 else -1), t * (.25 + _hash01(k, 6)), t * .2 * _hash01(k, 7))
            W3 = rot3(V * sz, *ang) + np.array([ox, oy, oz])
            items.append((oz, k, nm, F, W3))
        items.sort(reverse=True)
        for oz, k, nm, F, W3 in items:
            pts, z = cam(c, W3, 0, 0, 0, dist=3.0, sc=.85)
            if filled:
                for j in range(fill_n):
                    fi = int(_hash01(k, 20 + j) * len(F)) % len(F)
                    col = tint(c.col(_hash01(k, 30 + j)), .62)
                    poly(s, rgba(col, 235), [pts[i] for i in F[fi]])
            for face in F:
                line(s, (255, 255, 255, 220), [pts[i] for i in face], 1, True)
            for p in pts:
                dot(s, (255, 255, 255, 255), p[0], p[1], 2.2)
    return f


# ---- Anneau d'étincelles ------------------------------------------------------
def make_sparkring(nd=64, streaks=110, rr=.52):
    def f(s, c):
        cx, cy, R = geo(c)
        lv = bnd(c, nd // 2)
        lv = np.concatenate([lv, lv[::-1]])
        t = c.t
        st = c.st
        sk = st.get("_sk")
        if sk is None:
            sk = [(_hash01(i, 5) * TAU, .3 + _hash01(i, 6) * 1.4, _hash01(i, 7)) for i in range(streaks)]
            st["_sk"] = sk
        rad0 = R * rr * (1 + .12 * c.bass)
        for ang, ln, ph in sk:
            a = ang + t * .05
            lvl = float(lv[int(ang / TAU * nd) % nd])
            L = R * ln * (.4 + 1.6 * lvl)
            r0 = rad0 * (1.02 + .1 * ph)
            ca, sa = math.cos(a), math.sin(a)
            line(s, (210, 210, 220, 60 + int(70 * lvl)), [(cx + ca * r0, cy + sa * r0), (cx + ca * (r0 + L), cy + sa * (r0 + L))], 1)
        for i in range(nd):
            a = i / nd * TAU + t * .05
            v = float(lv[i])
            r = rad0 * (1 + .22 * v + .05 * math.sin(t * 3 + i * 1.3) + (.1 * _hash01(i, 2)))
            col = c.col(i / nd)
            _blit_sprite(s, _glow_sprite(c, col), cx + math.cos(a) * r, cy + math.sin(a) * r, R * (.09 + .10 * v))
    return f


# ---- Bokeh géant ----------------------------------------------------------------
def make_bokeh(n=34, pastel=False):
    def f(s, c):
        st = c.st
        W, H = c.W, c.H
        ps = st.get("_b")
        if ps is None or len(ps) != n:
            ps = [[_hash01(i, 1), _hash01(i, 2), (_hash01(i, 3) - .5) * .05, (_hash01(i, 4) - .5) * .05,
                   .03 + .10 * _hash01(i, 5) ** 2, _hash01(i, 6), 1 + .5 * _hash01(i, 8) * (i % 3 == 0)] for i in range(n)]
            st["_b"] = ps
        lv = bnd(c, n)
        for i, p in enumerate(ps):
            p[0] = (p[0] + p[2] * c.dt * (1 + 2 * c.bass)) % 1.0
            p[1] = (p[1] + p[3] * c.dt * (1 + 2 * c.bass)) % 1.0
            v = float(lv[i])
            r = p[4] * min(W, H) * (1 + .7 * v + .25 * c.bass)
            x, y = c.m + p[0] * W, c.top + p[1] * H
            ca = c.col(p[5])
            cb = c.col((p[5] + .5) % 1.0)
            if pastel:
                ca = tint(ca, .4)
            rect = pygame.Rect(int(x - r), int(y - r / p[6]), int(2 * r), int(2 * r / p[6]))
            pygame.draw.ellipse(s, rgba(cb, 235), rect)
            inner = rect.inflate(-max(int(r * .28), 4), -max(int(r * .28 / p[6]), 4))
            if inner.w > 2 and inner.h > 2:
                pygame.draw.ellipse(s, rgba(ca, 245), inner)
            if r > 14:
                pygame.draw.ellipse(s, (255, 255, 255, 120), pygame.Rect(int(x - r * .35), int(y - r * .5 / p[6]), int(r * .4), int(r * .25 / p[6])))
        w = wv(c, 24)
        for k in range(3):
            pts = [(c.m + j / 23 * W, c.top + H * (.25 + .25 * k) + w[j] * H * .12 + math.sin(c.t * .8 + k) * H * .05) for j in range(24)]
            line(s, (235, 235, 235, 190), pts, 2)
    return f


# ---- Solides rayés ---------------------------------------------------------------
def make_striped(count=7, gap=6):
    def f(s, c):
        sol = _solids()
        size = s.get_size()
        tmp = c.st.get("_tmp")
        if tmp is None or tmp.get_size() != size:
            tmp = pygame.Surface(size, pygame.SRCALPHA)
            c.st["_tmp"] = tmp
        tmp.fill((0, 0, 0, 0))
        lv = bnd(c, count)
        t = c.t
        items = []
        for k in range(count):
            ox = ((_hash01(k, 11) * 2 - 1) * 1.2 + .2 * math.sin(t * .35 + k)) * (c.W / max(c.H, 1)) * 1.2
            oy = (_hash01(k, 12) * 2 - 1) * .95 + .12 * math.sin(t * .5 + k * 2)
            oz = (_hash01(k, 13) - .5) * 1.4
            items.append((oz, k, ox, oy))
        items.sort(reverse=True)
        for oz, k, ox, oy in items:
            col = tint(c.col(_hash01(k, 14)), .3)
            sz = (.2 + .2 * _hash01(k, 15)) * (1 + .8 * float(lv[k]) + .3 * c.bass)
            if k % 3 == 2:
                P, z = cam(c, np.array([[ox, oy, oz]]), 0, 0, 0, 3.0, .85)
                r = sz * min(c.W, c.H) * .85 / max(float(z[0]), .2)
                p = (int(P[0][0]), int(P[0][1]))
                pygame.draw.circle(tmp, shade(col, .45) + (255,), p, int(r))
                pygame.draw.circle(tmp, tint(col, .25) + (255,), (p[0] - int(r * .25), p[1] - int(r * .3)), max(int(r * .55), 1))
                continue
            V, F = sol["cube"] if k % 3 == 0 else sol["tet"]
            ang = (t * (.4 + _hash01(k, 16)), t * (.3 + _hash01(k, 17)), t * .25 * _hash01(k, 18))
            Vr = rot3(V * sz, *ang)
            W3 = Vr + np.array([ox, oy, oz])
            pts, zz = cam(c, W3, 0, 0, 0, 3.0, .85)
            fs = sorted(F, key=lambda fc: -float(np.mean([zz[i] for i in fc])))
            for fc in fs:
                nrm = np.cross(Vr[fc[1]] - Vr[fc[0]], Vr[fc[2]] - Vr[fc[0]])
                nrm = nrm / (np.linalg.norm(nrm) + 1e-6)
                sh = .35 + .65 * abs(float(nrm @ np.array([.4, .6, .7])))
                poly(tmp, shade(col, sh) + (255,), [pts[i] for i in fc])
        for y in range(0, size[1], gap):
            tmp.fill((0, 0, 0, 0), (0, y, size[0], gap // 2 + 1))
        s.blit(tmp, (0, 0))
    return f


# ---- Disque spectral 3D ------------------------------------------------------------
def make_disc(n=128, tilt=1.15, spike_r=.62):
    def f(s, c):
        h = bnd(c, n // 2)
        lv = np.concatenate([h, h[::-1]])
        t = c.t
        ang = np.arange(n) / n * TAU + t * .08
        ca, sa = np.cos(ang), np.sin(ang)
        r0, r1 = .26, 1.15
        a = np.stack([ca * r0, np.zeros(n), sa * r0], 1)
        b = np.stack([ca * r1, np.zeros(n), sa * r1], 1)
        m = np.stack([ca * spike_r, np.zeros(n), sa * spike_r], 1)
        tp = m + np.stack([np.zeros(n), (lv * 1.5 + .03) * (1 + .3 * c.bass), np.zeros(n)], 1)
        pts, z = cam(c, np.concatenate([a, b, m, tp]), tilt, t * .05, 0, 3.0, 1.2, 0, c.H * .08)
        A, B, M, T = pts[:n], pts[n:2 * n], pts[2 * n:3 * n], pts[3 * n:]
        ring = np.stack([np.cos(np.linspace(0, TAU, 60)) * r0 * .98, np.zeros(60), np.sin(np.linspace(0, TAU, 60)) * r0 * .98], 1)
        rp, _ = cam(c, ring, tilt, t * .05, 0, 3.0, 1.2, 0, c.H * .08)
        poly(s, (0, 0, 0, 255), rp)
        order = np.argsort(-z[2 * n:3 * n])
        for i in range(n):
            line(s, rgba(c.col(i / n), 150), [A[i], B[i]], 1)
        for i in order:
            line(s, c.col(float(i) / n), [M[i], T[i]], 2)
    return f


# ---- Fantôme RGB (aberration chromatique) -----------------------------------------------
def make_ghost(inner=.3, lobes=1.0, rings=False):
    def f(s, c):
        cx, cy, R = geo(c)
        side = int(R * 2.5)
        st = c.st
        if st.get("_sz") != side:
            st["_sz"] = side
            st["_acc"] = pygame.Surface((side, side))
            st["_ch"] = pygame.Surface((side, side))
        acc, ch = st["_acc"], st["_ch"]
        acc.fill((0, 0, 0))
        n = 96
        h = smooth(bnd(c, n // 2), 3)
        lv = np.concatenate([h, h[::-1]])
        th = np.arange(n) / n * TAU
        t = c.t
        mid = side / 2
        for k, colr in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255))):
            ph = t * (.45 + .12 * k) + k * 2.1
            off = R * (.07 + .12 * c.bass)
            ox = math.cos(ph) * off
            oy = math.sin(ph * 1.3) * off
            rot = t * .15 * (k + 1)
            r_out = R * (.55 + .05 * k) * (1 + lobes * .55 * np.roll(lv, k * 8) + .04 * np.sin(th * 3 + ph))
            outer = np.stack([mid + ox + np.cos(th + rot) * r_out, mid + oy + np.sin(th + rot) * r_out], 1)
            r_in = R * inner * (1 + .35 * np.roll(lv, -k * 6) * (1 if rings else 0)) * np.ones(n)
            innerp = np.stack([mid + ox + np.cos(th) * r_in, mid + oy + np.sin(th) * r_in], 1)
            ch.fill((0, 0, 0))
            pygame.draw.polygon(ch, (255, 255, 255), outer.tolist())
            pygame.draw.polygon(ch, (0, 0, 0), innerp.tolist())
            ch.fill(colr, special_flags=pygame.BLEND_RGB_MULT)
            acc.blit(ch, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
        acc.set_colorkey((0, 0, 0))
        s.blit(acc, (int(cx - mid), int(cy - mid)))
    return f


add("Ruban de lumière", "Studio", make_ribbon((2, 3, 1), 1.5, .11))
add("Ruban hélice", "Studio", make_ribbon((1, 2, 3), 2.5, .15, 1))
add("Ruban nœud", "Studio", make_ribbon((3, 2, 5), 1.0, .08, 2))
add("Métaballes liquides", "Studio", make_meta(7, .05, .55))
add("Métaballes lave", "Studio", make_meta(9, .65, .98, 1.3))
add("Polyèdres flottants", "Studio", make_poly(11, 2, True))
add("Polyèdres fil de fer", "Studio", make_poly(14, 0, False))
add("Anneau d'étincelles", "Studio", make_sparkring())
add("Anneau hyperespace", "Studio", make_sparkring(48, 220, .4))
add("Bokeh géant", "Studio", make_bokeh(34))
add("Bokeh pastel", "Studio", make_bokeh(46, True))
add("Solides rayés", "Studio", make_striped(8, 6))
add("Solides rayés fins", "Studio", make_striped(10, 5))
add("Disque spectral 3D", "Studio", make_disc(128, 1.15))
add("Disque spectral dense", "Studio", make_disc(180, .95, .5))
add("Fantôme RGB", "Studio", make_ghost(.3, 1.0))
add("Fantôme RGB étoilé", "Studio", make_ghost(.22, 1.5, True))




# --------------------------------------------------------------------------
# FUSIONS  (deux visualiseurs combinés)
# --------------------------------------------------------------------------
def _child(c, sub, **kw):
    ch = copy.copy(c)
    ch.st = c.st.setdefault(sub, {})
    for k, v in kw.items():
        setattr(ch, k, v)
    return ch


def _tmp(c, key, size):
    t = c.st.get(key)
    if t is None or t.get_size() != size:
        t = pygame.Surface(size, pygame.SRCALPHA)
        c.st[key] = t
    t.fill((0, 0, 0, 0))
    return t


def fusion_fn(fa, fb, mode):
    def f(s, c):
        size = s.get_size()
        if mode == "overlay":
            fa(s, _child(c, "a"))
            fb(s, _child(c, "b"))
        elif mode == "layer":
            fa(s, _child(c, "a"))
            t = _tmp(c, "_t", size)
            fb(t, _child(c, "b"))
            t.set_alpha(170)
            s.blit(t, (0, 0))
        elif mode == "rotate":
            fa(s, _child(c, "a"))
            t = _tmp(c, "_t", size)
            fb(t, _child(c, "b"))
            sc = .72
            r = pygame.transform.rotozoom(t, (c.t * 14) % 360, sc)
            s.blit(r, r.get_rect(center=(size[0] // 2, size[1] // 2)))
        elif mode == "inset":
            fa(s, _child(c, "a"))
            t = _tmp(c, "_t", size)
            fb(t, _child(c, "b"))
            w, h = int(size[0] * .46), int(size[1] * .46)
            small = pygame.transform.smoothscale(t, (max(2, w), max(2, h)))
            pos = ((size[0] - w) // 2, (size[1] - h) // 2)
            pygame.draw.rect(s, (8, 8, 18, 150), (pos[0] - 6, pos[1] - 6, w + 12, h + 12), 0, 12)
            s.blit(small, pos)
            pygame.draw.rect(s, rgba(c.col(.6), 200), (pos[0] - 6, pos[1] - 6, w + 12, h + 12), 2, 12)
        elif mode == "splitv":
            half = c.W / 2
            fa(s, _child(c, "a", W=half))
            fb(s, _child(c, "b", W=half, m=c.m + half))
        elif mode == "splith":
            half = c.H / 2
            fa(s, _child(c, "a", H=half, bottom=c.top + half))
            fb(s, _child(c, "b", H=half, top=c.top + half))
        else:  # mirror
            fa(s, _child(c, "a"))
            t = _tmp(c, "_t", size)
            fb(t, _child(c, "b"))
            s.blit(pygame.transform.flip(t, False, True), (0, 0))
    return f


MODES = ["overlay", "layer", "rotate", "inset", "splitv", "splith", "mirror"]
MODE_NAMES = {"overlay": "×", "layer": "+", "rotate": "~", "inset": "dans", "splitv": "|", "splith": "—", "mirror": "//"}
FUSION_PAIRS = [
    ("Barres", "Radial"), ("Lignes", "Particules"), ("3D", "Particules"), ("Géométrie", "Radial"),
    ("3D", "Lignes"), ("Rétro", "Particules"), ("Barres", "Géométrie"), ("Radial", "Particules"),
    ("3D", "Géométrie"), ("Barres", "Lignes"), ("Rétro", "Lignes"), ("Barres", "Particules"),
    ("Radial", "Lignes"), ("3D", "Radial"), ("Géométrie", "Particules"), ("Rétro", "Géométrie"),
    ("3D", "Barres"), ("Radial", "Rétro"),
]


def make_fusions(count=42):
    rng = random.Random(20260101)
    by = {}
    for name, cat, fn in REG:
        by.setdefault(cat, []).append((name, fn))
    out, used = [], set()
    k = 0
    guard = 0
    while len(out) < count and guard < 2000:
        guard += 1
        ca, cb = FUSION_PAIRS[k % len(FUSION_PAIRS)]
        mode = MODES[(k // 2 + k) % len(MODES)]
        k += 1
        (na, fa), (nb, fb) = rng.choice(by[ca]), rng.choice(by[cb])
        if na == nb or (na, nb) in used:
            continue
        used.add((na, nb))
        out.append((f"{na} {MODE_NAMES[mode]} {nb}", "Fusions", fusion_fn(fa, fb, mode)))
    return out


CATEGORIES = ["Barres", "Radial", "Lignes", "Particules", "Géométrie", "3D", "Rétro", "Studio", "Fusions"]


def build():
    """Renvoie la liste complète [(nom, catégorie, fonction)]."""
    return list(REG) + make_fusions()
