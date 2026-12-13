"""Widget flotante de Límites IA (tkinter, sin dependencias).

Burbuja chica siempre visible -> clic -> panel animado con los límites de 5 h y semanales
de todas las cuentas. Arrastrable. Clic derecho: menú.
"""
import ctypes
import datetime as _dt
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import colorchooser, messagebox, ttk

from . import about, core, winshell

KEY = "#010203"  # color transparente de la ventana
BG = "#16181d"
CARD = "#1f2229"
CARD_HI = "#272b34"
LINE = "#30343f"
TEXT = "#eceef2"
SUB = "#8f96a3"
TRACK = "#2c3039"
GREEN, YELLOW, RED, GREY = "#3ccf6e", "#e3a92b", "#ff5c5c", "#596070"


def mix(c1, c2, t):
    """Mezcla dos colores #rrggbb (t=0 -> c1, t=1 -> c2)."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


SOURCE_CHIP = {"exacto": ("EN VIVO", GREEN), "estimado": ("ESTIMADO", YELLOW), "manual": ("MANUAL", "#6ea8ff"),
               "sin datos": ("SIN DATOS", GREY), "error": ("ERROR", RED)}

PANEL_W = 360
HEADER_H = 50
ROW_H = 92
FOOTER_H = 28
ANIM_MS = 230


def level_color(free):
    if free is None:
        return GREY
    return GREEN if free > 50 else YELLOW if free > 20 else RED


def ease_out(t):
    return 1 - (1 - t) ** 3


def single_instance():
    if sys.platform != "win32":
        return True
    ctypes.windll.kernel32.CreateMutexW(None, False, "LimitesIA_single_instance")
    return ctypes.windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


class Widget:
    def __init__(self):
        if sys.platform == "win32":
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass
        self.root = tk.Tk()
        self.root.withdraw()
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.cfg = core.load_config()
        self.rows = []
        self.last_refresh = None
        self.expanded = False
        self.anim = None          # (t0, from_wh, to_wh)
        self.cur_wh = None
        self.drag = None
        self.q = queue.Queue()
        self.dock = bool(self.cfg.get("dock", True))          # anclado a la barra de tareas
        self.show_bubble = bool(self.cfg.get("show_bubble", True))
        self.tb = winshell.taskbar()
        self.hwnd = None
        self.tray = None
        self._icon_sig = None

        r = self.root
        r.overrideredirect(True)
        r.attributes("-topmost", True)
        r.attributes("-alpha", float(self.cfg.get("opacity", 0.96)))
        r.configure(bg=KEY)
        try:
            r.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        self.cv = tk.Canvas(r, bg=KEY, highlightthickness=0, bd=0)
        self.cv.pack(fill="both", expand=True)
        self.ui = float(self.cfg.get("ui_scale", 1.3))
        self.set_fonts()
        self.tip = None

        self.cv.bind("<ButtonPress-1>", self.on_press)
        self.cv.bind("<Motion>", self.on_hover)
        self.cv.bind("<Leave>", lambda e: self.set_hover(None))
        self.cv.bind("<B1-Motion>", self.on_motion)
        self.cv.bind("<ButtonRelease-1>", self.on_release)
        self.cv.bind("<Button-3>", self.on_menu)

        pos = self.cfg.get("position")
        if not pos:
            sw = r.winfo_screenwidth()
            pos = [sw - self.S(PANEL_W) - self.S(24), self.S(80)]
        self.anchor = list(pos)
        self.cur_wh = self.collapsed_size()
        self.place(self.cur_wh)
        if self.show_bubble:
            r.deiconify()
        r.update_idletasks()
        self.hwnd = winshell.toplevel_hwnd(r)
        self.icon_path = os.path.join(core.CONFIG_DIR, "tray.ico")
        try:
            os.makedirs(core.CONFIG_DIR, exist_ok=True)
            winshell.make_icon(self.icon_path, [])
            self.tray = winshell.Tray(lambda c: self.q.put(("cmd", c)), self.icon_path, "Límites IA",
                                      menu_builder=self.menu_entries)
        except Exception as e:
            print("sin ícono de bandeja:", e, file=sys.stderr)
        self.refresh(async_=True)
        self.root.after(200, self.poll_queue)
        self.root.after(30000, self.tick)
        self.root.after(400, self.keep_top)
        self.root.after(4000, self._promote_icon)
        if self.cfg.get("expanded"):
            self.root.after(400, self.toggle)

    # ------------------------------------------------------------- tamaños
    def S(self, v):
        return int(round(v * self.scale * self.ui))

    def set_fonts(self):
        def f(family, pt):
            return (family, max(7, int(round(pt * self.ui))))
        self.f_title = f("Segoe UI Semibold", 10)
        self.f_name = f("Segoe UI Semibold", 9)
        self.f_small = f("Segoe UI", 8.5)
        self.f_tiny = f("Segoe UI", 7.5)
        self.f_glyph = ("Segoe UI Symbol", max(8, int(round(8.5 * self.ui))))
        self._fonts = {}

    def set_ui_scale(self, v):
        self.ui = v
        self.cfg["ui_scale"] = v
        self.set_fonts()
        self.place(self.expanded_size() if self.expanded else self.collapsed_size())
        core.save_config(self.cfg)

    COL = 17  # ancho de columna de cada cuenta en la burbuja

    def collapsed_size(self):
        n = max(1, len(self.rows) or len(self.cfg.get("accounts", [])))
        h = self.S(40)
        tb = self.tb
        if self.dock and tb and tb["edge"] in ("bottom", "top"):
            h = min(h, (tb["rect"][3] - tb["rect"][1]) - 4)  # que entre en la barra de tareas
        return (self.S(10) + n * self.S(self.COL) + self.S(4), h)

    def expanded_size(self):
        n = max(1, len(self.rows))
        return (self.S(PANEL_W), self.S(HEADER_H + ROW_H * n + FOOTER_H))

    def dock_anchor(self):
        """Esquina de la burbuja anclada en la barra de tareas, a la izquierda del área de notificaciones."""
        tb = self.tb
        if not self.dock or not tb or tb["edge"] not in ("bottom", "top"):
            return None
        cw, ch = self.collapsed_size()
        l, t_, r, b = tb["rect"]
        x = tb["tray_left"] - cw - self.S(10)
        y = t_ + ((b - t_) - ch) // 2
        return x, y, tb["edge"]

    def place(self, wh):
        w, h = int(wh[0]), int(wh[1])
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        d = self.dock_anchor()
        if d:
            bx, by, edge = d
            cw, ch = self.collapsed_size()
            x = bx + cw - w                       # crece hacia la izquierda desde la burbuja
            y = by + ch - h if edge == "bottom" else by   # y hacia arriba (o abajo si la barra está arriba)
            self.root.geometry("%dx%d+%d+%d" % (w, h, max(0, x), max(0, y)))
            self.cur_wh = (w, h)
            self.draw()
            return
        x, y = self.anchor
        # Si no entra a la derecha/abajo, crecer hacia la izquierda/arriba.
        cw, ch = self.collapsed_size()
        if x + w > sw - 4:
            x = max(4, x + cw - w)
        if y + h > sh - 40:
            y = max(4, y + ch - h)
        self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.cur_wh = (w, h)
        self.draw()

    # ------------------------------------------------------------- datos
    def refresh(self, async_=True):
        cfg = self.cfg

        def work():
            try:
                rows = core.collect(cfg)
            except Exception as e:  # pragma: no cover
                rows = []
                print("error:", e, file=sys.stderr)
            self.q.put(rows)

        if async_:
            threading.Thread(target=work, daemon=True).start()
        else:
            work()

    def keep_top(self):
        """La barra de tareas se pone encima al tocarla: re-afirmar 'siempre visible' y seguirla."""
        try:
            self._tb_tick = getattr(self, "_tb_tick", 0) + 1
            if self._tb_tick % 12 == 0:
                tb = winshell.taskbar()
                if tb and tb != self.tb:
                    self.tb = tb
                    if not self.anim:
                        self.place(self.cur_wh)
            dialogs = [w for w in self.root.winfo_children()
                       if isinstance(w, tk.Toplevel) and w is not self.tip and w.winfo_viewable()]
            menu_open = bool(self.tray and self.tray.menu_open)
            if self.root.state() != "withdrawn" and not dialogs and not menu_open:
                winshell.keep_on_top(self.hwnd)
        except Exception:
            pass
        self.root.after(400, self.keep_top)

    def _promote_icon(self):
        try:
            if winshell.promote_tray_icon() and self.tray:
                self.tray.readd()
        except Exception:
            pass

    def update_tray(self):
        if not self.tray:
            return
        levels, tip = [], ["Límites IA"]
        for r in self.rows:
            d5, dw = r["data"].get("5h", {}), r["data"].get("week", {})
            f5 = None if d5.get("used_pct") is None else 100 - d5["used_pct"]
            fw = None if dw.get("used_pct") is None else 100 - dw["used_pct"]
            worst = min([v for v in (f5, fw) if v is not None], default=None)
            c = level_color(worst)
            levels.append((worst, tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))))
            name = r["account"]["name"].replace("Antigravity", "AG").replace("Codex · ", "")
            tip.append("%s %s/%s" % (name[:18], "—" if f5 is None else "%d%%" % f5,
                                      "—" if fw is None else "%d%%" % fw))
        sig = tuple((None if v is None else round(v / 5), c) for v, c in levels)
        reload_icon = sig != self._icon_sig
        if reload_icon:
            winshell.make_icon(self.icon_path, levels)
            self._icon_sig = sig
        text = "\n".join(tip)
        if len(text) > 127:
            text = text[:126] + "…"
        self.tray.update(text, reload_icon)

    def command(self, c):
        if c == "toggle":
            if self.root.state() == "withdrawn":
                self.root.deiconify()
                winshell.keep_on_top(self.hwnd)
            if not self.anim:
                self.toggle()
        elif c == "refresh":
            self.refresh()
        elif c == "dock":
            self.dock = not self.dock
            self.cfg["dock"] = self.dock
            self.tb = winshell.taskbar()
            self.place(self.cur_wh)
            core.save_config(self.cfg)
        elif c == "bubble":
            self.show_bubble = not self.show_bubble
            self.cfg["show_bubble"] = self.show_bubble
            if self.show_bubble:
                self.root.deiconify()
            elif not self.expanded:
                self.root.withdraw()
            core.save_config(self.cfg)
        elif c == "settings":
            Settings(self)
        elif c == "about":
            about.show_about(self)
        elif c == "calibrate":
            cl = [a for a in self.cfg["accounts"] if a.get("type") in ("claude", "claude_exact")]
            if cl:
                CalibrateDialog(self, cl[0])
        elif c.startswith("size:"):
            self.set_ui_scale(float(c[5:]))
        elif c.startswith("opacity:"):
            self.set_opacity(float(c[8:]))
        elif c.startswith("manual:"):
            ManualDialog(self, self.cfg["accounts"][int(c[7:])])
        elif c == "claude_login":
            subprocess.Popen(["powershell", "-NoExit", "-Command",
                              "Write-Host 'Iniciá sesión en Claude (se abre el navegador)' -ForegroundColor Cyan; "
                              "claude auth login"], creationflags=0x00000010)  # CREATE_NEW_CONSOLE
        elif c.startswith("codex_login:"):
            script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "codex-login.ps1")
            subprocess.Popen(["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-File", script, c[12:]],
                             creationflags=0x00000010)
        elif c == "quit":
            self.quit()

    def menu_entries(self):
        """Menú nativo (bandeja y clic derecho en la burbuja): aparece siempre adelante."""
        sizes = [("item", "size:%s" % v, "%d%%" % round(v * 100), abs(v - self.ui) < 0.01)
                 for v in (1.0, 1.15, 1.3, 1.5, 1.75)]
        ops = [("item", "opacity:%s" % v, "%d%%" % round(v * 100), abs(v - self.cfg.get("opacity", 0.96)) < 0.01)
               for v in (1.0, 0.96, 0.9, 0.8)]
        manual = [("item", "manual:%d" % i, a["name"], False)
                  for i, a in enumerate(self.cfg["accounts"]) if a.get("type") == "manual"]
        e = [("item", "toggle", "Mostrar / ocultar panel", False), ("item", "refresh", "Actualizar ahora", False),
             ("sep",),
             ("item", "dock", "Anclar a la barra de tareas", self.dock),
             ("item", "bubble", "Mostrar burbuja", self.show_bubble),
             ("sub", "Tamaño", sizes), ("sub", "Opacidad", ops),
             ("sep",),
             ("item", "settings", "Configurar cuentas…", False),
             ("item", "calibrate", "Calibrar Claude…", False)]
        if manual:
            e.append(("sub", "Cargar % manual", manual))
        e += [("sub", "Iniciar sesión", [("item", "claude_login", "Claude CLI (dato exacto de Claude)", False),
                                         ("item", "codex_login:personal", "Codex · Personal", False),
                                         ("item", "codex_login:business", "Codex · Business", False)]),
              ("sep",), ("item", "about", about.LABEL, False), ("item", "quit", "Salir", False)]
        return e

    def poll_queue(self):
        try:
            while True:
                rows = self.q.get_nowait()
                if isinstance(rows, tuple) and rows and rows[0] == "cmd":
                    self.command(rows[1])
                    continue
                self.rows = rows
                try:
                    self.update_tray()
                except Exception as e:
                    print("bandeja:", e, file=sys.stderr)
                self.last_refresh = time.time()
                target = self.expanded_size() if self.expanded else self.collapsed_size()
                if not self.anim:
                    self.place(target)
        except queue.Empty:
            pass
        self.root.after(250, self.poll_queue)

    def tick(self):
        if self.last_refresh is None or time.time() - self.last_refresh >= self.cfg.get("refresh_seconds", 60):
            self.refresh()
        else:
            self.draw()  # actualiza cuentas regresivas
        self.root.after(30000, self.tick)

    # ------------------------------------------------------------- animación
    def toggle(self):
        self.hide_tip()
        self.expanded = not self.expanded
        self.cfg["expanded"] = self.expanded
        self.anim = (time.time(), self.cur_wh, self.expanded_size() if self.expanded else self.collapsed_size())
        self.step()

    def step(self):
        if not self.anim:
            return
        t0, a, b = self.anim
        t = min(1.0, (time.time() - t0) * 1000 / ANIM_MS)
        e = ease_out(t)
        self.place((a[0] + (b[0] - a[0]) * e, a[1] + (b[1] - a[1]) * e))
        if t < 1.0:
            self.root.after(12, self.step)
        else:
            self.anim = None
            # los datos pudieron llegar durante la animación: ajustar al tamaño real
            self.place(self.expanded_size() if self.expanded else self.collapsed_size())
            if not self.expanded and not self.show_bubble:
                self.root.withdraw()   # modo sólo bandeja
            core.save_config(self.cfg)

    # ------------------------------------------------------------- dibujo
    def rrect(self, x1, y1, x2, y2, r, **kw):  # noqa: D401 (acepta tags=)
        r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
               x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.cv.create_polygon(pts, smooth=True, **kw)

    def fit(self, text, font, maxw):
        """Recorta el texto con '…' para que entre en maxw píxeles."""
        f = self._fonts.get(font)
        if f is None:
            f = self._fonts[font] = tkfont.Font(root=self.root, font=font)
        text = text or ""
        if f.measure(text) <= maxw:
            return text
        while text and f.measure(text + "…") > maxw:
            text = text[:-1]
        return text.rstrip() + "…"

    def width_of(self, text, font):
        f = self._fonts.get(font) or tkfont.Font(root=self.root, font=font)
        self._fonts[font] = f
        return f.measure(text)

    def draw(self):
        cv, S = self.cv, self.S
        cv.delete("all")
        w, h = self.cur_wh
        cw, ch = self.collapsed_size()
        fw, fh = self.expanded_size()
        progress = (w - cw) / max(1, fw - cw)
        radius = (h / 2.0) if progress < 0.05 else S(16)  # burbuja = píldora; panel = tarjeta
        self.rrect(0, 0, w, h, radius, fill=BG, outline=LINE)
        if progress < 0.35 and (not self.expanded or self.anim):
            self.draw_collapsed(w, h)
        if progress > 0.2:
            self.draw_panel(w, h)

    @staticmethod
    def glyph(account):
        t = account.get("type", "")
        if t.startswith("codex"):
            return "◉"
        if t.startswith("claude"):
            return "✳"
        if t == "antigravity":
            return "▲"
        return "●"

    @staticmethod
    def kind(account):
        t = account.get("type", "")
        return "codex" if t.startswith("codex") else "claude" if t.startswith("claude") else t

    @staticmethod
    def free_of(row, win):
        d = (row.get("data") or {}).get(win) or {}
        return None if d.get("used_pct") is None else 100 - d["used_pct"]

    def col_x(self, i):
        return self.S(10) + i * self.S(self.COL)

    def draw_collapsed(self, w, h):
        cv, S = self.cv, self.S
        rows = self.rows or [{"account": a, "data": {}} for a in self.cfg.get("accounts", [])]
        col = S(self.COL)
        bw = max(5, int(col * 0.5))
        gh = int(h * 0.38)
        top, bottom = gh + 1, h - max(5, S(4))
        hover = getattr(self, "hover_i", None)
        prev_kind = None
        for i, row in enumerate(rows):
            x0 = self.col_x(i)
            cx = x0 + col / 2
            if hover == i:
                self.rrect(x0 + 1, 3, x0 + col - 1, h - 3, S(6), fill=CARD_HI, outline="")
            k = self.kind(row["account"])
            if prev_kind is not None and k != prev_kind:  # separador entre proveedores
                cv.create_line(x0, h * 0.25, x0, h * 0.75, fill=LINE)
            prev_kind = k
            color = row["account"].get("color", SUB)
            cv.create_text(cx, gh / 2 + 2, text=self.glyph(row["account"]), fill=color, font=self.f_glyph)
            x1 = cx - bw / 2
            r = bw / 2.0
            self.rrect(x1, top, x1 + bw, bottom, r, fill=TRACK, outline="")
            vals = [v for v in (self.free_of(row, "5h"), self.free_of(row, "week")) if v is not None]
            if vals:
                free = min(vals)
                y = bottom - (bottom - top) * free / 100.0
                if bottom - y >= 2:
                    self.rrect(x1, min(y, bottom - bw), x1 + bw, bottom, r, fill=level_color(free), outline="")
            else:
                cv.create_text(cx, (top + bottom) / 2, text="·", fill=SUB, font=self.f_small)

    # ------------------------------------------------------------- tooltip
    def on_hover(self, ev):
        if self.expanded or self.anim or self.drag or not self.rows:
            self.set_hover(None)
            return
        i = int((ev.x - self.S(10)) // self.S(self.COL))
        if not 0 <= i < len(self.rows):
            self.set_hover(None)
            return
        if self.tip and getattr(self.tip, "_idx", None) == i:
            return
        self.set_hover(i)
        self.show_tip(i)

    def set_hover(self, i):
        if getattr(self, "hover_i", None) != i:
            self.hover_i = i
            self.draw()
        if i is None:
            self.hide_tip()

    def show_tip(self, i):
        self.hide_tip()
        row, now = self.rows[i], time.time()
        lines = [row["account"].get("name", "?")]
        for win, label in (("5h", "5 h"), ("week", "Semana")):
            d = row["data"].get(win, {})
            if d.get("used_pct") is None:
                lines.append("%s: %s" % (label, d.get("detail") or "sin datos"))
                continue
            left = core.fmt_left(d["resets_at"] - now) if d.get("resets_at") else "—"
            lines.append("%s: %d%% libre · reinicia en %s" % (label, round(100 - d["used_pct"]), left))
        d5 = row["data"].get("5h", {})
        extra = d5.get("detail") or ""
        lines.append("%s · %s%s" % (d5.get("source", ""), core.fmt_ago(d5.get("updated_at"), now),
                                    (" · " + extra) if extra else ""))
        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        tip.configure(bg=LINE)
        fr = tk.Frame(tip, bg=CARD, padx=self.S(12), pady=self.S(9))
        fr.pack(padx=1, pady=1)
        tk.Label(fr, text="%s  %s" % (self.glyph(row["account"]), lines[0]), bg=CARD,
                 fg=row["account"].get("color", TEXT), font=self.f_name, justify="left").pack(anchor="w")
        for win, line in zip(("5h", "week"), lines[1:3]):
            f = self.free_of(row, win)
            tk.Label(fr, text=line, bg=CARD, fg=level_color(f) if f is not None else SUB, font=self.f_small,
                     justify="left").pack(anchor="w", pady=(self.S(2), 0))
        tk.Label(fr, text=lines[3], bg=CARD, fg=SUB, font=self.f_tiny, justify="left").pack(anchor="w",
                                                                                         pady=(self.S(4), 0))
        tip.update_idletasks()
        tw, th = tip.winfo_reqwidth(), tip.winfo_reqheight()
        bx, by = self.root.winfo_x(), self.root.winfo_y()
        cx = bx + self.S(10) + i * self.S(self.COL) + self.S(self.COL) // 2
        x = max(4, min(cx - tw // 2, self.root.winfo_screenwidth() - tw - 4))
        y = by - th - self.S(6) if by > th + 20 else by + self.cur_wh[1] + self.S(6)
        tip.geometry("+%d+%d" % (x, y))
        tip._idx = i
        self.tip = tip

    def hide_tip(self):
        if self.tip is not None:
            try:
                self.tip.destroy()
            except tk.TclError:
                pass
            self.tip = None

    def draw_panel(self, w, h):
        cv, S = self.cv, self.S
        now = time.time()
        cv.create_text(S(18), S(19), text="Límites IA", anchor="w", fill=TEXT, font=self.f_title, tags=("toggle",))
        cv.create_text(S(18), S(36), text="actualizado " + core.fmt_ago(self.last_refresh, now), anchor="w",
                       fill=SUB, font=self.f_tiny, tags=("toggle",))
        for x, sym, tag in ((w - S(78), "⟳", "refresh"), (w - S(50), "⚙", "settings"), (w - S(22), "✕", "toggle")):
            self.rrect(x - S(12), S(14), x + S(12), S(38), S(8), fill=CARD, outline="", tags=(tag,))
            cv.create_text(x, S(26), text=sym, fill=SUB, font=("Segoe UI Symbol", max(8, int(9 * self.ui))),
                           tags=(tag,))
        y = S(HEADER_H)
        for row in self.rows:
            if y > h:
                break
            self.draw_row(row, y, w, now)
            y += S(ROW_H)
        if h > y + S(4):
            cv.create_text(w / 2, y + S(14), text="clic derecho en la burbuja o en la bandeja = opciones",
                           fill=SUB, font=self.f_tiny)

    def chip(self, x_right, y, text, color):
        """Etiqueta redondeada alineada a la derecha; devuelve su ancho."""
        S = self.S
        tw = self.width_of(text, self.f_tiny)
        x1 = x_right - tw - S(14)
        self.rrect(x1, y - S(8), x_right, y + S(8), S(8), fill=mix(CARD, color, 0.18), outline="")
        self.cv.create_text(x_right - S(7), y, text=text, anchor="e", fill=color, font=self.f_tiny)
        return x_right - x1

    def draw_row(self, row, y, w, now):
        cv, S = self.cv, self.S
        a, data = row["account"], row["data"]
        color = a.get("color", SUB)
        self.rrect(S(10), y + S(4), w - S(10), y + S(ROW_H) - S(4), S(12), fill=CARD, outline="")
        # insignia del proveedor
        cx, cy = S(32), y + S(24)
        cv.create_oval(cx - S(11), cy - S(11), cx + S(11), cy + S(11), fill=mix(CARD, color, 0.25), outline="")
        cv.create_text(cx, cy, text=self.glyph(a), fill=color, font=self.f_glyph)
        # etiqueta de fuente
        d5 = data.get("5h", {})
        src = d5.get("source", "sin datos")
        label, chip_color = SOURCE_CHIP.get(src, (src.upper(), GREY))
        if src == "exacto" and (d5.get("detail") or "").startswith(("inactivo", "último", "Antigravity cerrado")):
            label, chip_color = "ÚLTIMO DATO", GREY
        chip_w = self.chip(w - S(20), cy, label, chip_color)
        name = self.fit(a.get("name", "?"), self.f_name, w - S(50) - S(20) - chip_w - S(8))
        cv.create_text(S(50), cy, text=name, anchor="w", fill=TEXT, font=self.f_name)
        for i, (key, lab) in enumerate((("5h", "5 h"), ("week", "Semana"))):
            d = data.get(key, {})
            yy = y + S(52) + i * S(22)
            cv.create_text(S(22), yy, text=lab, anchor="w", fill=SUB, font=self.f_small)
            x1, x2 = S(80), w - S(132)
            pct = d.get("used_pct")
            if pct is None:
                txt = self.fit(d.get("detail") or "sin datos", self.f_tiny, w - S(80) - S(20))
                cv.create_text(x1, yy, text=txt, anchor="w", fill=SUB, font=self.f_tiny)
                continue
            free = max(0.0, 100.0 - pct)
            self.rrect(x1, yy - S(4), x2, yy + S(4), S(4), fill=TRACK, outline="")
            if free > 0.5:
                self.rrect(x1, yy - S(4), max(x1 + S(8), x1 + (x2 - x1) * free / 100.0), yy + S(4), S(4),
                           fill=level_color(free), outline="")
            if d.get("resets_at"):
                left = core.fmt_left(d["resets_at"] - now)
            elif key == "week" and d.get("source") != "exacto":
                left = "7 d móvil"
            else:
                left = "sin uso"
            cv.create_text(w - S(20), yy, text=left, anchor="e", fill=SUB, font=self.f_tiny)
            lw = self.width_of(left, self.f_tiny)
            cv.create_text(w - S(20) - lw - S(8), yy, text="%d%%" % round(free), anchor="e",
                           fill=level_color(free), font=self.f_name)

    # ------------------------------------------------------------- mouse
    def on_press(self, ev):
        px, py = self.root.winfo_pointerxy()
        self.drag = (px, py, self.root.winfo_x(), self.root.winfo_y(), False)

    def on_motion(self, ev):
        if not self.drag or self.anim:
            return
        x0, y0, wx, wy, moved = self.drag
        # posición real del cursor (los eventos sintéticos/rezagados pueden traer coordenadas viejas)
        px, py = self.root.winfo_pointerxy()
        dx, dy = px - x0, py - y0
        threshold = self.S(12) if self.dock else self.S(5)  # anclada: hace falta un arrastre claro
        if not moved and abs(dx) + abs(dy) < threshold:
            return
        self.drag = (x0, y0, wx, wy, True)
        self.root.geometry("+%d+%d" % (wx + dx, wy + dy))

    def on_release(self, ev):
        if not self.drag:
            return
        moved = self.drag[4]
        self.drag = None
        if moved:
            if self.dock:  # al arrastrarla deja de estar anclada a la barra
                self.dock = False
                self.cfg["dock"] = False
            # el ancla es la esquina de la burbuja
            x, y = self.root.winfo_x(), self.root.winfo_y()
            if self.expanded:
                cw, ch = self.collapsed_size()
                w, h = self.cur_wh
                self.anchor = [x if x + w <= self.root.winfo_screenwidth() - 4 else x + w - cw, y]
            else:
                self.anchor = [x, y]
            self.cfg["position"] = self.anchor
            core.save_config(self.cfg)
            return
        if self.anim:
            return
        items = self.cv.find_overlapping(ev.x - 2, ev.y - 2, ev.x + 2, ev.y + 2)
        tags = set()
        for it in items:
            tags.update(self.cv.gettags(it))
        if self.expanded and "refresh" in tags:
            self.refresh()
        elif self.expanded and "settings" in tags:
            Settings(self)
        elif not self.expanded or "toggle" in tags or ev.y < self.S(HEADER_H):
            self.toggle()

    def on_menu(self, ev):
        self.hide_tip()
        if self.tray and self.tray.hwnd:
            # abrir el menú justo arriba de la burbuja (o abajo si la barra está arriba)
            top = self.root.winfo_y()
            y = top - self.S(4) if top > self.root.winfo_screenheight() / 2 else top + self.cur_wh[1] + self.S(4)
            self.tray.show_menu(self.root.winfo_pointerx(), y)
            return
        m = tk.Menu(self.root, tearoff=0)  # respaldo si no hay bandeja
        for e in self.menu_entries():
            if e[0] == "item":
                m.add_command(label=("✓ " if e[3] else "   ") + e[2], command=lambda c=e[1]: self.command(c))
            elif e[0] == "sep":
                m.add_separator()
        m.tk_popup(ev.x_root, ev.y_root)

    def set_opacity(self, v):
        self.cfg["opacity"] = v
        self.root.attributes("-alpha", v)
        core.save_config(self.cfg)

    def apply_config(self):
        core.save_config(self.cfg)
        self.refresh()

    def quit(self):
        core.save_config(self.cfg)
        if self.tray:
            self.tray.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


# ===================================================================== diálogos
class _Dialog(tk.Toplevel):
    def __init__(self, app, title):
        super().__init__(app.root)
        self.app = app
        self.title(title)
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.after(60, self._front)
        self.body = ttk.Frame(self, padding=12)
        self.body.pack(fill="both", expand=True)
        self.vars = {}
        self.row = 0

    def _front(self):
        self.lift()
        self.focus_force()
        winshell.force_front(winshell.toplevel_hwnd(self))

    def field(self, label, key, value="", width=28, values=None, hint=None):
        ttk.Label(self.body, text=label).grid(row=self.row, column=0, sticky="w", pady=3, padx=(0, 8))
        var = tk.StringVar(value="" if value is None else str(value))
        if values is not None:
            w = ttk.Combobox(self.body, textvariable=var, values=values, width=width - 2)
        else:
            w = ttk.Entry(self.body, textvariable=var, width=width)
        w.grid(row=self.row, column=1, sticky="we", pady=3)
        self.vars[key] = var
        self.row += 1
        if hint:
            ttk.Label(self.body, text=hint, foreground="#777").grid(row=self.row, column=1, sticky="w")
            self.row += 1
        return var

    def buttons(self, ok_text="Guardar"):
        f = ttk.Frame(self.body)
        f.grid(row=self.row, column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(f, text="Cancelar", command=self.destroy).pack(side="right", padx=(6, 0))
        ttk.Button(f, text=ok_text, command=self._ok).pack(side="right")
        self.bind("<Return>", lambda e: self._ok())
        self.bind("<Escape>", lambda e: self.destroy())

    def _ok(self):
        try:
            if self.ok() is not False:
                self.destroy()
        except ValueError as e:
            messagebox.showerror("Límites IA", str(e), parent=self)

    def ok(self):
        return None


class ManualDialog(_Dialog):
    """Cargar el % que muestra la app (Antigravity u otra cuenta manual)."""

    def __init__(self, app, account):
        super().__init__(app, "Cargar uso · %s" % account["name"])
        self.account = account
        m = account.get("manual") or {}
        now = time.time()

        def cur(w):
            d = m.get(w) or {}
            left = d.get("resets_at") and d["resets_at"] - now
            return (d.get("used_pct"), core.fmt_left(left).replace(" ", "") if left and left > 0 else "")
        u5, r5 = cur("5h")
        uw, rw = cur("week")
        ttk.Label(self.body, text="Copiá lo que muestra la app (% usado y cuánto falta para el reinicio).",
                  wraplength=320).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.row = 1
        self.field("5 h · % usado", "u5", u5, 10)
        self.field("5 h · reinicia en", "r5", r5, 10, hint="ej: 2h30m, 45m")
        self.field("Semana · % usado", "uw", uw, 10)
        self.field("Semana · reinicia en", "rw", rw, 10, hint="ej: 3d4h, 6d")
        self.buttons()

    def ok(self):
        for w, u, r in (("5h", "u5", "r5"), ("week", "uw", "rw")):
            us = self.vars[u].get().strip().replace("%", "").replace(",", ".")
            if not us:
                self.account.get("manual", {}).pop(w, None)
                continue
            core.set_manual(self.account, w, float(us), core.parse_duration(self.vars[r].get()))
        self.app.apply_config()


class CalibrateDialog(_Dialog):
    """Ajusta los límites estimados de Claude para que coincidan con lo que muestra Claude."""

    def __init__(self, app, account):
        super().__init__(app, "Calibrar · %s" % account["name"])
        self.account = account
        ttk.Label(self.body, wraplength=330, text=(
            "En Claude abrí Configuración → Uso y copiá el % USADO de cada límite. "
            "Con eso ajusto el límite estimado. Dejá vacío lo que no quieras calibrar.")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.row = 1
        self.field("Sesión (5 h) · % usado", "p5", "", 10)
        self.field("Semanal · % usado", "pw", "", 10)
        self.field("Semanal · reinicia en", "rw", "", 10, hint="ej: 3d4h (fija el día y hora del reinicio)")
        self.buttons("Calibrar")

    def ok(self):
        msgs = []
        rw = core.parse_duration(self.vars["rw"].get())
        if rw:
            reset = _dt.datetime.fromtimestamp(time.time() + rw).replace(second=0, microsecond=0)
            self.account["week_anchor"] = reset.isoformat()
        for w, key in (("5h", "p5"), ("week", "pw")):
            v = self.vars[key].get().strip().replace("%", "").replace(",", ".")
            if v:
                lim = core.calibrate_claude(self.account, w, float(v))
                msgs.append("%s: límite = %s unidades" % (w, "{:,}".format(lim).replace(",", ".")))
        self.app.apply_config()
        if msgs:
            messagebox.showinfo("Límites IA", "Calibrado.\n" + "\n".join(msgs), parent=self.app.root)


class AccountDialog(_Dialog):
    def __init__(self, settings, account=None):
        super().__init__(settings.app, "Cuenta")
        self.settings = settings
        self.account = account if account is not None else {"type": "codex", "name": "",
                                                              "color": core.PALETTE[0]}
        a = self.account
        self.discovered = core.discover_codex_accounts()
        self.field("Nombre", "name", a.get("name", ""))
        self.field("Tipo", "type", a.get("type", "codex_live"), values=list(core.TYPE_LABEL),
                   hint="codex_live / claude_exact / antigravity = exactos · manual = cargás el %")
        self.field("Color", "color", a.get("color", core.PALETTE[0]), 12)
        ttk.Button(self.body, text="Elegir…", command=self.pick_color).grid(row=self.row - 1, column=2, padx=4)
        ttk.Separator(self.body).grid(row=self.row, column=0, columnspan=3, sticky="we", pady=6)
        self.row += 1
        ttk.Label(self.body, text="Codex", font=("Segoe UI Semibold", 9)).grid(row=self.row, column=0, sticky="w")
        self.row += 1
        names = ["%s (%s)" % (c["name"], c["plan"]) for c in self.discovered]
        cur = next((n for n, c in zip(names, self.discovered) if c["account_id"] == a.get("account_id")), "")
        self.field("Cuenta del switcher", "codex_pick", cur, values=names,
                   hint="vacío = cualquier cuenta (la que esté activa)")
        self.field("Carpeta CODEX_HOME", "codex_home", a.get("codex_home", "~/.codex"),
                   hint="una carpeta por cuenta/workspace (ej. ~/.codex-business)")
        ttk.Label(self.body, text="Antigravity", font=("Segoe UI Semibold", 9)).grid(row=self.row, column=0,
                                                                                    sticky="w")
        self.row += 1
        self.field("Grupo de modelos", "group", a.get("group", "gemini"), values=["gemini", "3p"],
                   hint="gemini = Gemini · 3p = Claude y GPT")
        ttk.Separator(self.body).grid(row=self.row, column=0, columnspan=3, sticky="we", pady=6)
        self.row += 1
        ttk.Label(self.body, text="Claude", font=("Segoe UI Semibold", 9)).grid(row=self.row, column=0, sticky="w")
        self.row += 1
        self.field("Límite 5 h (unidades)", "limit_5h", a.get("limit_5h", core.DEFAULT_CLAUDE["limit_5h"]))
        self.field("Límite semanal", "limit_week", a.get("limit_week", core.DEFAULT_CLAUDE["limit_week"]),
                   hint="mejor: clic derecho → Calibrar Claude")
        self.field("Carpeta de Claude", "claude_dir", a.get("claude_dir", "~/.claude"))
        self.buttons()

    def pick_color(self):
        c = colorchooser.askcolor(self.vars["color"].get(), parent=self)[1]
        if c:
            self.vars["color"].set(c)

    def ok(self):
        a = self.account
        name = self.vars["name"].get().strip()
        if not name:
            raise ValueError("Poné un nombre.")
        t = self.vars["type"].get().strip()
        if t not in core.PROVIDERS:
            raise ValueError("Tipo inválido: " + t)
        a.update(name=name, type=t, color=self.vars["color"].get().strip() or core.PALETTE[0])
        if t == "codex_live":
            a["codex_home"] = self.vars["codex_home"].get().strip() or "~/.codex"
        elif t == "antigravity":
            a["group"] = self.vars["group"].get().strip() or "gemini"
        elif t == "codex":
            pick = self.vars["codex_pick"].get()
            names = ["%s (%s)" % (c["name"], c["plan"]) for c in self.discovered]
            a["account_id"] = self.discovered[names.index(pick)]["account_id"] if pick in names else None
            a["codex_home"] = self.vars["codex_home"].get().strip() or "~/.codex"
        elif t in ("claude", "claude_exact"):
            for k in core.DEFAULT_CLAUDE:
                a.setdefault(k, core.DEFAULT_CLAUDE[k])
            a["limit_5h"] = int(float(self.vars["limit_5h"].get()))
            a["limit_week"] = int(float(self.vars["limit_week"].get()))
            a["claude_dir"] = self.vars["claude_dir"].get().strip() or "~/.claude"
        else:
            a.setdefault("manual", {})
        if a not in self.app.cfg["accounts"]:
            self.app.cfg["accounts"].append(a)
        self.settings.reload()
        self.app.apply_config()


class Settings(tk.Toplevel):
    _open = None

    def __init__(self, app):
        if Settings._open is not None and Settings._open.winfo_exists():
            Settings._open.lift()
            return
        super().__init__(app.root)
        Settings._open = self
        self.app = app
        self.title("Límites IA · cuentas")
        self.attributes("-topmost", True)
        self.after(60, lambda: (self.lift(), self.focus_force(),
                                winshell.force_front(winshell.toplevel_hwnd(self))))
        f = ttk.Frame(self, padding=12)
        f.pack(fill="both", expand=True)
        self.lb = tk.Listbox(f, width=42, height=10, activestyle="none")
        self.lb.grid(row=0, column=0, rowspan=8, sticky="nsew")
        self.lb.bind("<Double-Button-1>", lambda e: self.edit())
        for i, (txt, cmd) in enumerate((("Agregar…", self.add), ("Editar…", self.edit), ("Quitar", self.remove),
                                        ("Subir", lambda: self.move(-1)), ("Bajar", lambda: self.move(1)),
                                        ("Detectar Codex", self.detect))):
            ttk.Button(f, text=txt, command=cmd, width=16).grid(row=i, column=1, padx=(8, 0), pady=2, sticky="we")
        ttk.Label(f, text="Actualizar cada (s):").grid(row=8, column=0, sticky="w", pady=(10, 0))
        self.refresh_var = tk.StringVar(value=str(app.cfg.get("refresh_seconds", 60)))
        e = ttk.Entry(f, textvariable=self.refresh_var, width=8)
        e.grid(row=8, column=1, sticky="w", pady=(10, 0), padx=(8, 0))
        e.bind("<FocusOut>", lambda ev: self.save_refresh())
        ttk.Label(f, text="Config: " + core.CONFIG_FILE, foreground="#777").grid(row=9, column=0, columnspan=2,
                                                                              sticky="w", pady=(6, 0))
        ttk.Button(f, text="Cerrar", command=self.close).grid(row=10, column=1, sticky="e", pady=(10, 0))
        ttk.Button(f, text=about.LABEL, command=lambda: about.show_about(self.app)).grid(
            row=10, column=0, sticky="w", pady=(10, 0))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.reload()

    def reload(self):
        self.lb.delete(0, "end")
        for a in self.app.cfg["accounts"]:
            self.lb.insert("end", "%s   [%s]" % (a["name"], core.TYPE_LABEL.get(a.get("type"), a.get("type"))))

    def sel(self):
        s = self.lb.curselection()
        return s[0] if s else None

    def add(self):
        AccountDialog(self)

    def edit(self):
        i = self.sel()
        if i is not None:
            AccountDialog(self, self.app.cfg["accounts"][i])

    def remove(self):
        i = self.sel()
        if i is None:
            return
        a = self.app.cfg["accounts"][i]
        if messagebox.askyesno("Límites IA", "¿Quitar «%s» del widget?" % a["name"], parent=self):
            del self.app.cfg["accounts"][i]
            self.reload()
            self.app.apply_config()

    def move(self, d):
        i = self.sel()
        acc = self.app.cfg["accounts"]
        if i is None or not 0 <= i + d < len(acc):
            return
        acc[i], acc[i + d] = acc[i + d], acc[i]
        self.reload()
        self.lb.selection_set(i + d)
        self.app.apply_config()

    def detect(self):
        known = {a.get("account_id") for a in self.app.cfg["accounts"] if a.get("type") == "codex"}
        added = 0
        for c in core.discover_codex_accounts():
            if c["account_id"] not in known:
                n = len(self.app.cfg["accounts"])
                self.app.cfg["accounts"].append({"name": "Codex · %s (sesiones)" % c["name"], "type": "codex",
                                                 "account_id": c["account_id"], "codex_home": "~/.codex",
                                                 "plan": c["plan"], "color": core.PALETTE[n % len(core.PALETTE)]})
                added += 1
        self.reload()
        self.app.apply_config()
        messagebox.showinfo("Límites IA", "Cuentas de Codex nuevas: %d" % added, parent=self)

    def save_refresh(self):
        try:
            self.app.cfg["refresh_seconds"] = max(15, int(self.refresh_var.get()))
            core.save_config(self.app.cfg)
        except ValueError:
            pass

    def close(self):
        self.save_refresh()
        Settings._open = None
        self.destroy()


def main():
    if not single_instance():
        return
    Widget().run()


if __name__ == "__main__":
    main()
