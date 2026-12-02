"""Motor de dibujo de Límites IA.

- Dibujo con Pillow a 2x y reducido con LANCZOS: bordes, anillos, íconos y texto con antialiasing.
- Ventanas "layered" de Windows (UpdateLayeredWindow) con transparencia por píxel, sombras suaves,
  sin activar la ventana (no roba el foco) y siempre arriba.
"""
import ctypes
import math
import os
import time
from ctypes import wintypes as W

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from . import coord_signal

# ============================================================== tema
BG = (21, 23, 29, 246)
PILL_BG = (24, 26, 33, 240)
BORDER = (255, 255, 255, 26)
CARD = (32, 35, 44, 255)
CARD_HOVER = (40, 44, 55, 255)
TEXT = (238, 240, 244, 255)
SUB = (146, 153, 166, 255)
FAINT = (110, 116, 130, 255)
TRACK = (255, 255, 255, 30)
GREEN = (52, 211, 120, 255)
YELLOW = (246, 182, 60, 255)
RED = (255, 95, 95, 255)
GREY = (120, 126, 140, 255)
BLUE = (110, 168, 255, 255)


def level(free):
    if free is None:
        return GREY
    return GREEN if free > 50 else YELLOW if free > 20 else RED


def hex_rgba(h, a=255):
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


def with_alpha(c, a):
    return (c[0], c[1], c[2], a)


def blend(c1, c2, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(c1, c2))


# ============================================================== fuentes
_FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
_FONT_FILES = {"regular": "segoeui.ttf", "semibold": "seguisb.ttf", "bold": "segoeuib.ttf",
               "light": "segoeuisl.ttf"}
_fonts = {}


def font(px, weight="regular"):
    key = (int(px), weight)
    f = _fonts.get(key)
    if f is None:
        try:
            f = ImageFont.truetype(os.path.join(_FONT_DIR, _FONT_FILES.get(weight, "segoeui.ttf")), int(px))
        except OSError:
            f = ImageFont.load_default()
        _fonts[key] = f
    return f


# ============================================================== lienzo con supermuestreo
class Canvas:
    SS = 2

    def __init__(self, w, h):
        self.w, self.h = int(w), int(h)
        self.img = Image.new("RGBA", (self.w * self.SS, self.h * self.SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def s(self, v):
        return v * self.SS

    def box(self, x1, y1, x2, y2):
        return [self.s(x1), self.s(y1), self.s(x2), self.s(y2)]

    def rrect(self, x1, y1, x2, y2, r, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(self.box(x1, y1, x2, y2), radius=self.s(r), fill=fill, outline=outline,
                                 width=max(1, int(self.s(width))) if outline else 0)

    def circle(self, cx, cy, r, fill=None, outline=None, width=1):
        self.d.ellipse(self.box(cx - r, cy - r, cx + r, cy + r), fill=fill, outline=outline,
                       width=max(1, int(self.s(width))) if outline else 0)

    def text(self, x, y, s, px, weight="regular", fill=TEXT, anchor="lm"):
        self.d.text((self.s(x), self.s(y)), s, font=font(self.s(px), weight), fill=fill, anchor=anchor)

    def textlen(self, s, px, weight="regular"):
        return font(self.s(px), weight).getlength(s) / self.SS

    def fit(self, s, px, weight, maxw):
        if self.textlen(s, px, weight) <= maxw:
            return s
        while s and self.textlen(s + "…", px, weight) > maxw:
            s = s[:-1]
        return s.rstrip() + "…"

    def shadow(self, x1, y1, x2, y2, r, blur=12, alpha=110, dy=4):
        layer = Image.new("RGBA", self.img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(self.box(x1, y1 + dy, x2, y2 + dy), radius=self.s(r),
                                                fill=(0, 0, 0, alpha))
        layer = layer.filter(ImageFilter.GaussianBlur(self.s(blur)))
        self.img = Image.alpha_composite(layer, self.img)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def ring(self, cx, cy, r, frac, color, width, track=TRACK):
        b = self.box(cx - r, cy - r, cx + r, cy + r)
        wd = max(1, int(self.s(width)))
        self.d.ellipse(b, outline=track, width=wd)
        if frac is None or frac <= 0.005:
            return
        frac = min(1.0, frac)
        start = -90
        end = start + 360 * frac
        self.d.arc(b, start=start, end=end, fill=color, width=wd)
        # extremos redondeados
        rr = r - width / 2.0
        for ang in (start, end):
            a = math.radians(ang)
            self.circle(cx + rr * math.cos(a), cy + rr * math.sin(a), width / 2.0, fill=color)

    def icon(self, kind, cx, cy, size, color, bg=None):
        """Íconos vectoriales simples por proveedor (no son logos oficiales)."""
        s = size / 2.0
        if kind == "codex":  # hexágono con centro hueco
            pts = [(self.s(cx + s * math.cos(math.radians(30 + 60 * k))),
                    self.s(cy + s * math.sin(math.radians(30 + 60 * k)))) for k in range(6)]
            self.d.polygon(pts, fill=color)
            inner = [(self.s(cx + s * 0.42 * math.cos(math.radians(30 + 60 * k))),
                      self.s(cy + s * 0.42 * math.sin(math.radians(30 + 60 * k)))) for k in range(6)]
            self.d.polygon(inner, fill=bg or (0, 0, 0, 0))
        elif kind == "claude":  # destello de 8 rayos
            wd = max(1.0, size * 0.15)
            for k in range(8):
                a = math.radians(k * 45 + 22.5)
                x2, y2 = cx + s * math.cos(a), cy + s * math.sin(a)
                x1, y1 = cx + s * 0.18 * math.cos(a), cy + s * 0.18 * math.sin(a)
                self.d.line([self.s(x1), self.s(y1), self.s(x2), self.s(y2)], fill=color, width=int(self.s(wd)))
                self.circle(x2, y2, wd / 2.0, fill=color)
            self.circle(cx, cy, wd * 0.7, fill=color)
        elif kind == "antigravity":  # triángulo redondeado
            pts = [(cx, cy - s * 0.92), (cx + s * 0.95, cy + s * 0.72), (cx - s * 0.95, cy + s * 0.72)]
            sp = [(self.s(x), self.s(y)) for x, y in pts]
            self.d.polygon(sp, fill=color)
            self.d.line(sp + [sp[0]], fill=color, width=int(self.s(max(1.0, size * 0.12))), joint="curve")
        elif kind == 'gemini_cli':
            points = ((0, -1), (.30, -.30), (1, 0), (.30, .30),
                      (0, 1), (-.30, .30), (-1, 0), (-.30, -.30))
            self.d.polygon([(self.s(cx+x*s), self.s(cy+y*s)) for x, y in points], fill=color)
        elif kind == 'copilot':
            self.rrect(cx-.92*s, cy-.54*s, cx+.92*s, cy+.48*s, .25*s, fill=color)
            self.rrect(cx-.60*s, cy+.18*s, cx+.60*s, cy+.79*s, .20*s, fill=color)
            opening = bg or (0, 0, 0, 0)
            self.circle(cx-.35*s, cy-.10*s, .21*s, fill=opening)
            self.circle(cx+.35*s, cy-.10*s, .21*s, fill=opening)
        elif kind == 'deepseek':
            hull = ((-.95, -.03), (-.65, -.31), (-.14, -.34), (.23, -.22),
                    (.56, -.29), (.96, -.67), (.87, -.15), (.40, .39),
                    (.04, .58), (-.48, .56), (-.81, .32))
            self.d.polygon([(self.s(cx+x*s), self.s(cy+y*s)) for x, y in hull], fill=color)
            self.circle(cx-.60*s, cy-.04*s, .11*s, fill=bg or (0, 0, 0, 0))
        elif kind == 'grok':
            stroke = max(1, round(self.s(.24*s)))
            self.d.arc(self.box(cx-.75*s, cy-.75*s, cx+.75*s, cy+.75*s), 39, 301, fill=color, width=stroke)
            self.d.line(((self.s(cx-.66*s), self.s(cy+.88*s)),
                         (self.s(cx+.86*s), self.s(cy-.86*s))), fill=color, width=stroke)
        elif kind == 'openrouter':
            stroke = max(1, round(self.s(.23*s)))
            for path in (((-.94, 0), (-.32, 0), (.31, -.57), (.84, -.57)),
                         ((-.32, 0), (.31, .57), (.84, .57)),
                         ((.56, -.83), (.84, -.57), (.56, -.31)),
                         ((.56, .31), (.84, .57), (.56, .83))):
                self.d.line([(self.s(cx+x*s), self.s(cy+y*s)) for x, y in path], fill=color, width=stroke)
        else:
            self.circle(cx, cy, s * 0.7, fill=color)

    def logo(self, kind, cx, cy, size, light_bg=False):
        """Dibuja el logo local si está disponible."""
        chatgpt = "chatgpt-on-light" if light_bg else "chatgpt-on-dark"
        name = {"codex": chatgpt, "claude": "claude", "antigravity": "antigravity"}.get(kind)
        im = load_logo(name) if name else None
        tint = kind == "claude"
        if im is None and kind == "codex" and light_bg:
            im, tint = load_logo("chatgpt-on-dark"), True
        if im is None:
            return False
        px = max(2, int(round(self.s(size))))
        factor = px / max(im.size)
        logo = im.resize(tuple(max(1, round(edge * factor)) for edge in im.size), Image.LANCZOS)
        if tint:
            color = (30, 31, 36, 255) if light_bg else (246, 247, 250, 255)
            silhouette = Image.new("RGBA", logo.size, color)
            silhouette.putalpha(logo.getchannel("A"))
            logo = silhouette
        self.img.alpha_composite(logo, (round(self.s(cx) - logo.width / 2), round(self.s(cy) - logo.height / 2)))
        return True

    def mark(self, kind, cx, cy, size, color, light_bg=False, dot=None, bg=None):
        """Logo si existe; si no, el ícono vectorial. 'dot' = color de la cuenta (para distinguir workspaces)."""
        if not self.logo(kind, cx, cy, size, light_bg):
            self.icon(kind, cx, cy, size, color, bg=bg)
        if dot is not None:
            r = max(1.6, size * 0.17)
            ring = bg if bg else ((255, 255, 255, 255) if light_bg else (20, 22, 28, 255))
            self.circle(cx + size * 0.42, cy + size * 0.42, r + max(0.8, size * 0.06), fill=ring)
            self.circle(cx + size * 0.42, cy + size * 0.42, r, fill=dot)

    def image(self):
        return self.img.resize((self.w, self.h), Image.LANCZOS)


ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
_logos = {}


def load_logo(name):
    if name not in _logos:
        try:
            with Image.open(os.path.join(ASSETS, name + ".png")) as image:
                logo = image.convert("RGBA")
            bounds = logo.getbbox()
            _logos[name] = logo.crop(bounds) if bounds else None
        except OSError:
            _logos[name] = None
    return _logos[name]


def kind_of(account):
    t = account.get("type", "")
    return "codex" if t.startswith("codex") else "claude" if t.startswith("claude") else (
        t if t in ('antigravity', 'gemini_cli', 'copilot', 'deepseek', 'grok', 'openrouter') else 'manual')


# ============================================================== Win32
# Instancias propias de las DLL: así los argtypes de acá no pisan los de winshell (y viceversa).
user32 = ctypes.WinDLL("user32")
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = ctypes.WinDLL("kernel32")
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR), ("hIconSm", W.HICON)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte),
                ("AlphaFormat", ctypes.c_ubyte)]


class TRACKMOUSEEVENT(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("dwFlags", W.DWORD), ("hwndTrack", W.HWND), ("dwHoverTime", W.DWORD)]


user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.CreateWindowExW.restype = W.HWND
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.UpdateLayeredWindow.argtypes = [W.HWND, W.HDC, ctypes.POINTER(W.POINT), ctypes.POINTER(W.SIZE), W.HDC,
                                       ctypes.POINTER(W.POINT), W.DWORD, ctypes.POINTER(BLENDFUNCTION), W.DWORD]
user32.GetDC.restype = W.HDC
user32.GetDC.argtypes = [W.HWND]
user32.ReleaseDC.argtypes = [W.HWND, W.HDC]
user32.ShowWindow.argtypes = [W.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
user32.SetCapture.argtypes = [W.HWND]
user32.SetCapture.restype = W.HWND
user32.ReleaseCapture.argtypes = []
user32.ReleaseCapture.restype = W.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(W.POINT)]
user32.SystemParametersInfoW.argtypes = [W.UINT, W.UINT, W.LPVOID, W.UINT]
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, W.WPARAM, W.LPARAM)
class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", W.POINT), ("mouseData", W.DWORD), ("flags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, W.HINSTANCE, W.DWORD]
user32.SetWindowsHookExW.restype = W.HANDLE
user32.UnhookWindowsHookEx.argtypes = [W.HANDLE]
user32.UnhookWindowsHookEx.restype = W.BOOL
user32.CallNextHookEx.argtypes = [W.HANDLE, ctypes.c_int, W.WPARAM, W.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.PostQuitMessage.argtypes = [ctypes.c_int]
WM_UI_CONTROL = 0x8000 + 71
user32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
user32.DestroyWindow.argtypes = [W.HWND]
user32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.LoadCursorW.restype = W.HANDLE
user32.LoadCursorW.argtypes = [W.HINSTANCE, ctypes.c_void_p]
user32.SetCursor.argtypes = [W.HANDLE]
gdi32.CreateCompatibleDC.restype = W.HDC
gdi32.CreateCompatibleDC.argtypes = [W.HDC]
gdi32.CreateDIBSection.restype = W.HBITMAP
gdi32.CreateDIBSection.argtypes = [W.HDC, ctypes.c_void_p, W.UINT, ctypes.POINTER(ctypes.c_void_p), W.HANDLE,
                                   W.DWORD]
gdi32.SelectObject.restype = W.HGDIOBJ
gdi32.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
gdi32.DeleteObject.argtypes = [W.HGDIOBJ]
gdi32.DeleteDC.argtypes = [W.HDC]
kernel32.GetModuleHandleW.restype = W.HMODULE
kernel32.GetModuleHandleW.argtypes = [W.LPCWSTR]

_windows = {}
_proc_ref = None
_CLASS = coord_signal.WINDOW_CLASS


def _wndproc(hwnd, msg, wparam, lparam):
    win = _windows.get(hwnd)
    if win is not None:
        r = win._handle(msg, wparam, lparam)
        if r is not None:
            return r
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


def _ensure_class():
    global _proc_ref
    if _proc_ref is not None:
        return
    _proc_ref = WNDPROC(_wndproc)
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(wc)
    wc.lpfnWndProc = _proc_ref
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(32512))  # IDC_ARROW
    wc.lpszClassName = _CLASS
    user32.RegisterClassExW(ctypes.byref(wc))


def premultiplied_bgra(img):
    r, g, b, a = img.split()
    r, g, b = ImageChops.multiply(r, a), ImageChops.multiply(g, a), ImageChops.multiply(b, a)
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


class Layered:
    """Ventana popup con transparencia por píxel. on_event(tipo, x, y) con coordenadas de cliente:
    'move', 'leave', 'down', 'up', 'rup' (clic derecho)."""

    def __init__(self, on_event=None, clickthrough=False, on_coord=None):
        _ensure_class()
        ex = 0x00080000 | 0x00000008 | 0x00000080 | 0x08000000  # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE
        if clickthrough:
            ex |= 0x00000020  # TRANSPARENT
        title = coord_signal.WINDOW_TITLE if on_coord else "Límites IA"
        self.hwnd = user32.CreateWindowExW(ex, _CLASS, title, 0x80000000, 0, 0, 1, 1,  # WS_POPUP
                                           None, None, kernel32.GetModuleHandleW(None), None)
        _windows[self.hwnd] = self
        self.on_event = on_event
        self.on_coord = on_coord
        self.drag_threshold = None   # None = no arrastrable; si no, píxeles para empezar a arrastrar
        self.dragging = False
        self._down = None
        self.visible = False
        self.x = self.y = 0
        self.w = self.h = 1
        self._bytes = None
        self._surface = None
        self._submitted = None
        self._image_dirty = False
        self._patches = {}
        self._tracking = False
        self.alpha = 255

    def _handle(self, msg, wparam, lparam):
        if msg == coord_signal.WM_COPYDATA and self.on_coord:
            payload = coord_signal.receive(lparam)
            if payload:
                self.on_coord(payload)
                return 1
            return 0
        if msg == WM_UI_CONTROL and hasattr(self, '_control'):
            self._control(wparam)
            return 0
        x = ctypes.c_short(lparam & 0xFFFF).value
        y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
        if msg == 0x0021:  # WM_MOUSEACTIVATE -> no activar
            return 3  # MA_NOACTIVATE
        if msg == 0x0200:  # WM_MOUSEMOVE
            if not self._tracking:
                tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), 0x2, self.hwnd, 0)
                user32.TrackMouseEvent(ctypes.byref(tme))
                self._tracking = True
            if self._down is not None and self.drag_threshold is not None:
                cx, cy = cursor_pos()
                (x0, y0), (ox, oy) = self._down
                dx, dy = cx - x0, cy - y0
                if not self.dragging and abs(dx) + abs(dy) >= self.drag_threshold:
                    self.dragging = True
                    self._emit("dragstart", x, y)
                if self.dragging:  # el arrastre se resuelve acá mismo: fluido
                    self.x, self.y = ox + dx, oy + dy
                    user32.SetWindowPos(self.hwnd, None, self.x, self.y, 0, 0, 0x0001 | 0x0004 | 0x0010)
                    self._emit("dragmove", cx, cy)
                    return 0
            self._emit("move", x, y)
            return 0
        if msg == 0x02A3:  # WM_MOUSELEAVE
            self._tracking = False
            self._emit("leave", x, y)
            return 0
        if msg == 0x0201:  # WM_LBUTTONDOWN
            user32.SetCapture(self.hwnd)
            self._down = (cursor_pos(), (self.x, self.y))
            self._emit("down", x, y)
            return 0
        if msg == 0x0202:  # WM_LBUTTONUP
            was, had_down = self.dragging, self._down is not None
            if was:
                self._emit("dragmove", *cursor_pos())
            self._down, self.dragging = None, False
            user32.ReleaseCapture()
            self._emit("up", x, y)
            if had_down:
                self._emit("drop" if was else "click", self.x if was else x, self.y if was else y)
            return 0
        if msg == 0x0215:  # WM_CAPTURECHANGED (incluye cancelación externa)
            if self._down is not None:
                self._down, self.dragging = None, False
                self._emit("cancel", 0, 0)
            return 0
        if msg == 0x0205:  # WM_RBUTTONUP
            self._emit("rup", x, y)
            return 0
        return None

    def _emit(self, kind, x, y):
        if self.on_event:
            try:
                self.on_event(kind, x, y)
            except Exception as e:  # nunca romper el wndproc
                import sys
                print("evento:", e, file=sys.stderr)

    def set_image(self, img):
        self.w, self.h = img.size
        self._bytes = premultiplied_bgra(img)
        self._image_dirty = True
        self._patches.clear()
        self._submitted = None

    def patch_image(self, pos, img):
        x, y = pos
        if 0 <= x <= self.w-img.width and 0 <= y <= self.h-img.height:
            self._patches[pos] = (img.width, img.height, premultiplied_bgra(img))
            self._submitted = None

    def _free_surface(self):
        if self._surface:
            mem, bmp, old, _, _ = self._surface
            gdi32.SelectObject(mem, old)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem)
            self._surface = None

    def _image_dc(self):
        size = (self.w, self.h)
        if self._surface and self._surface[4] != size:
            self._free_surface()
        if self._surface is None:
            mem = gdi32.CreateCompatibleDC(None)
            if not mem:
                return None
            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(bmi)
            bmi.biWidth, bmi.biHeight = self.w, -self.h
            bmi.biPlanes, bmi.biBitCount = 1, 32
            bits = ctypes.c_void_p()
            bmp = gdi32.CreateDIBSection(mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
            if not bmp:
                gdi32.DeleteDC(mem)
                return None
            old = gdi32.SelectObject(mem, bmp)
            self._surface = (mem, bmp, old, bits, size)
            self._image_dirty = True
        mem, _, _, bits, _ = self._surface
        if self._image_dirty:
            ctypes.memmove(bits, self._bytes, len(self._bytes))
            self._image_dirty = False
        for (x, y), (width, height, data) in self._patches.items():
            stride = width*4
            for i in range(height):
                offset = ((y+i)*self.w+x)*4
                ctypes.memmove(bits.value+offset, data[i*stride:(i+1)*stride], stride)
        self._patches.clear()
        return mem

    def update(self, x=None, y=None, alpha=None):
        if self._bytes is None:
            return
        if x is not None:
            self.x, self.y = int(x), int(y)
        if alpha is not None:
            self.alpha = int(max(0, min(255, alpha)))
        frame = (self.x, self.y, self.alpha)
        if self._submitted != frame:
            mem = self._image_dc()
            if not mem:
                return
            bf = BLENDFUNCTION(0, 0, self.alpha, 1)
            if not user32.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(W.POINT(self.x, self.y)),
                                             ctypes.byref(W.SIZE(self.w, self.h)), mem,
                                             ctypes.byref(W.POINT(0, 0)), 0, ctypes.byref(bf), 2):
                return
            self._submitted = frame
        if not self.visible:
            user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
            self.visible = True
            self.top()

    def show(self, img, x, y, alpha=255):
        self.set_image(img)
        self.update(x, y, alpha)

    def hide(self):
        if self.visible:
            user32.ShowWindow(self.hwnd, 0)
            self.visible = False

    def top(self):
        # HWND_TOPMOST, NOMOVE|NOSIZE|NOACTIVATE|NOOWNERZORDER
        user32.SetWindowPos(self.hwnd, W.HWND(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010 | 0x0200)

    def contains(self, sx, sy):  # noqa
        return self.visible and self.x <= sx < self.x + self.w and self.y <= sy < self.y + self.h

    def destroy(self):
        self._free_surface()
        _windows.pop(self.hwnd, None)
        user32.DestroyWindow(self.hwnd)


def cursor_pos():
    pt = W.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def ease_out(t):
    return 1 - (1 - t) ** 3


def animations_enabled():
    enabled = W.BOOL(True)
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(enabled.value)


def now():
    return time.time()


class UIThread:
    """Crea las ventanas layered en un hilo propio con su bucle de mensajes.
    (Si las maneja el bucle de tkinter, Python 3.13 aborta: el callback corre sin el GIL.)"""

    def __init__(self, specs, on_outside=None, on_coord=None):
        import threading
        self.windows = []
        self.on_outside = on_outside
        self.on_coord = on_coord
        self.hook = None
        self.hook_installs = self.hook_removals = 0
        self._hook_ref = HOOKPROC(self._mouse_hook)  # referencia viva hasta terminar el hilo
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(specs,), daemon=True, name="layered")
        self._thread.start()
        self._ready.wait(5)

    def _run(self, specs):
        for i, (on_event, clickthrough) in enumerate(specs):
            self.windows.append(Layered(on_event, clickthrough, self.on_coord if i == 0 else None))
        self.windows[0]._control = self._control
        self._ready.set()
        msg = W.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def outside_at(self, x, y):
        """Filtro compartido por el hook y las pruebas; no suprime el clic original."""
        if not any(w.contains(x, y) for w in self.windows[:2]):
            if self.on_outside:
                self.on_outside(x, y)

    def _mouse_hook(self, code, wparam, lparam):
        try:
            if code >= 0 and wparam in (0x0201, 0x0204):
                pt = ctypes.cast(lparam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents.pt
                self.outside_at(pt.x, pt.y)
        except Exception:
            pass  # un callback de observación nunca bloquea la entrada de Windows
        return user32.CallNextHookEx(self.hook, code, wparam, lparam)

    def watch_outside(self, enabled):
        user32.PostMessageW(self.windows[0].hwnd, WM_UI_CONTROL, 1 if enabled else 0, 0)

    def _control(self, command):
        # Únicamente desde el wndproc del hilo layered, nunca desde tkinter.
        if command == 1 and not self.hook:
            self.hook = user32.SetWindowsHookExW(14, self._hook_ref, kernel32.GetModuleHandleW(None), 0)
            if self.hook:
                self.hook_installs += 1
            else:
                import sys
                print("No se pudo instalar WH_MOUSE_LL", file=sys.stderr)
        elif command in (0, 2) and self.hook:
            if user32.UnhookWindowsHookEx(self.hook):
                self.hook_removals += 1
                self.hook = None
            else:
                import sys
                print("No se pudo desinstalar WH_MOUSE_LL", file=sys.stderr)
        if command == 2:
            for w in self.windows:
                w.destroy()
            user32.PostQuitMessage(0)

    def close(self):
        user32.PostMessageW(self.windows[0].hwnd, WM_UI_CONTROL, 2, 0)
        self._thread.join(2)
