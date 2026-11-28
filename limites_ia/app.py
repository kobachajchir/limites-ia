"""Límites IA v3: píldora y panel con dibujo suave (Pillow) en ventanas con transparencia real.

Estilos: 'oscuro' | 'win11'.  Disposición: 'horizontal' (anclada en la barra) | 'vertical' (tarjeta).
"""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path

from . import coordinator, coord_views, core, ui, views, winshell
from .widget import CalibrateDialog, ManualDialog, Settings, single_instance

ANIM_MS = 190


class App:
    def __init__(self):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
        self.root = tk.Tk()
        self.root.withdraw()
        self.cfg = core.load_config()
        self.rows = []
        self.last_refresh = None
        self.q = queue.Queue()
        self.style = self.cfg.get("style", "win11")
        self.layout = self.cfg.get("layout", "horizontal")
        self.ui_scale = float(self.cfg.get("ui_scale", 1.3))
        self.dock = bool(self.cfg.get("dock", True))
        self.show_bubble = bool(self.cfg.get("show_bubble", True))
        self.opacity = float(self.cfg.get("opacity", 1.0))
        self.blur_radius = max(0, min(32, int(self.cfg.get("blur_radius", 16))))
        self._backdrop = None
        self.motion = ui.animations_enabled()
        self.t = views.theme(self.style)
        self.dpi = self._dpi()
        self.tb = winshell.taskbar()
        self.hover = None
        self.hover_btn = None
        self.drag = None
        self.panel_open = False
        self.anim = None
        self._anim_after = None
        self._outside_closed_at = float('-inf')
        self.press_btn = None
        self.press_amount = 0.0
        self._press_after = None
        self._press_origin = None
        self.hits = []
        self.panel_hits = {}
        self.panel_m = 0
        self.coord_script = coordinator.find_script()
        self.coord_state = coordinator.State(installed=bool(self.coord_script))
        self.coord_hit = None
        self.coord_side = False
        self.coord_pending = False
        self.coord_reading = False
        self.coord_dialog = None
        self._pill_base = None

        # ventanas en su propio hilo; sus eventos llegan por la cola
        self.uit = ui.UIThread([(lambda k, x, y: self.q.put(("pill", (k, x, y))), False),
                                (lambda k, x, y: self.q.put(("panel", (k, x, y))), False),
                                (None, True)], on_outside=lambda x, y: self.q.put(("outside", (x, y))))
        self.pill, self.panel, self.tipw = self.uit.windows
        self.pill.drag_threshold = int((12 if self.dock else 5) * self.dpi)

        self.icon_path = os.path.join(core.CONFIG_DIR, "tray.ico")
        self.tray = None
        self._icon_sig = None
        try:
            os.makedirs(core.CONFIG_DIR, exist_ok=True)
            winshell.make_icon(self.icon_path, [])
            self.tray = winshell.Tray(lambda c: self.q.put(("cmd", c)), self.icon_path, "Límites IA",
                                      menu_builder=self.menu_entries)
        except Exception as e:
            print("sin bandeja:", e, file=sys.stderr)

        self.render_pill()
        self.refresh()
        self.root.after(16, self.poll)
        self.root.after(30000, self.tick)
        self.root.after(400, self.keep_top)
        self.root.after(4000, self._promote_icon)
        self.root.after(0, self._coord_tick)
        self.root.after(33, self._coord_frame)

    # ------------------------------------------------------------------ escala
    @staticmethod
    def _dpi():
        try:
            return ctypes.windll.user32.GetDpiForSystem() / 96.0
        except Exception:
            return 1.0

    @property
    def u(self):
        return self.dpi * self.ui_scale

    # ------------------------------------------------------------------ datos
    def refresh(self):
        cfg = self.cfg

        def work():
            try:
                self.q.put(("rows", core.collect(cfg)))
            except Exception as e:
                print("error:", e, file=sys.stderr)

        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "cmd":
                    self.command(val)
                elif kind == "pill":
                    self.pill_event(*val)
                elif kind == "panel":
                    self.panel_event(*val)
                elif kind == "outside":
                    self.outside_event(*val)
                elif kind == "coord_state":
                    self.coord_reading = False
                    if not self.coord_pending:
                        self._set_coord_state(*val)
                elif kind == "coord_saved":
                    self.coord_pending = False
                    error, snapshot = val
                    if error:
                        from tkinter import messagebox
                        messagebox.showerror("Coordinador", error, parent=self.coord_dialog or self.root)
                    if snapshot:
                        self._set_coord_state(*snapshot)
                    if self.panel_open and not self.anim:
                        self.render_panel()
                elif kind == "rows":
                    self.rows = val
                    self.last_refresh = time.time()
                    self.render_pill()
                    if self.panel_open and not self.anim:
                        self.render_panel()
                    try:
                        self.update_tray()
                    except Exception as e:
                        print("bandeja:", e, file=sys.stderr)
        except queue.Empty:
            pass
        self.root.after(16, self.poll)

    def tick(self):
        if self.style == "win11":
            self.t = views.theme("win11")  # sigue el tema claro/oscuro de Windows
        if self.last_refresh is None or time.time() - self.last_refresh >= self.cfg.get("refresh_seconds", 60):
            self.refresh()
        else:
            self.render_pill()
            if self.panel_open and not self.anim:
                self.render_panel()
        self.root.after(30000, self.tick)

    def view_rows(self):
        return self.rows or [{"account": a, "data": {}} for a in self.cfg.get("accounts", [])]

    # ------------------------------------------------------------------ geometría
    def screen(self):
        return self.root.winfo_screenwidth(), self.root.winfo_screenheight()

    def pill_xy(self, w, h):
        sw, sh = self.screen()
        tb = self.tb
        if self.dock and tb and tb["edge"] in ("bottom", "top"):
            l, t_, r, b = tb["rect"]
            if self.layout == "horizontal":
                return tb["tray_left"] - w - int(8 * self.dpi), t_ + ((b - t_) - h) // 2
            # vertical: tarjeta sobre la barra, a la derecha
            y = t_ - h - int(12 * self.dpi) if tb["edge"] == "bottom" else b + int(12 * self.dpi)
            return sw - w - int(12 * self.dpi), y
        pos = self.cfg.get("position") or [sw - w - 40, 80]
        return max(0, min(int(pos[0]), sw - w)), max(0, min(int(pos[1]), sh - h))

    def pill_height(self):
        h = int(round(38 * self.u))
        tb = self.tb
        if self.dock and self.layout == "horizontal" and tb and tb["edge"] in ("bottom", "top"):
            h = min(h, (tb["rect"][3] - tb["rect"][1]) - int(6 * self.dpi))
        return h

    # ------------------------------------------------------------------ píldora
    def render_pill(self):
        rows = self.view_rows()
        if self.layout == "horizontal":
            img, self.hits = views.pill_h(rows, self.t, self.u, self.pill_height(), self.hover)
        else:
            img, self.hits = views.pill_v(rows, self.t, self.u, self.hover)
        self._pill_base = img
        self._present_pill()

    def _present_pill(self, phase=None):
        if not self.show_bubble:
            self.pill.hide()
            return
        img, self.coord_hit = coord_views.attach_pill(self._pill_base, self.t, self.u, self.coord_state,
                                                      self.layout, phase)
        if self.pill.dragging:
            self.pill.show(img, self.pill.x, self.pill.y, 255 * self.opacity)
            return
        x, y = self.pill_xy(*img.size)
        self.pill.show(img, x, y, 255 * self.opacity)

    def hit_index(self, x, y):
        v = x if self.layout == "horizontal" else y
        for i, (a, b) in enumerate(self.hits):
            if a <= v < b:
                return i
        return None

    def pill_event(self, kind, x, y):
        if kind == "dragstart":
            self.hide_tip()
            self.close_panel(instant=True)
            return
        if kind == "drop":
            self.dock = False
            self.pill.drag_threshold = int(5 * self.dpi)
            self.cfg["dock"] = False
            self.cfg["position"] = [x, y]
            core.save_config(self.cfg)
            self.render_pill()
            return
        if kind == "click":
            if self.coord_hit and self._coord_hit_at(x, y):
                if self.panel_open and self.coord_side:
                    self.close_panel()
                else:
                    self._toggle_coord()
            else:
                self.toggle_panel()
            return
        if kind == "rup":
            self.hide_tip()
            self.show_menu()
            return
        if kind == "leave":
            if self.hover is not None:
                self.hover = None
                self.render_pill()
            self.hide_tip()
            return
        if kind == "move" and not self.pill.dragging:
            i = self.hit_index(x, y)
            if i != self.hover:
                self.hover = i
                self.render_pill()
                if i is None or self.panel_open:
                    self.hide_tip()
                else:
                    self.show_tip(i)

    def _coord_hit_at(self, x, y):
        left, top, right, bottom = self.coord_hit
        return left <= x < right and top <= y < bottom

    # ------------------------------------------------------------------ coordinador
    def _coord_tick(self):
        if not self.coord_reading and not self.coord_pending:
            self.coord_reading = True
            folders = tuple(self.cfg.get("coord_folders", ()))

            def read():
                script = coordinator.find_script()
                self.q.put(("coord_state", (script, coordinator.read_state(script, folders))))

            threading.Thread(target=read, daemon=True).start()
        self.root.after(900, self._coord_tick)

    def _set_coord_state(self, script, state):
        self.coord_script = script
        if state != self.coord_state:
            self.coord_state = state
            self._present_pill()
            if self.panel_open and self.coord_side and not self.anim:
                self.render_panel()

    def _coord_frame(self):
        if self.coord_state.active and self.motion and self.show_bubble and not self.pill.dragging:
            self._present_pill(time.monotonic()/1.45)
            delay = 33
        else:
            delay = 200
        self.root.after(delay, self._coord_frame)

    def _toggle_coord(self):
        was_open = self.panel_open
        self.coord_side = not self.coord_side if was_open else True
        if was_open:
            self.close_panel(instant=True)
        self.open_panel()

    def _save_coord(self, *, mode=None, roles=None):
        if not self.coord_script or self.coord_pending:
            return
        self.coord_pending = True
        if self.panel_open and not self.anim:
            self.render_panel()
        script = self.coord_script
        folders = tuple(self.cfg.get("coord_folders", ()))

        def save():
            error = None
            try:
                coordinator.change(script, mode=mode, roles=roles)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                error = ("No se pudo guardar el cambio. Revisá la instalación de la skill "
                         "y su configuración global.")
            self.q.put(("coord_saved", (error, (script, coordinator.read_state(script, folders)))))

        threading.Thread(target=save, daemon=True).start()

    def _coord_settings(self):
        if self.coord_dialog:
            self.coord_dialog.lift()
            return
        win = self.coord_dialog = tk.Toplevel(self.root)
        win.title("Coordinador · Roles y carpetas")
        win.resizable(True, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Roles globales de la skill").grid(row=0, column=0, columnspan=2, sticky="w")
        names = {label: agent for agent, label in coordinator.AGENTS.items()}
        role_vars = []
        for row, (label, role) in enumerate((("Piensa", self.coord_state.thinker),
                                             ("Ejecuta", self.coord_state.executor)), start=1):
            value = tk.StringVar(win, value=coordinator.AGENTS[role])
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Combobox(body, textvariable=value, values=list(names),
                         state="readonly" if self.coord_script else "disabled", width=30).grid(
                row=row, column=1, sticky="ew", padx=(12, 0))
            role_vars.append(value)
        ttk.Label(body, text="Carpetas de trabajo para observar la actividad").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(16, 5))
        folders = tk.Listbox(body, width=58, height=5, exportselection=False)
        folders.grid(row=4, column=0, columnspan=2, sticky="ew")
        for path in self.cfg.get("coord_folders", ()):
            folders.insert("end", path)

        def add():
            selected = filedialog.askdirectory(parent=win, title="Elegí la carpeta del proyecto")
            if selected:
                folder = str(Path(selected))
                if folder not in folders.get(0, "end"):
                    folders.insert("end", folder)

        def remove():
            selected = folders.curselection()
            if selected:
                folders.delete(selected[0])

        def dismiss():
            self.coord_dialog = None
            win.destroy()

        status = tk.StringVar(win)

        def save():
            roles = tuple(names[var.get()] for var in role_vars)
            old = (self.coord_state.thinker, self.coord_state.executor)
            if self.coord_script and roles[0] == roles[1] and roles != old:
                status.set("Elegí dos agentes distintos.")
                return
            self.set_cfg(coord_folders=list(folders.get(0, "end")))
            if self.coord_script and roles != old:
                self._save_coord(roles=roles)
            dismiss()

        ttk.Button(body, text="Agregar carpeta…", command=add).grid(row=5, column=0, sticky="w", pady=6)
        ttk.Button(body, text="Quitar seleccionada", command=remove).grid(row=5, column=1, sticky="w", pady=6)
        ttk.Label(body, textvariable=status).grid(row=6, column=0, columnspan=2, sticky="w")
        ttk.Button(body, text="Cancelar", command=dismiss).grid(row=7, column=0, sticky="w", pady=(8, 0))
        ttk.Button(body, text="Guardar", command=save).grid(row=7, column=1, sticky="e", pady=(8, 0))
        body.columnconfigure(1, weight=1)
        win.protocol("WM_DELETE_WINDOW", dismiss)
        win.bind("<Escape>", lambda event: dismiss())
        win.attributes("-topmost", True)
        win.lift()

    # ------------------------------------------------------------------ tooltip
    def show_tip(self, i):
        rows = self.view_rows()
        if not 0 <= i < len(rows):
            return
        img, m = views.tip(rows[i], self.t, self.u, time.time())
        sw, sh = self.screen()
        a, b = self.hits[i]
        if self.layout == "horizontal":
            cx = self.pill.x + (a + b) / 2.0
            x = cx - img.width / 2.0
            if self.pill.y > sh / 2:
                y = self.pill.y - img.height + m - 6 * self.dpi
            else:
                y = self.pill.y + self.pill.h - m + 6 * self.dpi
        else:
            x = self.pill.x - img.width + m - 6 * self.dpi
            y = self.pill.y + (a + b) / 2.0 - img.height / 2.0
        x = max(-m, min(x, sw - img.width + m))
        self.tipw.show(img, x, y, 255)

    def hide_tip(self):
        self.tipw.hide()

    # ------------------------------------------------------------------ panel
    def render_panel(self, present=True):
        # Eventos leave/move encolados antes de hide nunca deben resucitar la ventana.
        if not self.panel_open:
            return
        def draw(scale):
            return views.panel(self.view_rows(), self.t, scale, time.time(), self.last_refresh,
                               self.hover_btn, self.press_btn, self.press_amount, self.motion,
                               coord_state=self.coord_state if self.coord_side else None,
                               coord_pending=self.coord_pending, coord_button=True)

        img, self.panel_hits, self.panel_m = draw(self.u)
        self.panel_u = self.u
        max_w = self.screen()[0] - 16 * self.dpi
        max_h = self.screen()[1] - 16 * self.dpi
        if img.height > max_h or img.width > max_w:
            self.panel_u *= min(max_h / img.height, max_w / img.width)
            img, self.panel_hits, self.panel_m = draw(self.panel_u)
        x, y = self.panel_xy(img.width, img.height, self.panel_m)
        if self._backdrop is not None and self._backdrop.size == img.size:
            img = views.with_backdrop(img, self._backdrop, self.panel_m, self.t['panel_r'] * self.panel_u)
        self.panel.set_image(img)
        if present and not self.anim:
            self.panel.update(x, y, 255 * self.opacity)
        return x, y

    def panel_xy(self, w, h, m):
        sw, sh = self.screen()
        gap = 8 * self.dpi
        if not self.pill.visible:  # modo sólo bandeja: arriba de la bandeja
            tb = self.tb
            bottom = tb["rect"][1] if tb and tb["edge"] == "bottom" else sh
            return sw - w + m - 12 * self.dpi, bottom - h + m - gap
        px, py, pw, ph = self.pill.x, self.pill.y, self.pill.w, self.pill.h
        if self.layout == "vertical":
            x = px - gap - (w - m)
            y = py + ph - (h - m)
        else:
            x = px + pw - (w - m)
            y = py - gap - (h - m) if py > sh / 2 else py + ph + gap - m
        return max(-m, min(x, sw - w + m)), max(-m, min(y, sh - h + m))

    def toggle_panel(self):
        if self.panel_open:
            self.close_panel()
        else:
            self.open_panel()

    def open_panel(self):
        if self.panel_open:
            return
        self._cancel_anim()
        self.hide_tip()
        self.panel.hide()  # captura sin incluir nuestra propia superficie
        self.panel_open = True
        self.hover_btn = self.press_btn = self._press_origin = None
        self.press_amount = 0.0
        self._backdrop = None
        x, y = self.render_panel(present=False)
        self._capture_backdrop(x, y)
        if self._backdrop is not None:
            self.render_panel(present=False)
        self.uit.watch_outside(True)
        self.anim = ("open", time.monotonic(), x, y, 0.0, y + self._slide(), 1.0, y)
        self._anim_step()

    def close_panel(self, instant=False):
        if not self.panel_open:
            return
        self.panel_open = False
        self.hover_btn = self.press_btn = self._press_origin = None
        self.uit.watch_outside(False)
        self._cancel_anim()
        if self._press_after is not None:
            self.root.after_cancel(self._press_after)
            self._press_after = None
        if instant or not self.panel.visible:
            self.panel.hide()
            self._backdrop = None
            self.anim = None
            return
        x, y = self.panel_xy(self.panel.w, self.panel.h, self.panel_m)
        opacity = max(1, 255 * self.opacity)
        self.anim = ("close", time.monotonic(), x, y, self.panel.alpha / opacity,
                     self.panel.y, 0.0, y + self._slide())
        self._anim_step()

    def _slide(self):
        sign = 1 if self.pill.y > self.screen()[1] / 2 or self.layout == "vertical" else -1
        return sign * 14 * self.dpi if self.motion else 0

    def _cancel_anim(self):
        if self._anim_after is not None:
            self.root.after_cancel(self._anim_after)
            self._anim_after = None
        self.anim = None

    def _capture_backdrop(self, x, y):
        if self.style != 'win11' or not self.blur_radius:
            return
        from PIL import ImageGrab, ImageFilter
        try:
            x, y = int(x), int(y)
            pad = self.blur_radius * 2
            image = ImageGrab.grab(bbox=(x-pad, y-pad, x+self.panel.w+pad, y+self.panel.h+pad),
                                   all_screens=True)
            self._backdrop = image.filter(ImageFilter.GaussianBlur(self.blur_radius)).crop(
                (pad, pad, pad+self.panel.w, pad+self.panel.h)).convert('RGBA')
        except OSError as exc:
            print('Sin desenfoque de fondo:', exc, file=sys.stderr)

    def outside_event(self, x, y):
        if not self.coord_dialog and self.panel_open and not (self.panel.contains(x, y) or self.pill.contains(x, y)):
            self._outside_closed_at = time.monotonic()
            self.close_panel()

    def _anim_step(self):
        self._anim_after = None
        if not self.anim:
            return
        kind, t0, x, y, a0, y0, a1, y1 = self.anim
        k = min(1.0, (time.monotonic() - t0) * 1000.0 / ANIM_MS)
        e = ui.ease_out(k)
        alpha = 255 * self.opacity * (a0 + (a1-a0)*e)
        self.panel.update(x, y0 + (y1-y0)*e, alpha)
        if k < 1.0:
            self._anim_after = self.root.after(10, self._anim_step)
        else:
            self.panel.update(x, y, alpha)
            if kind == "close":
                self.panel.hide()
                self._backdrop = None
            self.anim = None

    def panel_event(self, kind, x, y):
        if not self.panel_open:
            return
        btn = None
        for name, (x1, y1, x2, y2) in self.panel_hits.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                btn = name
        if kind == 'down':
            self._press_origin = btn
            self._button_feedback(btn, 1.0)
        elif kind in ('up', 'cancel'):
            self._button_feedback(self.press_btn, 0.0)
            if kind == 'cancel':
                self._press_origin = None
        elif kind == "move":
            if btn != self.hover_btn:
                self.hover_btn = btn
                if not self.anim:
                    self.render_panel()
        elif kind == "leave":
            if self.hover_btn:
                self.hover_btn = None
                if not self.anim:
                    self.render_panel()
        elif kind == "click":
            if btn != self._press_origin:
                return
            if btn == "close":
                self.close_panel()
            elif btn == "refresh":
                self.refresh()
            elif btn == "settings":
                Settings(self)
            elif btn == "coord:panel":
                self._toggle_coord()
            elif btn == "coord:settings":
                self._coord_settings()
            elif btn and btn.startswith("coord:"):
                mode = btn.split(":", 1)[1]
                if mode != self.coord_state.mode:
                    self._save_coord(mode=mode)
        elif kind == "rup":
            self.show_menu()

    def _button_feedback(self, btn, target):
        if self._press_after is not None:
            self.root.after_cancel(self._press_after)
        self.press_btn = btn
        if target == 1.0:
            self.press_amount = max(self.press_amount, .65)
        start, t0 = self.press_amount, time.monotonic()
        def step():
            self._press_after = None
            if not self.panel_open:
                return
            k = min(1.0, (time.monotonic()-t0)/0.12)
            self.press_amount = start + (target-start)*ui.ease_out(k)
            if not self.anim:
                self.render_panel()
            if k < 1:
                self._press_after = self.root.after(16, step)
            elif target == 0:
                self.press_btn = None
        step()

    # ------------------------------------------------------------------ menú y bandeja
    def show_menu(self):
        if not (self.tray and self.tray.hwnd):
            return
        sw, sh = self.screen()
        y = self.pill.y - 4 if self.pill.y > sh / 2 else self.pill.y + self.pill.h + 4
        self.tray.show_menu(ui.cursor_pos()[0], y)

    def menu_entries(self):
        sizes = [("item", "size:%s" % v, "%d%%" % round(v * 100), abs(v - self.ui_scale) < 0.01)
                 for v in (1.0, 1.15, 1.3, 1.5, 1.75)]
        ops = [("item", "opacity:%s" % v, "%d%%" % round(v * 100), abs(v - self.opacity) < 0.01)
               for v in (1.0, 0.95, 0.9, 0.8)]
        blurs = [("item", "blur:%s" % v, label, self.blur_radius == v)
                 for v, label in ((0, 'Desactivado'), (8, 'Suave'), (16, 'Medio'), (24, 'Intenso'))]
        styles = [("item", "style:" + k, label, self.style == k) for k, label in views.STYLES]
        layouts = [("item", "layout:horizontal", "Horizontal (en la barra de tareas)", self.layout == "horizontal"),
                   ("item", "layout:vertical", "Vertical (tarjeta)", self.layout == "vertical")]
        manual = [("item", "manual:%d" % i, a["name"], False)
                  for i, a in enumerate(self.cfg["accounts"]) if a.get("type") == "manual"]
        e = [("item", "toggle", "Mostrar / ocultar panel", False), ("item", "refresh", "Actualizar ahora", False),
             ("item", "coord_panel", "Abrir Coordinador", False),
             ("sep",),
             ("sub", "Estilo", styles), ("sub", "Disposición", layouts),
             ("sub", "Tamaño", sizes), ("sub", "Opacidad", ops),
             ("sub", "Desenfoque del panel (Windows 11)", blurs),
             ("item", "dock", "Anclar a la barra de tareas", self.dock),
             ("item", "bubble", "Mostrar píldora", self.show_bubble),
             ("sep",),
             ("item", "settings", "Configurar cuentas…", False),
             ("item", "calibrate", "Calibrar Claude…", False)]
        if manual:
            e.append(("sub", "Cargar % manual", manual))
        e += [("sub", "Iniciar sesión", [("item", "claude_login", "Claude CLI (dato exacto de Claude)", False),
                                         ("item", "codex_login:personal", "Codex · Personal", False),
                                         ("item", "codex_login:business", "Codex · Business", False)]),
              ("sep",), ("item", "quit", "Salir", False)]
        return e

    def set_cfg(self, **kw):
        self.cfg.update(kw)
        core.save_config(self.cfg)

    def command(self, c):
        if c == "toggle":
            if time.monotonic() - self._outside_closed_at >= 0.4:
                self.toggle_panel()
        elif c == "refresh":
            self.refresh()
        elif c == "coord_panel":
            if not self.panel_open or not self.coord_side:
                self._toggle_coord()
        elif c == "dock":
            self.dock = not self.dock
            self.pill.drag_threshold = int((12 if self.dock else 5) * self.dpi)
            self.set_cfg(dock=self.dock)
            self.tb = winshell.taskbar()
            self.close_panel(instant=True)
            self.render_pill()
        elif c == "bubble":
            self.show_bubble = not self.show_bubble
            self.set_cfg(show_bubble=self.show_bubble)
            self.render_pill()
        elif c.startswith("style:"):
            self.style = c[6:]
            self.t = views.theme(self.style)
            self.set_cfg(style=self.style)
            self._rerender()
        elif c.startswith("layout:"):
            self.layout = c[7:]
            self.set_cfg(layout=self.layout)
            self.hover = None
            self._rerender()
        elif c.startswith("size:"):
            self.ui_scale = float(c[5:])
            self.set_cfg(ui_scale=self.ui_scale)
            self._rerender()
        elif c.startswith('blur:'):
            self.blur_radius = max(0, min(32, int(c[5:])))
            self.set_cfg(blur_radius=self.blur_radius)
            if self.panel_open:
                self.close_panel(instant=True)
                self.open_panel()
        elif c.startswith("opacity:"):
            self.opacity = float(c[8:])
            self.set_cfg(opacity=self.opacity)
            self._rerender()
        elif c == "settings":
            Settings(self)
        elif c == "calibrate":
            cl = [a for a in self.cfg["accounts"] if a.get("type") in ("claude", "claude_exact")]
            if cl:
                CalibrateDialog(self, cl[0])
        elif c.startswith("manual:"):
            ManualDialog(self, self.cfg["accounts"][int(c[7:])])
        elif c == "claude_login":
            subprocess.Popen(["powershell", "-NoExit", "-Command",
                              "Write-Host 'Iniciá sesión en Claude (se abre el navegador)' -ForegroundColor Cyan; "
                              "claude auth login"], creationflags=0x00000010)
        elif c.startswith("codex_login:"):
            script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "codex-login.ps1")
            subprocess.Popen(["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-File", script, c[12:]],
                             creationflags=0x00000010)
        elif c == "quit":
            self.quit()

    def _rerender(self):
        self.hide_tip()
        self.render_pill()
        if self.panel_open:
            self.close_panel(instant=True)
            self.open_panel()

    def update_tray(self):
        if not self.tray:
            return
        levels, tip = [], ["Límites IA"]
        for r in self.rows:
            f = views.worst(r)
            c = views.level(views.theme("oscuro"), f)
            levels.append((f, tuple(c[:3])))
            f5, fw = views.free_of(r, "5h"), views.free_of(r, "week")
            tip.append("%s %s/%s" % (views.short_name(r["account"]["name"])[:18],
                                     "—" if f5 is None else "%d%%" % f5, "—" if fw is None else "%d%%" % fw))
        sig = tuple((None if v is None else round(v / 5), c) for v, c in levels)
        reload_icon = sig != self._icon_sig
        if reload_icon:
            winshell.make_icon(self.icon_path, levels)
            self._icon_sig = sig
        text = "\n".join(tip)
        self.tray.update(text[:127], reload_icon)

    def _promote_icon(self):
        try:
            if winshell.promote_tray_icon() and self.tray:
                self.tray.readd()
        except Exception:
            pass

    # ------------------------------------------------------------------ siempre arriba
    def keep_top(self):
        try:
            self._tick = getattr(self, "_tick", 0) + 1
            if self._tick % 12 == 0:
                tb = winshell.taskbar()
                if tb and tb != self.tb:
                    self.tb = tb
                    self.render_pill()
            dialogs = [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_viewable()]
            menu_open = bool(self.tray and self.tray.menu_open)
            if not dialogs and not menu_open and not self.pill.dragging:
                if self.pill.visible:
                    self.pill.top()
                if self.panel.visible:
                    self.panel.top()
                if self.tipw.visible:
                    self.tipw.top()
        except Exception:
            pass
        self.root.after(400, self.keep_top)

    # ------------------------------------------------------------------ compat. con diálogos
    def apply_config(self):
        core.save_config(self.cfg)
        self.refresh()

    def quit(self):
        self._cancel_anim()
        core.save_config(self.cfg)
        if self.tray:
            self.tray.close()
        self.uit.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    if not single_instance():
        return
    App().run()


if __name__ == "__main__":
    main()
