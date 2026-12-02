"""Integración con el shell de Windows vía ctypes (sin dependencias):
- posición de la barra de tareas y del área de notificaciones
- mantener una ventana por encima de la barra (HWND_TOPMOST)
- ícono en la bandeja con menú de clic derecho
"""
import ctypes
import os
import struct
import threading
from ctypes import wintypes as W

IS_WIN = os.name == "nt"
if IS_WIN:
    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)

    class APPBARDATA(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uCallbackMessage", W.UINT), ("uEdge", W.UINT),
                    ("rc", W.RECT), ("lParam", W.LPARAM)]

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                    ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                    ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                    ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                    ("guidItem", GUID), ("hBalloonIcon", W.HICON)]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                    ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                    ("lpszClassName", W.LPCWSTR), ("hIconSm", W.HICON)]

    user32.FindWindowW.restype = W.HWND
    user32.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
    user32.FindWindowExW.restype = W.HWND
    user32.FindWindowExW.argtypes = [W.HWND, W.HWND, W.LPCWSTR, W.LPCWSTR]
    user32.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
    user32.GetAncestor.restype = W.HWND
    user32.GetAncestor.argtypes = [W.HWND, W.UINT]
    user32.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
    user32.DefWindowProcW.restype = LRESULT
    user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    user32.CreateWindowExW.restype = W.HWND
    user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.LoadImageW.restype = W.HANDLE
    user32.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
    user32.CreatePopupMenu.restype = W.HMENU
    user32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR]
    user32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID]
    user32.DestroyMenu.argtypes = [W.HMENU]
    user32.DestroyIcon.argtypes = [W.HICON]
    user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    user32.SetForegroundWindow.argtypes = [W.HWND]
    user32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
    user32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
    user32.DestroyWindow.argtypes = [W.HWND]
    user32.RegisterWindowMessageW.argtypes = [W.LPCWSTR]
    shell32.Shell_NotifyIconW.argtypes = [W.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.SHAppBarMessage.restype = ctypes.c_size_t
    shell32.SHAppBarMessage.argtypes = [W.DWORD, ctypes.POINTER(APPBARDATA)]
    kernel32.GetModuleHandleW.restype = W.HMODULE
    kernel32.GetModuleHandleW.argtypes = [W.LPCWSTR]


# ------------------------------------------------------------------ barra de tareas
def taskbar():
    """{'rect': (l,t,r,b), 'edge': 'bottom|top|left|right', 'tray_left': x, 'tray_top': y} o None."""
    if not IS_WIN:
        return None
    ab = APPBARDATA()
    ab.cbSize = ctypes.sizeof(ab)
    if not shell32.SHAppBarMessage(5, ctypes.byref(ab)):  # ABM_GETTASKBARPOS
        return None
    edge = {0: "left", 1: "top", 2: "right", 3: "bottom"}.get(ab.uEdge, "bottom")
    rc = (ab.rc.left, ab.rc.top, ab.rc.right, ab.rc.bottom)
    tray_left, tray_top = rc[2] - 320, rc[3] - 200
    tw = user32.FindWindowW("Shell_TrayWnd", None)
    if tw:
        n = user32.FindWindowExW(tw, None, "TrayNotifyWnd", None)
        if n:
            r = W.RECT()
            user32.GetWindowRect(n, ctypes.byref(r))
            tray_left, tray_top = r.left, r.top
    return {"rect": rc, "edge": edge, "tray_left": tray_left, "tray_top": tray_top}


def toplevel_hwnd(tk_widget):
    return user32.GetAncestor(W.HWND(tk_widget.winfo_id()), 2) if IS_WIN else None  # GA_ROOT


def keep_on_top(hwnd):
    """Vuelve a poner la ventana por encima de todo (la barra de tareas se le sube al tocarla)."""
    if IS_WIN and hwnd:
        # HWND_TOPMOST, SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE|SWP_NOOWNERZORDER
        user32.SetWindowPos(hwnd, W.HWND(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010 | 0x0200)


# ------------------------------------------------------------------ ícono .ico generado
def make_icon(path, levels, size=32):
    """Escribe un .ico con mini barras (levels: lista de (free_pct|None, (r,g,b)))."""
    px = [[(0, 0, 0, 0)] * size for _ in range(size)]
    bg = (35, 38, 46, 255)
    rad = 6
    for y in range(size):
        for x in range(size):
            dx = max(rad - x, 0, x - (size - 1 - rad))
            dy = max(rad - y, 0, y - (size - 1 - rad))
            if dx * dx + dy * dy <= rad * rad:
                px[y][x] = bg
    n = max(1, min(5, len(levels)))
    levels = (levels or [(None, (120, 120, 120))])[:n]
    gap, top, bottom = 2, 5, size - 5
    bw = max(2, (size - 10 - gap * (n - 1)) // n)
    x0 = (size - (bw * n + gap * (n - 1))) // 2
    for i, (free, rgb) in enumerate(levels):
        x1 = x0 + i * (bw + gap)
        h = bottom - top
        fill = 0 if free is None else int(round(h * max(0, min(100, free)) / 100.0))
        for y in range(top, bottom):
            col = (70, 74, 86, 255)
            if y >= bottom - fill:
                col = rgb + (255,)
            for x in range(x1, x1 + bw):
                px[y][x] = col
    xor = b"".join(struct.pack("BBBB", b, g, r, a) for row in reversed(px) for (r, g, b, a) in row)
    andmask = b"\x00" * (((size + 31) // 32) * 4 * size)
    bih = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(xor) + len(andmask), 0, 0, 0, 0)
    img = bih + xor + andmask
    header = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(img), 22)
    with open(path, "wb") as fh:
        fh.write(header + img)


# ------------------------------------------------------------------ bandeja
WM_APP_TRAY = 0x8000 + 1
WM_APP_MENU = 0x8000 + 2


def force_front(hwnd):
    """Trae una ventana al frente (para diálogos)."""
    if IS_WIN and hwnd:
        user32.SetForegroundWindow(hwnd)
        keep_on_top(hwnd)


class Tray:
    """Ícono de bandeja en un hilo propio. on_command(nombre) se llama desde ese hilo."""

    def __init__(self, on_command, icon_path, tooltip="Límites IA", menu_builder=None):
        """menu_builder() -> [("item", cmd, label, checked) | ("sep",) | ("sub", label, [...])]"""
        self.on_command = on_command
        self.icon_path = icon_path
        self.tooltip = tooltip
        self.menu_builder = menu_builder or (lambda: [("item", "quit", "Salir", False)])
        self.hwnd = None
        self.hicon = None
        self._lock = threading.Lock()
        self._ready = threading.Event()
        if IS_WIN:
            threading.Thread(target=self._run, daemon=True, name="tray").start()
            self._ready.wait(5)

    def _nid(self, flags):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(nid)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        nid.uCallbackMessage = WM_APP_TRAY
        nid.hIcon = self.hicon
        nid.szTip = self.tooltip[:127]
        return nid

    def _load_icon(self):
        old = self.hicon
        self.hicon = user32.LoadImageW(None, self.icon_path, 1, 0, 0, 0x10 | 0x40)  # LR_LOADFROMFILE|DEFAULTSIZE
        if old:
            user32.DestroyIcon(old)

    def _run(self):
        hinst = kernel32.GetModuleHandleW(None)
        self._proc = WNDPROC(self._wndproc)  # mantener referencia viva
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = "LimitesIATray"
        user32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(0, "LimitesIATray", "Límites IA", 0, 0, 0, 0, 0, None, None, hinst, None)
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")
        self._load_icon()
        shell32.Shell_NotifyIconW(0, ctypes.byref(self._nid(0x1 | 0x2 | 0x4)))  # NIM_ADD
        self._ready.set()
        msg = W.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _build(self, entries, ids):
        m = user32.CreatePopupMenu()
        for e in entries:
            if e[0] == "sep":
                user32.AppendMenuW(m, 0x800, 0, None)  # MF_SEPARATOR
            elif e[0] == "sub":
                sub = self._build(e[2], ids)
                user32.AppendMenuW(m, 0x10, sub, e[1])  # MF_POPUP
            else:
                cid = len(ids) + 1
                ids[cid] = e[1]
                user32.AppendMenuW(m, 0x8 if e[3] else 0, cid, e[2])  # MF_CHECKED
        return m

    menu_open = False
    _menu_pos = None

    def _menu(self):
        ids = {}
        m = self._build(self.menu_builder(), ids)
        pt = W.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        if self._menu_pos:  # p. ej. justo arriba de la burbuja, para no superponerse
            pt.x, pt.y = self._menu_pos
            self._menu_pos = None
        self.menu_open = True
        user32.SetForegroundWindow(self.hwnd)  # sin esto el menú puede quedar detrás de la barra
        # TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN
        cid = user32.TrackPopupMenu(m, 0x0100 | 0x0002 | 0x0020, pt.x, pt.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, 0, 0, 0)  # WM_NULL: cierra bien el menú
        self.menu_open = False
        user32.DestroyMenu(m)
        if cid in ids:
            self.on_command(ids[cid])

    def show_menu(self, x=None, y=None):
        """Mostrar el menú (desde cualquier hilo); con x, y: esquina inferior del menú."""
        self._menu_pos = (int(x), int(y)) if x is not None and y is not None else None
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_APP_MENU, 0, 0)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == WM_APP_TRAY:
            ev = lparam & 0xFFFF
            if ev == 0x0202:  # WM_LBUTTONUP
                self.on_command("toggle")
            elif ev in (0x0205, 0x007B):  # WM_RBUTTONUP / WM_CONTEXTMENU
                self._menu()
            return 0
        if msg == WM_APP_MENU:
            self._menu()
            return 0
        if msg == getattr(self, "_taskbar_created", -1):  # explorer se reinició
            shell32.Shell_NotifyIconW(0, ctypes.byref(self._nid(0x1 | 0x2 | 0x4)))
            return 0
        if msg == 0x0002:  # WM_DESTROY
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def update(self, tooltip=None, reload_icon=False):
        if not self.hwnd:
            return
        with self._lock:
            if tooltip:
                self.tooltip = tooltip
            if reload_icon:
                self._load_icon()
            shell32.Shell_NotifyIconW(1, ctypes.byref(self._nid(0x2 | 0x4)))  # NIM_MODIFY

    def readd(self):
        """Quitar y volver a agregar el ícono (Windows aplica IsPromoted al agregarlo)."""
        if self.hwnd:
            with self._lock:
                shell32.Shell_NotifyIconW(2, ctypes.byref(self._nid(0)))
                shell32.Shell_NotifyIconW(0, ctypes.byref(self._nid(0x1 | 0x2 | 0x4)))

    def notify(self, title, message):
        if not self.hwnd:
            return False
        with self._lock:
            nid = self._nid(0x10)  # NIF_INFO
            nid.szInfoTitle = title[:63]
            nid.szInfo = message[:255]
            nid.dwInfoFlags = 0x1  # NIIF_INFO
            return bool(shell32.Shell_NotifyIconW(1, ctypes.byref(nid)))

    def close(self):
        if self.hwnd:
            shell32.Shell_NotifyIconW(2, ctypes.byref(self._nid(0)))  # NIM_DELETE
            user32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE


def promote_tray_icon(tooltip_prefix="Límites IA"):
    """Windows 11 esconde los íconos nuevos en la '^'. Marca el nuestro para mostrarse en la barra,
    salvo que el usuario ya haya elegido (IsPromoted existe, p. ej. 0 si lo escondió a propósito)."""
    if not IS_WIN:
        return False
    import winreg
    changed = False
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Control Panel\\NotifyIconSettings")
    except OSError:
        return False
    i = 0
    while True:
        try:
            sub = winreg.EnumKey(root, i)
        except OSError:
            break
        i += 1
        try:
            k = winreg.OpenKey(root, sub, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
        except OSError:
            continue
        try:
            exe = winreg.QueryValueEx(k, "ExecutablePath")[0]
            try:
                tip = winreg.QueryValueEx(k, "InitialTooltip")[0]
            except OSError:
                tip = ""
            if "python" in exe.lower() and tip.startswith(tooltip_prefix):
                try:
                    winreg.QueryValueEx(k, "IsPromoted")
                except OSError:
                    winreg.SetValueEx(k, "IsPromoted", 0, winreg.REG_DWORD, 1)
                    changed = True
        except OSError:
            pass
        finally:
            winreg.CloseKey(k)
    winreg.CloseKey(root)
    return changed
