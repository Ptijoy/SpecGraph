# by Ptijoy
"""
Mode fond d'écran (Windows 10/11) : la fenêtre est glissée entre le papier peint et les
icônes du bureau. Elle n'y reçoit plus ni souris ni clavier : une icône près de l'horloge
permet de la piloter et de revenir à la fenêtre normale.
"""
import ctypes
import os
import sys
import threading
from collections import deque

_u = None
if os.name == "nt":
    from ctypes import wintypes as wt

    _u = ctypes.WinDLL("user32")
    _k = ctypes.WinDLL("kernel32")
    _sh = ctypes.WinDLL("shell32")
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    ENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

    class WNDCLASS(ctypes.Structure):
        _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HANDLE),
                    ("hCursor", wt.HANDLE), ("hbrBackground", wt.HANDLE), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR)]

    class NOTIFYICONDATA(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                    ("uCallbackMessage", wt.UINT), ("hIcon", wt.HANDLE), ("szTip", wt.WCHAR * 128),
                    ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                    ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                    ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HANDLE)]

    def _sig(lib, name, res, *args):
        f = getattr(lib, name)
        f.restype, f.argtypes = res, args

    _sig(_u, "FindWindowW", wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    _sig(_u, "FindWindowExW", wt.HWND, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    _sig(_u, "SendMessageTimeoutW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM, wt.UINT, wt.UINT, ctypes.c_void_p)
    _sig(_u, "EnumWindows", wt.BOOL, ENUMPROC, wt.LPARAM)
    _sig(_u, "GetWindowLongW", ctypes.c_long, wt.HWND, ctypes.c_int)
    _sig(_u, "SetWindowLongW", ctypes.c_long, wt.HWND, ctypes.c_int, ctypes.c_long)
    _sig(_u, "SetLayeredWindowAttributes", wt.BOOL, wt.HWND, wt.DWORD, ctypes.c_ubyte, wt.DWORD)
    _sig(_u, "SetParent", wt.HWND, wt.HWND, wt.HWND)
    _sig(_u, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
    _sig(_u, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT)
    _sig(_u, "GetWindowRect", wt.BOOL, wt.HWND, ctypes.POINTER(wt.RECT))
    _sig(_u, "ScreenToClient", wt.BOOL, wt.HWND, ctypes.POINTER(wt.POINT))
    _sig(_u, "MonitorFromWindow", wt.HANDLE, wt.HWND, wt.DWORD)
    _sig(_u, "MonitorFromPoint", wt.HANDLE, wt.POINT, wt.DWORD)
    _sig(_u, "GetMonitorInfoW", wt.BOOL, wt.HANDLE, ctypes.POINTER(MONITORINFO))
    _sig(_u, "ShowWindow", wt.BOOL, wt.HWND, ctypes.c_int)
    _sig(_u, "RedrawWindow", wt.BOOL, wt.HWND, ctypes.c_void_p, wt.HANDLE, wt.UINT)
    _sig(_u, "GetForegroundWindow", wt.HWND)
    _sig(_u, "GetClassNameW", ctypes.c_int, wt.HWND, wt.LPWSTR, ctypes.c_int)
    for _n in ("IsZoomed", "IsWindow", "SetForegroundWindow", "DestroyWindow"):
        _sig(_u, _n, wt.BOOL, wt.HWND)
    _sig(_u, "DefWindowProcW", LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    _sig(_u, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    _sig(_u, "RegisterClassW", wt.ATOM, ctypes.POINTER(WNDCLASS))
    _sig(_u, "UnregisterClassW", wt.BOOL, wt.LPCWSTR, wt.HINSTANCE)
    _sig(_u, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
         ctypes.c_int, ctypes.c_int, wt.HWND, wt.HANDLE, wt.HINSTANCE, ctypes.c_void_p)
    _sig(_u, "GetMessageW", ctypes.c_int, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT)
    _sig(_u, "DispatchMessageW", LRESULT, ctypes.POINTER(wt.MSG))
    _sig(_u, "LoadImageW", wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT)
    _sig(_u, "LoadIconW", wt.HANDLE, wt.HINSTANCE, ctypes.c_void_p)
    _sig(_u, "DestroyIcon", wt.BOOL, wt.HANDLE)
    _sig(_u, "CreatePopupMenu", wt.HANDLE)
    _sig(_u, "AppendMenuW", wt.BOOL, wt.HANDLE, wt.UINT, ctypes.c_size_t, wt.LPCWSTR)
    _sig(_u, "TrackPopupMenu", ctypes.c_int, wt.HANDLE, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, ctypes.c_void_p)
    _sig(_u, "DestroyMenu", wt.BOOL, wt.HANDLE)
    _sig(_k, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
    _sig(_sh, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ctypes.POINTER(NOTIFYICONDATA))
    _sig(_sh, "ExtractIconExW", wt.UINT, wt.LPCWSTR, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wt.HANDLE), wt.UINT)

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_CHILD, WS_POPUP, WS_FRAME = 0x40000000, 0x80000000, 0x00CF0000
WS_EX_LAYERED, WS_EX_NOREDIRECTIONBITMAP = 0x00080000, 0x00200000
SWP_FLAGS = 0x0010 | 0x0020 | 0x0040  # NOACTIVATE | FRAMECHANGED | SHOWWINDOW


def _long(v):
    return ctypes.c_long(v).value


def _find_host():
    """(parent, vue des icônes ou None, papier peint ou None). La vue n'est renseignée que sur
    Windows 11 24H2 et suivants, où tout est enfant de Progman."""
    progman = _u.FindWindowW("Progman", None)
    if not progman:
        return None, None, None
    # demande (non documentée, stable depuis Windows 8) de créer la couche WorkerW sous les icônes
    _u.SendMessageTimeoutW(progman, 0x052C, 0xD, 0x1, 0, 1000, None)
    if _u.GetWindowLongW(progman, GWL_EXSTYLE) & WS_EX_NOREDIRECTIONBITMAP:
        view = _u.FindWindowExW(progman, None, "SHELLDLL_DefView", None)
        return (progman if view else None), view, _u.FindWindowExW(progman, None, "WorkerW", None)
    found = []

    def cb(h, _):
        if _u.FindWindowExW(h, None, "SHELLDLL_DefView", None):
            found.append(_u.FindWindowExW(None, h, "WorkerW", None))
        return True

    _u.EnumWindows(ENUMPROC(cb), 0)
    return next((h for h in found if h), None), None, None


def desktop_ready():
    return bool(_find_host()[0])


def _monitor_rect(point):
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    _u.GetMonitorInfoW(_u.MonitorFromPoint(wt.POINT(*point), 2), ctypes.byref(mi))  # 2 : le plus proche
    m = mi.rcMonitor
    return m.left, m.top, m.right, m.bottom


class Wallpaper:
    """Accroche une fenêtre derrière les icônes, sur l'écran où elle se trouve."""

    def __init__(self):
        self.hwnd = self.parent = None
        self.saved = None
        self.center = (0, 0)
        self.rect = None

    def attach(self, hwnd):
        parent, view, worker = _find_host()
        if not parent:
            return False
        if self.saved is None:  # conservé si la fenêtre est recréée après un redémarrage de l'Explorateur
            zoomed = bool(_u.IsZoomed(hwnd))
            r = wt.RECT()
            _u.GetWindowRect(hwnd, ctypes.byref(r))
            self.center = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
            if zoomed:
                _u.ShowWindow(hwnd, 9)
                _u.GetWindowRect(hwnd, ctypes.byref(r))
            self.saved = dict(style=_u.GetWindowLongW(hwnd, GWL_STYLE), ex=_u.GetWindowLongW(hwnd, GWL_EXSTYLE),
                              rect=(r.left, r.top, r.right - r.left, r.bottom - r.top), zoomed=zoomed)
        self.hwnd, self.parent, self.view, self.worker = hwnd, parent, view, worker
        _u.SetWindowLongW(hwnd, GWL_STYLE, _long((self.saved["style"] & ~(WS_FRAME | WS_POPUP)) | WS_CHILD))
        if view:  # Progman n'a plus de surface propre : seule une fenêtre « layered » y est affichée
            _u.SetWindowLongW(hwnd, GWL_EXSTYLE, _long(self.saved["ex"] | WS_EX_LAYERED))
            _u.SetLayeredWindowAttributes(hwnd, 0, 255, 2)
        _u.SetParent(hwnd, parent)
        if _u.GetAncestor(hwnd, 1) != parent:
            self.detach()
            return False
        self.rect = None
        self.fit()
        return True

    def fit(self):
        """Recouvre l'écran ; à rappeler régulièrement (changement de résolution ou d'écrans)."""
        l, t, r, b = _monitor_rect(self.center)
        cur = wt.RECT()
        _u.GetWindowRect(self.hwnd, ctypes.byref(cur))
        if self.rect == (l, t, r, b) == (cur.left, cur.top, cur.right, cur.bottom):
            return
        self.rect = (l, t, r, b)
        p = wt.POINT(l, t)
        _u.ScreenToClient(self.parent, ctypes.byref(p))
        _u.SetWindowPos(self.hwnd, self.view, p.x, p.y, r - l, b - t, SWP_FLAGS)  # juste sous les icônes
        if self.view and self.worker:
            _u.SetWindowPos(self.worker, 1, 0, 0, 0, 0, 0x0013)  # papier peint tout au fond

    def alive(self):
        """Faux si l'Explorateur a redémarré : il emporte nos fenêtres avec le bureau."""
        return bool(_u.IsWindow(self.hwnd) and _u.IsWindow(self.parent))

    def covered(self):
        """Vrai si une fenêtre agrandie ou en plein écran cache le fond : inutile de dessiner."""
        fg = _u.GetForegroundWindow()
        if not fg:
            return False
        name = ctypes.create_unicode_buffer(64)
        _u.GetClassNameW(fg, name, 64)
        if name.value in ("Progman", "WorkerW"):
            return False
        if _u.MonitorFromWindow(fg, 2) != _u.MonitorFromPoint(wt.POINT(*self.center), 2):
            return False
        if _u.IsZoomed(fg):
            return True
        r = wt.RECT()
        _u.GetWindowRect(fg, ctypes.byref(r))
        l, t, rr, b = self.rect
        return r.left <= l and r.top <= t and r.right >= rr and r.bottom >= b

    def detach(self):
        st, hwnd, self.saved = self.saved, self.hwnd, None
        if st is None or not _u.IsWindow(hwnd):
            return
        _u.SetParent(hwnd, None)
        _u.SetWindowLongW(hwnd, GWL_STYLE, st["style"])
        _u.SetWindowLongW(hwnd, GWL_EXSTYLE, st["ex"])
        _u.SetWindowPos(hwnd, 0, *st["rect"], 0x0020 | 0x0040)
        if st["zoomed"]:
            _u.ShowWindow(hwnd, 3)
        _u.RedrawWindow(self.parent, None, None, 0x0001 | 0x0004 | 0x0080)  # efface la dernière image
        _u.SetForegroundWindow(hwnd)


class Tray(threading.Thread):
    """Icône de la zone de notification ; les choix sont déposés dans `cmds`."""
    CLS = "SpecGraphTray"
    WM_TRAY, WM_CLOSE = 0x8001, 0x0010
    MENU = [(1, "Quitter le mode fond d'écran", "exit"), (2, "Visualiseur suivant", "next"),
            (3, "Visualiseur aléatoire", "rand"), (0, None, None), (4, "Fermer SpecGraph", "quit")]

    def __init__(self):
        super().__init__(daemon=True)
        self.cmds = deque()
        self.ok = False
        self._ready = threading.Event()
        self._hwnd = None

    def open(self):
        self.start()
        self._ready.wait(3)
        return self.ok

    def close(self):
        if self._hwnd:
            _u.PostMessageW(self._hwnd, self.WM_CLOSE, 0, 0)
            self.join(2)

    @staticmethod
    def _icon():
        """(icône, à libérer ?)"""
        if getattr(sys, "frozen", False):
            h = wt.HANDLE()
            _sh.ExtractIconExW(sys.executable, 0, None, ctypes.byref(h), 1)
            icon = h.value
        else:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "specgraph.ico")
            icon = _u.LoadImageW(None, path, 1, 0, 0, 0x0010 | 0x0040)
        return (icon, True) if icon else (_u.LoadIconW(None, 32512), False)

    def _menu(self, hwnd):
        menu = _u.CreatePopupMenu()
        for i, label, _ in self.MENU:
            _u.AppendMenuW(menu, 0 if label else 0x0800, i, label)
        p = wt.POINT()
        _u.GetCursorPos(ctypes.byref(p))
        _u.SetForegroundWindow(hwnd)  # sinon le menu ne se ferme pas en cliquant ailleurs
        choice = _u.TrackPopupMenu(menu, 0x0100 | 0x0002, p.x, p.y, 0, hwnd, None)
        _u.DestroyMenu(menu)
        self.cmds.extend(cmd for i, _, cmd in self.MENU if i and i == choice)

    def run(self):
        try:
            self._loop()
        finally:
            self._ready.set()

    def _loop(self):
        inst = _k.GetModuleHandleW(None)
        restarted = _u.RegisterWindowMessageW("TaskbarCreated")
        nid = NOTIFYICONDATA()

        def proc(hwnd, msg, wp, lp):
            if msg == self.WM_TRAY:
                if lp == 0x0203:  # double-clic
                    self.cmds.append("exit")
                elif lp == 0x0205:  # clic droit
                    self._menu(hwnd)
                return 0
            if msg == restarted:  # l'Explorateur a redémarré : on remet l'icône
                _sh.Shell_NotifyIconW(0, ctypes.byref(nid))
            elif msg == self.WM_CLOSE:
                _u.DestroyWindow(hwnd)
                return 0
            elif msg == 0x0002:
                _u.PostQuitMessage(0)
                return 0
            return _u.DefWindowProcW(hwnd, msg, wp, lp)

        wc = WNDCLASS()
        wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = WNDPROC(proc), inst, self.CLS
        _u.RegisterClassW(ctypes.byref(wc))
        self._hwnd = _u.CreateWindowExW(0, self.CLS, "SpecGraph", 0, 0, 0, 0, 0, None, None, inst, None)
        icon, owned = self._icon()
        try:
            if not self._hwnd:
                return
            nid.cbSize, nid.hWnd, nid.uID = ctypes.sizeof(nid), self._hwnd, 1
            nid.uFlags, nid.uCallbackMessage, nid.hIcon = 0x1 | 0x2 | 0x4 | 0x10, self.WM_TRAY, icon
            nid.szTip = "SpecGraph : fond d'écran"
            nid.szInfoTitle = "SpecGraph est en fond d'écran"
            nid.szInfo = "Double-clic sur cette icône pour revenir à la fenêtre, clic droit pour le menu."
            self.ok = bool(_sh.Shell_NotifyIconW(0, ctypes.byref(nid)))
            nid.uFlags &= ~0x10  # l'info-bulle n'est montrée qu'une fois
            if not self.ok:
                _u.DestroyWindow(self._hwnd)
                return
            self._ready.set()
            msg = wt.MSG()
            while _u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                _u.DispatchMessageW(ctypes.byref(msg))
            _sh.Shell_NotifyIconW(2, ctypes.byref(nid))
        finally:
            self._hwnd = None
            if owned:
                _u.DestroyIcon(icon)
            _u.UnregisterClassW(self.CLS, inst)


SUPPORTED = _u is not None
