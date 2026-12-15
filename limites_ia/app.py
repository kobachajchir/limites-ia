"""Límites IA v3: píldora y panel con dibujo suave (Pillow) en ventanas con transparencia real.

Estilos: 'oscuro' | 'win11'.  Disposición: 'horizontal' (anclada en la barra) | 'vertical' (tarjeta).
"""
import ctypes
import datetime as dt
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, ttk
from pathlib import Path

from PIL import Image

from . import (claude_connection, codex_speed, coordinator, coord_chat, coord_expression, coord_install, coord_models, coord_views,
               core, quota_monitor, ui, usage_ledger, views, winshell)
from . import about
from .widget import CalibrateDialog, ManualDialog, Settings, single_instance

ANIM_MS = 190
PILL_MORPH_MS = 220
SIDEBAR_MS = 220
FAST_WAVE_MS = 260
REFRESH_SPIN_MS = 280
GEAR_SPIN_MS = 150
BUTTON_TIP_MS = 400
MODE_SLIDE_SECONDS = .16
BLUR_LEVELS = ((0, "Desactivado"), (18, "Suave"), (36, "Medio"), (64, "Intenso"))
BLUR_DEFAULT = 36
BLUR_MAX = 96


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
        self._rows_loaded = False
        self.last_refresh = None
        self._refresh_jobs = 0
        self._retry_queue = {}
        self._retry_until = {}
        self._active_refresh = None
        self._monitor = quota_monitor.QuotaMonitor()
        self._diagnosis_key = None
        self._history_days = 0
        self._history_series = 0
        self.q = queue.Queue()
        self.style = self.cfg.get("style", "win11")
        self.layout = self.cfg.get("layout", "horizontal")
        self.ui_scale = float(self.cfg.get("ui_scale", 1.3))
        self.dock = bool(self.cfg.get("dock", True))
        self.pill_compact = bool(self.cfg.get('pill_compact', False)) and not self.dock and self.layout == 'horizontal'
        self.show_pill_coordinator = bool(self.cfg.get('show_pill_coordinator', True))
        self.show_bubble = bool(self.cfg.get("show_bubble", True))
        self.show_reset_total = bool(self.cfg.get("show_reset_total", False))
        self.opacity = float(self.cfg.get("opacity", 1.0))
        radius = int(self.cfg.get("blur_radius", BLUR_DEFAULT))
        if self.cfg.get("blur_profile") != 2:
            radius = {8: 18, 16: 36, 24: 64}.get(radius, radius)
        self.blur_radius = max(0, min(BLUR_MAX, radius))
        self.cfg.update(blur_radius=self.blur_radius, blur_profile=2)
        self._backdrop = None
        self._backdrop_xy = None
        self._sidebar_resize = None
        self._panel_alpha = self._surface_alpha
        self._comm_open = False
        self._comm_progress = 0.
        self._comm_slide = None
        self._comm_after = None
        self._anchor_target = False
        self._anchor_progress = 0.
        self._anchor_after = None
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
        self._expr_drag = None
        self._expr_preview = None
        self._expr_slide = None
        self._expr_target = None
        self._header_spins = {}
        self._header_spin_after = None
        self._press_origin = None
        self.hits = []
        self.panel_hits = {}
        self.panel_m = 0
        self._panel_controls = None
        self._panel_hot = set()
        self._fast_mode = None
        self._fast_pending = False
        self._fast_wave_after = None
        self._panel_tip_after = None
        self._panel_tip_button = None
        self._panel_tip_key = None
        self.coord_script = coordinator.find_script()
        self.coord_state = coordinator.State(installed=bool(self.coord_script))
        self.coord_hit = None
        self.coord_side = False
        self.coord_pending = False
        self._coord_applying = False
        self._coord_rules_status = None
        self._coord_saving_mode = None
        self._mode_slide = None
        self._mode_after = None
        self.coord_reading = False
        self.coord_dialog = None
        self._coord_folder_state = self.coord_state
        self._coord_notices = {}
        self._coord_after = None
        self._pill_base = None
        self._pill_frame = None
        self._pill_transition = None
        self._pill_action_hover = False
        self._collapse_hit = None
        self.reset_hit = None
        self.reset_panel = False
        self._reset_account = None
        self._panel_accounts = []
        self._claude_login_task = None
        self._provider_page = 0
        self.resets = []
        self.reset_count = "—"

        # ventanas en su propio hilo; sus eventos llegan por la cola
        self.uit = ui.UIThread([(lambda k, x, y: self.q.put(("pill", (k, x, y))), False),
                                (lambda k, x, y: self.q.put(("panel", (k, x, y))), False),
                                (None, True), (None, True)],
                               on_outside=lambda x, y: self.q.put(("outside", (x, y))),
                               on_coord=lambda data: self.q.put(("coord_notice", data)))
        self.pill, self.panel, self.tipw, self.panel_tipw = self.uit.windows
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

    @property
    def _surface_alpha(self):
        return 255 * self.opacity if self.style == 'win11' else 255

    # ------------------------------------------------------------------ datos
    def refresh(self, target=None, *, force=True):
        key = core.row_key(target) if target else None
        if self._refresh_jobs:
            if target and (key != self._active_refresh or not force):
                pending = self._retry_queue.get(key)
                self._retry_queue[key] = (target, force and (pending is None or pending[1]))
            return
        if target and force and time.monotonic() < self._retry_until.get(key, 0):
            return
        if target:
            self._retry_until[key] = time.monotonic()+10
            self.root.after(10100, self._refresh_detail)
        cfg = dict(self.cfg, accounts=[dict(a) for a in self.cfg.get('accounts', [])])
        self._refresh_jobs = 1
        self._active_refresh = key
        if self.panel_tipw.visible:
            self._show_panel_tip()

        def work():
            try:
                self.q.put(("rows", (key, core.collect(cfg, autodetect=True, target=target, force=force))))
            except Exception as e:
                print("error:", e, file=sys.stderr)
                self.q.put(("refresh_failed", None))

        threading.Thread(target=work, daemon=True).start()
        self._refresh_detail()

    def _next_retry(self):
        self._active_refresh = None
        while self._retry_queue and not self._refresh_jobs:
            key = next(iter(self._retry_queue))
            target, force = self._retry_queue.pop(key)
            self.refresh(target, force=force)

    def _accept_rows(self, key, rows):
        if key is not None:
            rows = [r for r in rows if core.row_key(r['account']) == key]
            if not rows:
                selected = next((r for r in self.rows if core.row_key(r['account']) == key), None)
                if selected:
                    rows = [{'account': selected['account'], 'data': {
                        win: core._empty(detail='La fuente dejó de estar disponible')
                        for win, _ in views.usage_windows(selected)}}]
        if key is None:
            try:
                self._ledger().add(rows)
            except Exception as e:
                print("historial:", e, file=sys.stderr)
        self._monitor.consume(rows, self.cfg.get('quota_alerts') or {},
                              self.tray.notify if self.tray else lambda *_: False)
        if key is None:
            self.rows = rows
            self.last_refresh = time.time()
            self._rows_loaded = True
        elif rows:
            self.rows = [rows[0] if core.row_key(r['account']) == key else r for r in self.rows]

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
                elif kind == "fast_saved":
                    self._fast_pending = False
                    if self.panel_open and not self.anim:
                        self.render_panel()
                    if val:
                        from tkinter import messagebox
                        messagebox.showerror('Fast Mode de Codex', val, parent=self.root)
                elif kind == "coord_state":
                    self.coord_reading = False
                    script, state, rules, checked = val
                    for old, new in checked:
                        if self._coord_notices.get(old.run.id) == old:
                            self._coord_notices[old.run.id] = new
                    if not self.coord_pending:
                        self._set_coord_state(script, state, rules)
                elif kind == "coord_notice":
                    self._receive_coord_notice(val)
                elif kind == "coord_saved":
                    position = self._mode_position()
                    attempted_mode = self._coord_saving_mode
                    self._coord_saving_mode = None
                    self.coord_pending = False
                    self._coord_applying = False
                    error, snapshot = val
                    if error:
                        from tkinter import messagebox
                        messagebox.showerror("Coordinador", error, parent=self.coord_dialog or self.root)
                    if snapshot:
                        self._set_coord_state(*snapshot)
                    if attempted_mode and attempted_mode != self.coord_state.mode:
                        self._start_mode_slide(position, self.coord_state.mode)
                    self._expr_target = None
                    follow = getattr(self, "_after_coord_save", None)
                    self._after_coord_save = None
                    if follow and not error:  # p. ej. elegir el perfil recién creado
                        self._save_coord(**{follow[0]: follow[1]})
                    if self.panel_open and not self.anim:
                        self.render_panel()
                elif kind == "rows":
                    self._refresh_jobs = 0
                    self._active_refresh = None
                    self._accept_rows(*val)
                    self.render_pill()
                    if self.panel_open and not self.anim:
                        self.render_panel()
                    try:
                        self.update_tray()
                    except Exception as e:
                        print("bandeja:", e, file=sys.stderr)
                    self._next_retry()
                elif kind == "refresh_failed":
                    self._refresh_jobs = 0
                    self._next_retry()
                    self._refresh_detail()
                    if self.panel_tipw.visible:
                        self._show_panel_tip()
        except queue.Empty:
            pass
        self.root.after(16, self.poll)

    def tick(self):
        if self.style == "win11":
            self.t = views.theme("win11")  # sigue el tema claro/oscuro de Windows
        if self.last_refresh is None or time.time() - self.last_refresh >= self.cfg.get("refresh_seconds", 60):
            self.refresh()
        else:
            for row in self.rows:
                self._monitor.present(row, time.time())
            self.render_pill()
            if self.panel_open and not self.anim:
                self.render_panel()
        self.root.after(30000, self.tick)

    def view_rows(self):
        rows = self.rows if self._rows_loaded else [
            {'account': a, 'data': {}} for a in self.cfg.get('accounts', []) if not a.get('hidden')]
        saved = self.cfg.get('claude_reset_grants') or {}
        result = []
        for row in rows:
            account = row['account']
            entries = saved.get(core.row_key(account)) if ui.kind_of(account) == 'claude' else None
            if entries is not None:
                row = dict(row, data=dict(row['data'], banked_resets={'entries': entries, 'count': views.reset_units(entries)}))
            result.append(row)
        return result

    def bar_rows(self):
        selected = self.cfg.get('visible_bar_accounts')
        if selected is None:
            hidden = set(self.cfg.get('hidden_bar_providers') or ())
            rows = [row for row in self.view_rows() if core.provider_id(row['account']) not in hidden]
        else:
            visible = set(selected)
            rows = [row for row in self.view_rows() if core.row_key(row['account']) in visible]
        return quota_monitor.ordered(rows, self.cfg)

    def _save_pill_preferences(self, **preferences):
        self.set_cfg(**preferences)
        self.hover = None
        self.hide_tip()
        self.render_pill()
        self.update_tray()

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
    def render_pill(self, *, anchor=None):
        rows = self.bar_rows()
        if self.show_reset_total:
            self.reset_count, _ = views.banked_resets(self.view_rows(), time.time())
        self._pill_theme = views.floating_pill_theme(self.t) if self.layout == 'horizontal' and not self.dock else self.t
        if self.pill_compact:
            self.hits = []
        elif self.layout == "horizontal":
            self._pill_base, self.hits = views.pill_h(rows, self._pill_theme, self.u, self.pill_height(), self.hover)
        else:
            self._pill_base, self.hits = views.pill_v(rows, self._pill_theme, self.u, self.hover)
        self._rebuild_pill(anchor=anchor)

    def _rebuild_pill(self, *, anchor=None):
        self._collapse_hit = self.coord_hit = self.reset_hit = self._coord_glow = None
        t = self._pill_theme
        if self.pill_compact:
            frame = views.compact_pill(self.bar_rows(), t, self.u, self._pill_action_hover)
        else:
            frame = self._pill_base
            boundaries = []
            edge = 0 if self.layout == 'horizontal' else 1
            has_section = bool(self.hits)
            if self.show_pill_coordinator:
                if has_section:
                    boundaries.append(frame.size[edge])
                frame, self.coord_hit, self._coord_glow = coord_views.attach_pill(
                    frame, t, self.u, self.coord_state, self.layout)
                has_section = True
            if self.show_reset_total:
                if has_section:
                    boundaries.append(frame.size[edge])
                frame, self.reset_hit = views.reset_badge(frame, t, self.u, self.layout, self.reset_count)
                has_section = True
            floating = self.layout == 'horizontal' and not self.dock
            if floating:
                if has_section:
                    boundaries.append(frame.width)
                frame, self._collapse_hit = views.collapse_pill_button(frame, t, self.u, self._pill_action_hover)
            if boundaries:
                views.pill_dividers(frame, t, self.layout, boundaries)
            if floating or (self.layout == 'horizontal' and self.style != 'win11'):
                frame = views.floating_pill_frame(frame, t)
            elif self.style != 'win11':
                surface = Image.new('RGBA', frame.size, t['panel_bg'])
                frame = views.with_backdrop(frame, surface, 0, t['panel_r'] * self.u)
        self._pill_frame = frame
        if anchor is not None:
            right, center_y = anchor
            sw, sh = self.screen()
            self.cfg['position'] = [max(0, min(right-frame.width, sw-frame.width)),
                                    max(0, min(center_y-frame.height//2, sh-frame.height))]
        self._present_pill(self._pill_frame)
        self._schedule_coord_frame()

    def _present_pill(self, img):
        if not self.show_bubble:
            self.pill.hide()
            return
        if self._pill_transition is not None:
            return
        if self.pill.dragging:
            frame = views.anchor_preview(img, self.t, self._anchor_progress, circular=self.pill_compact)
            self.pill.show(frame, self.pill.x, self.pill.y, self._surface_alpha)
            return
        x, y = self.pill_xy(*img.size)
        self.pill.show(img, x, y, self._surface_alpha)

    def hit_index(self, x, y):
        v = x if self.layout == "horizontal" else y
        for i, (a, b) in enumerate(self.hits):
            if a <= v < b:
                return i
        return None

    def _toggle_compact_pill(self):
        if self.dock or self.layout != 'horizontal' or self._pill_transition is not None:
            return
        self.hide_tip()
        self.close_panel(instant=True)
        right = self.pill.x + self.pill.w
        center_y = self.pill.y + self.pill.h//2
        if self.motion and self.pill.visible:
            self._pill_transition = (self._pill_frame, self.pill.x, self.pill.y)
        self.pill_compact = not self.pill_compact
        self.hover = None
        self._pill_action_hover = False
        self.cfg['pill_compact'] = self.pill_compact
        self.render_pill(anchor=(right, center_y))
        core.save_config(self.cfg)
        if self._pill_transition is not None:
            self._animate_pill_transition(self._pill_transition, time.monotonic())

    def _animate_pill_transition(self, transition, started):
        if self._pill_transition is not transition:
            return
        elapsed = (time.monotonic()-started)*1000
        if (elapsed >= PILL_MORPH_MS or self.dock or self.layout != 'horizontal' or
                self.pill.dragging or not self.show_bubble):
            self._pill_transition = None
            self._present_pill(self._pill_frame)
            return
        source, x0, y0 = transition
        target = self._pill_frame
        x1, y1 = self.pill_xy(*target.size)
        progress = ui.ease_out(elapsed/PILL_MORPH_MS)
        frame = views.pill_transition(source, target, self._pill_theme, progress)
        self.pill.show(frame, round(x0+(x1-x0)*progress), round(y0+(y1-y0)*progress), self._surface_alpha)
        self.root.after(16, self._animate_pill_transition, transition, started)

    def pill_event(self, kind, x, y):
        if kind == "dragstart":
            if self._pill_transition is not None:
                self._pill_transition = None
                self._present_pill(self._pill_frame)
            self.tb = winshell.taskbar() or self.tb
            self._clear_anchor_preview()
            self.hide_tip()
            self.close_panel(instant=True)
            return
        if self._pill_transition is not None and kind in ('click', 'move', 'leave'):
            return
        if kind == "dragmove":
            self._preview_anchor(self._over_taskbar(x, y))
            return
        if kind == "drop":
            self.dock = self._anchor_target
            if self.dock:
                self.pill_compact = False
            self._clear_anchor_preview()
            self.pill.drag_threshold = int((12 if self.dock else 5)*self.dpi)
            self.cfg.update(dock=self.dock, pill_compact=self.pill_compact)
            self.hover = None
            self._pill_action_hover = False
            if not self.dock:
                self.cfg["position"] = [x, y]
            core.save_config(self.cfg)
            self.render_pill()
            return
        if kind == "cancel" and (self._anchor_target or self._anchor_progress):
            self._clear_anchor_preview()
            self.render_pill()
            return
        if kind == "click":
            if self.pill_compact or self._hit_rect(self._collapse_hit, x, y):
                self._toggle_compact_pill()
            elif self._hit_rect(self.reset_hit, x, y):
                self._toggle_resets()
            elif self._hit_rect(self.coord_hit, x, y):
                if self.panel_open and self.coord_side and not self.reset_panel:
                    self.close_panel()
                else:
                    self._toggle_coord()
            else:
                i = self.hit_index(x, y)
                rows = self.bar_rows()
                if i is not None and i < len(rows) and views.row_error(rows[i]):
                    self._open_diagnosis(rows[i]['account'])
                    return
                if not self.panel_open:
                    self.reset_panel = False
                self.toggle_panel()
            return
        if kind == "rup":
            self.hide_tip()
            self.show_menu()
            return
        if kind == "leave":
            if self.pill.dragging:
                return
            if self.hover is not None or self._pill_action_hover:
                self.hover = None
                self._pill_action_hover = False
                self.render_pill()
            self.hide_tip()
            return
        if kind == "move" and not self.pill.dragging:
            over_action = self.pill_compact or self._hit_rect(self._collapse_hit, x, y)
            i = None if over_action else self.hit_index(x, y)
            if (i, over_action) != (self.hover, self._pill_action_hover):
                self.hover = i
                self._pill_action_hover = over_action
                self.render_pill()
                if self.panel_open or (i is None and not over_action):
                    self.hide_tip()
                elif over_action:
                    self.show_pill_action_tip()
                else:
                    self.show_tip(i)

    def _over_taskbar(self, x, y):
        return bool(self.tb and self.tb['edge'] in ('top', 'bottom') and
                    self._hit_rect(self.tb['rect'], x, y))

    def _clear_anchor_preview(self):
        if self._anchor_after is not None:
            self.root.after_cancel(self._anchor_after)
            self._anchor_after = None
        if self._anchor_target:
            self.hide_tip()
        self._anchor_target = False
        self._anchor_progress = 0.

    def _preview_anchor(self, enabled):
        if enabled == self._anchor_target:
            return
        if self._anchor_after is not None:
            self.root.after_cancel(self._anchor_after)
        self._anchor_target = enabled
        if enabled:
            img, margin = views.button_tip('Anclar', self.t, self.u)
            _, top, _, bottom = self.tb['rect']
            x = min(self.screen()[0]-img.width, max(0, self.tb['tray_left']-img.width-8*self.dpi))
            y = top-img.height+margin-4*self.dpi if self.tb['edge'] == 'bottom' else bottom+4*self.dpi-margin
            self.tipw.show(img, x, y, 255)
        else:
            self.hide_tip()
        start, end, when = self._anchor_progress, float(enabled), time.monotonic()

        def step():
            self._anchor_after = None
            if not self.pill.dragging:
                return
            progress = min(1., (time.monotonic()-when)/.15) if self.motion else 1.
            self._anchor_progress = start+(end-start)*ui.ease_out(progress)
            self._present_pill(self._pill_frame)
            if progress < 1:
                self._anchor_after = self.root.after(16, step)

        step()

    @staticmethod
    def _hit_rect(bounds, x, y):
        if bounds is None:
            return False
        left, top, right, bottom = bounds
        return left <= x < right and top <= y < bottom

    # ------------------------------------------------------------------ coordinador
    def _coord_tick(self):
        if not self.coord_reading and not self.coord_pending:
            self.coord_reading = True
            folders = tuple(self.cfg.get("coord_folders", ()))
            live = tuple(event for event in self._coord_notices.values() if event.run.status == 'running')

            def read():
                snapshot = self._coord_snapshot(coordinator.find_script(), folders)
                self.q.put(("coord_state", (*snapshot, [(event, coordinator.check_notice(event)) for event in live])))

            threading.Thread(target=read, daemon=True).start()
        self.root.after(900, self._coord_tick)

    @staticmethod
    def _coord_snapshot(script, folders):
        state = coordinator.read_state(script, folders)
        return script, state, coord_install.rules_status(state.mode)

    def _set_coord_state(self, script, state, rules):
        changed = rules != self._coord_rules_status
        self._coord_rules_status = rules
        self.coord_script = script
        self._coord_folder_state = state
        self._show_coord_state()
        if changed and self.panel_open and self.coord_side and not self.reset_panel and not self.anim:
            self.render_panel()

    def _receive_coord_notice(self, payload):
        notice = coordinator.decode_notice(payload)
        if not notice:
            return
        previous = self._coord_notices.get(notice.run.id)
        if previous and previous.time > notice.time:
            return
        if not previous or previous.run.status != notice.run.status:
            # una corrida arrancó o terminó: foto de los límites justo ahora (para medir su consumo)
            if not self._refresh_jobs:
                self.refresh()
        self._coord_notices[notice.run.id] = notice
        if len(self._coord_notices) > 64:
            oldest = min(self._coord_notices.values(), key=lambda item: (item.run.status == 'running', item.time))
            self._coord_notices.pop(oldest.run.id)
        self._show_coord_state()

    def _show_coord_state(self):
        state = coordinator.merge_notices(self._coord_folder_state, self._coord_notices.values())
        if state != self.coord_state:
            old = self.coord_state
            self.coord_state = state
            if (old.pair, bool(old.active), old.mode, old.installed, old.error) != (
                    state.pair, bool(state.active), state.mode, state.installed, state.error):
                self._rebuild_pill()
            if self.panel_open and self.coord_side and not self.reset_panel and not self.anim:
                self.render_panel()

    def _schedule_coord_frame(self):
        if self._coord_after is None and self._coord_glow and self.motion and self.show_bubble:
            self._coord_after = self.root.after(33, self._coord_frame)

    def _coord_frame(self):
        self._coord_after = None
        if self._coord_glow and self.motion and self.show_bubble and not self.pill.dragging:
            image = coord_views.activity_frame(self._pill_frame, self.coord_hit, self._coord_glow,
                                                time.monotonic()/1.45)
            self._present_pill(image)
            self._schedule_coord_frame()

    def _toggle_coord(self):
        if self._sidebar_resize is not None:
            return
        self._diagnosis_key = None
        if not self.panel_open or self.reset_panel:
            if self.panel_open:
                self.close_panel(instant=True)
            self.coord_side = True
            self.reset_panel = False
            self.open_panel()
            return
        source = self._panel_controls.normal
        old_x, old_y = self.panel.x, self.panel.y
        self._cancel_anim()
        self._hide_panel_tip()
        self.hover_btn = self.press_btn = self._press_origin = None
        self.press_amount = 0
        self._expr_drag = self._expr_preview = None
        self.coord_side = not self.coord_side
        if not self.motion:
            self.render_panel()
            return
        token = self._sidebar_resize = object()
        new_x, new_y = self.render_panel(present=False, sidebar_target=True)
        target = self._panel_controls.normal
        expanded = target if self.coord_side else source
        margin = self.panel_m
        radius = self.t['panel_r'] * self.panel_u
        bottom_aligned = not self.pill.visible or self.layout == 'vertical' or self.pill.y > self.screen()[1]/2
        started = time.monotonic()

        def step():
            if self._sidebar_resize is not token:
                return
            progress = min(1., (time.monotonic()-started)*1000/SIDEBAR_MS)
            if progress >= 1:
                self._sidebar_resize = None
                self.render_panel()
                return
            phase = ui.ease_out(progress)
            width = round(source.width+(target.width-source.width)*phase)
            height = round(source.height+(target.height-source.height)*phase)
            frame = views.reveal_panel_left(expanded, width, height, margin, radius, bottom_aligned)
            self.panel.show(frame, round(old_x+(new_x-old_x)*phase), round(old_y+(new_y-old_y)*phase), self._panel_alpha)
            self.root.after(16, step)

        step()

    def _toggle_resets(self, account=None):
        if self.panel_open and self.reset_panel and self._reset_account == account:
            self.close_panel()
            return
        if self.panel_open:
            self.close_panel(instant=True)
        self.reset_panel = True
        self._reset_account = account
        self.open_panel()

    def _claude_reset_account(self):
        return self._reset_account is not None and ui.kind_of(self._reset_account) == 'claude'

    def _edit_claude_resets(self):
        from tkinter import messagebox

        if not self._claude_reset_account() or self.coord_dialog:
            return
        key = core.row_key(self._reset_account)
        entries = list((self.cfg.get('claude_reset_grants') or {}).get(key, ()))
        win = self.coord_dialog = tk.Toplevel(self.root)
        win.title('Resets de Claude · Registro manual')
        win.attributes('-topmost', True)
        body = ttk.Frame(win, padding=16)
        body.pack(fill='both', expand=True)
        listing = ttk.Treeview(body, columns=('type', 'quantity', 'date'), show='headings', height=5,
                               selectmode='browse')
        listing.grid(row=0, column=0, columnspan=4, sticky='ew', pady=(0, 12))
        for field, label, width in (('type', 'Tipo', 120), ('quantity', 'Cantidad', 70), ('date', 'Vencimiento local', 145)):
            listing.heading(field, text=label)
            listing.column(field, width=width)
        kind = ttk.Combobox(body, state='readonly', values=('5 horas', 'Semanal', 'Fable', 'Completo', 'Otro'), width=14)
        kind.current(0)
        quantity = ttk.Spinbox(body, from_=1, to=99, width=5)
        quantity.set('1')
        expires = ttk.Entry(body, width=21)
        for column, widget, label in ((0, kind, 'Tipo'), (1, quantity, 'Cantidad'),
                                       (2, expires, 'Fecha opcional (AAAA-MM-DD HH:MM)')):
            ttk.Label(body, text=label).grid(row=1, column=column, sticky='w', padx=4)
            widget.grid(row=2, column=column, sticky='w', padx=4, pady=(2, 8))

        def draw():
            listing.delete(*listing.get_children())
            for index, item in enumerate(entries):
                stamp = item['expires_at']
                date = dt.datetime.fromtimestamp(stamp).strftime('%d/%m/%Y %H:%M') if stamp is not None else 'Sin fecha informada'
                listing.insert('', 'end', iid=str(index), values=(item['type'], item.get('quantity', 1), date))

        def add():
            try:
                count = int(quantity.get())
                if not 1 <= count <= 99:
                    raise ValueError
                date = expires.get().strip()
                stamp = dt.datetime.strptime(date, '%Y-%m-%d %H:%M').timestamp() if date else None
            except (ValueError, OverflowError, OSError):
                messagebox.showerror('Resets de Claude', 'Ingresá una cantidad de 1 a 99 y una fecha válida o vacía.',
                                     parent=win)
                return
            entries.append({'type': kind.get(), 'quantity': count, 'expires_at': stamp,
                            'expiration_known': stamp is not None})
            draw()

        def remove():
            selected = listing.selection()
            if selected:
                del entries[int(selected[0])]
                draw()

        def close():
            self.coord_dialog = None
            win.destroy()

        def save():
            saved = dict(self.cfg.get('claude_reset_grants') or {})
            saved[key] = entries
            self.set_cfg(claude_reset_grants=saved)
            close()
            self.render_pill()
            self.render_panel()

        ttk.Button(body, text='Agregar', command=add).grid(row=2, column=3)
        ttk.Button(body, text='Quitar seleccionado', command=remove).grid(row=3, column=0, columnspan=2, sticky='w')
        ttk.Button(body, text='Guardar saldo', command=save).grid(row=3, column=2, columnspan=2, sticky='e')
        win.protocol('WM_DELETE_WINDOW', close)
        win.bind('<Escape>', lambda _: close())
        draw()

    def _save_coord(self, *, mode=None, roles=None, profile=None, expression=None, new_profile=None):
        if not self.coord_script or self.coord_pending:
            return
        position = self._mode_position()
        self._coord_saving_mode = mode
        self.coord_pending = True
        if mode:
            self._start_mode_slide(position, mode)
        if self.panel_open and not self.anim:
            self.render_panel()
        script = self.coord_script
        folders = tuple(self.cfg.get("coord_folders", ()))

        def save():
            error = None
            try:
                coordinator.change(script, mode=mode, roles=roles, profile=profile, expression=expression,
                                   new_profile=new_profile)
            except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
                error = ("No se pudo guardar el cambio. Revisá la instalación de la skill "
                         "y su configuración global.")
            self.q.put(("coord_saved", (error, self._coord_snapshot(script, folders))))

        threading.Thread(target=save, daemon=True).start()

    def _apply_coord_rules(self):
        if self.coord_pending or not self._coord_rules_status or not self._coord_rules_status[0]:
            return
        self._coord_applying = self.coord_pending = True
        self.render_panel()
        mode = self.coord_state.mode
        folders = tuple(self.cfg.get('coord_folders', ()))

        def apply():
            error = None
            try:
                coord_install.apply_rules(mode)
            except (OSError, ValueError) as exc:
                error = f'No se pudieron aplicar las reglas del Coordinador.\n{exc}'
            snapshot = self._coord_snapshot(coordinator.find_script(), folders)
            self.q.put(('coord_saved', (error, snapshot)))

        threading.Thread(target=apply, daemon=True).start()

    EXPR_SLIDE_SECONDS = 0.24

    def _expr_position(self):
        """Posición (1..5, con decimales) de la perilla de expresividad: animada hacia el destino."""
        if self._expr_preview is not None:
            return self._expr_preview
        slide, target = self._expr_slide, self._expr_target
        if slide is None:
            return float(target if target is not None else self.coord_state.expressiveness)
        start, end, started = slide
        k = min(1.0, (time.monotonic() - started) / self.EXPR_SLIDE_SECONDS)
        return start + (end - start) * ui.ease_out(k)

    def _set_expressiveness(self, level):
        start = self._expr_position()
        self._expr_preview = None
        if level == self.coord_state.expressiveness:
            self._expr_slide = None
            self._paint_panel_controls()
            return
        self._expr_target = level                    # se ve al instante, aunque se esté guardando
        self._expr_slide = (start, float(level), time.monotonic()) if self.motion else None
        self._save_coord(expression=(level, None))
        self._expr_frame()

    def _expr_frame(self):
        if not self.panel_open:
            self._expr_slide = None
            return
        if not self.anim:
            self._paint_panel_controls()
        slide = self._expr_slide
        if slide and time.monotonic() - slide[2] < self.EXPR_SLIDE_SECONDS:
            self.root.after(16, self._expr_frame)
        else:
            self._expr_slide = None
            if not self.anim:
                self._paint_panel_controls()

    def _expression_event(self, kind, x, button):
        if kind == 'down' and button and button.startswith('coord:expr:'):
            box, _ = self._panel_controls.buttons[coord_views.EXPRESSION]
            self._expr_drag = (x, box[0]+7*self.panel_u, box[2]-7*self.panel_u)
            self._press_origin = None
            self._hide_panel_tip()
            return True
        if self._expr_drag is None:
            return False
        initial, left, right = self._expr_drag
        position = 1+4*min(1., max(0., (x-left)/(right-left)))
        if kind == 'move':
            if self._expr_preview is not None or abs(x-initial) >= 3*self.dpi:
                self._expr_preview = position
                self._paint_panel_controls()
        elif kind == 'up':
            self._expr_drag = None
            self._set_expressiveness(int(position+.5))
        elif kind == 'cancel':
            self._expr_drag = self._expr_preview = None
            self._paint_panel_controls()
        return True

    def _mode_position(self):
        if self._mode_slide is None:
            return coord_views.MODE_ORDER.index(self._coord_saving_mode or self.coord_state.mode)
        start, end, started = self._mode_slide
        progress = min(1, (time.monotonic()-started)/MODE_SLIDE_SECONDS)
        return start + (end-start)*ui.ease_out(progress)

    def _start_mode_slide(self, start, mode):
        end = coord_views.MODE_ORDER.index(mode)
        if self._mode_after is not None:
            self.root.after_cancel(self._mode_after)
            self._mode_after = None
        self._mode_slide = (start, end, time.monotonic()) if self.motion and start != end else None
        if self._mode_slide and self.panel_open and self.coord_side and not self.reset_panel:
            self._mode_after = self.root.after(16, self._mode_frame)

    def _mode_frame(self):
        self._mode_after = None
        if not self._mode_slide:
            return
        _, _, started = self._mode_slide
        position = self._mode_position()
        if time.monotonic()-started >= MODE_SLIDE_SECONDS:
            self._mode_slide = None
        controls = self._panel_controls
        if not self.panel_open or not controls or coord_views.MODE_STRIP not in controls.buttons:
            return
        pos, tile = coord_views.draw_mode_patch(controls, position)
        self.panel.patch_image(pos, tile)
        if not self.anim:
            self.panel.update(alpha=self._panel_alpha)
        if self._mode_slide:
            self._mode_after = self.root.after(16, self._mode_frame)

    def _ledger(self):
        if getattr(self, "_usage_ledger", None) is None:
            self._usage_ledger = usage_ledger.Ledger()
        return self._usage_ledger

    def _task_consumption(self, task):
        """(texto del pensador, texto del ejecutor, {corrida: '5h · sem'}) estimados con el historial."""
        ledger = self._ledger()
        per_run = {}
        for run in task.attempts:
            start, end = run.started or run.created, run.ended if run.status != 'running' else None
            items = ledger.consumption(run.agent, start, end)
            per_run[run.id] = ("%s · %s" % (usage_ledger.summary(items, "5h"), usage_ledger.summary(items, "w"))
                               if items else "sin datos")

        def window(agent, role):
            # una sola resta sobre toda la ventana del rol: corridas seguidas no se cuentan dos veces
            runs = [run for run in task.attempts if run.role == role and run.agent == agent]
            starts = [run.started or run.created for run in runs if run.started or run.created]
            if not starts:
                return []
            ends = [run.ended for run in runs if run.ended]
            running = any(run.status == 'running' for run in runs)
            return ledger.consumption(agent, min(starts), None if running or not ends else max(ends))

        thinker = next((run.agent for run in task.attempts if run.role == 'consult'), self.coord_state.thinker)
        executors = list(dict.fromkeys(run.agent for run in task.attempts if run.role == 'execute'))
        if any(run.role == 'consult' for run in task.attempts):
            think_items = window(thinker, 'consult')
        else:                                   # el pensador no corrió por el coordinador: toda la tarea
            starts = [run.started or run.created for run in task.attempts if run.started or run.created]
            ends = [run.ended for run in task.attempts if run.ended]
            running = any(run.status == 'running' for run in task.attempts)
            think_items = ledger.consumption(thinker, min(starts), None if running or not ends else max(ends))                 if starts else []

        def describe(item):
            text = "%s: 5 h %s · semana %s" % (item["nombre"], usage_ledger.fmt(item["5h"]), usage_ledger.fmt(item["w"]))
            return text + (" (%s)" % item["nota"] if item["nota"] else "")
        none = "sin datos (no había fotos del uso en ese momento)"
        think = "; ".join(describe(i) for i in think_items) or none
        exe = "; ".join("%s · %s" % (coordinator.AGENTS.get(agent, agent),
                                     "; ".join(describe(i) for i in window(agent, 'execute')) or none)
                        for agent in executors) or "no hubo ejecuciones"
        return "%s · %s" % (coordinator.AGENTS.get(thinker, thinker), think), exe, per_run

    def _show_coord_task(self, task_id):
        task = next((item for item in self.coord_state.tasks if item.id == task_id), None)
        if task is None:
            return
        if self.coord_dialog:
            self.coord_dialog.lift()
            return
        win = self.coord_dialog = tk.Toplevel(self.root)
        win.title("Coordinador · Detalle de tarea")
        win.resizable(True, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        runs = {run.id: run for run in task.attempts}
        latest = task.attempts[0]
        title = task.title or coord_chat.topic_title(fallback=latest.project)

        def field(label, value, row):
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=(9, 1))
            contents = tk.StringVar(win, value=value)
            entry = ttk.Entry(body, width=65, textvariable=contents, state="readonly")
            entry.grid(row=row+1, column=0, sticky="ew")
            return contents

        title_field = field("Título", title, 0)
        project = field("Proyecto de la ejecución seleccionada", "", 2)
        list_frame = ttk.Frame(body)
        list_frame.grid(row=4, column=0, sticky="ew", pady=(10, 2))
        think_text, exec_text, per_run = self._task_consumption(task)
        table = ttk.Treeview(list_frame, columns=('agent', 'role', 'status', 'usage', 'id'), show='headings',
                             selectmode='browse', height=min(4, len(runs)))
        table.pack(side="left", fill="x", expand=True)
        for name, label, width in (('agent', 'Agente', 104), ('role', 'Rol', 58),
                                   ('status', 'Estado', 92), ('usage', 'Consumo 5 h · sem', 116),
                                   ('id', 'Corrida', 112)):
            table.heading(name, text=label)
            table.column(name, width=width)
        if len(runs) > 4:
            scroll = ttk.Scrollbar(list_frame, orient="vertical", command=table.yview)
            table.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
        for run in runs.values():
            table.insert('', 'end', iid=run.id, values=(coordinator.AGENTS[run.agent],
                         'Piensa' if run.role == 'consult' else 'Ejecuta', coordinator.STATES[run.status],
                         per_run.get(run.id, 'sin datos'), run.id))
        table.selection_set(latest.id)
        table.focus(latest.id)
        usage = ttk.LabelFrame(body, text="Consumo de la tarea (aproximado)", padding=8)
        usage.grid(row=11, column=0, sticky="ew", pady=(12, 0))
        ttk.Label(usage, text="Pensador · " + think_text, wraplength=470, justify="left").pack(anchor="w")
        ttk.Label(usage, text="Ejecutor · " + exec_text, wraplength=470, justify="left").pack(anchor="w", pady=(4, 0))
        ttk.Label(usage, foreground="#777", wraplength=470, justify="left", text=(
            "Es la diferencia del % de cada cuenta entre el inicio y el fin: resolución de 1 % "
            "(Codex informa enteros) e incluye cualquier otro uso en paralelo de la misma cuenta. "
            "Si la ventana se reinició en el medio, no se puede calcular.")).pack(anchor="w", pady=(6, 0))
        origin = field("Chat de origen", "", 5)
        session = field("Chat de destino", "", 7)
        shortcuts = ttk.Frame(body)
        shortcuts.grid(row=9, column=0, sticky="w", pady=(12, 0))
        actions = ttk.Frame(body)
        actions.grid(row=10, column=0, sticky="w", pady=(6, 0))
        feedback = tk.StringVar(win)
        ttk.Label(body, textvariable=feedback, wraplength=460, justify="left").grid(
            row=11, column=0, sticky="w", pady=(7, 0))

        def selected():
            items = table.selection()
            return runs[items[0]] if items else latest

        def copy(value):
            win.clipboard_clear()
            win.clipboard_append(value)
            feedback.set("Copiado")

        def open_codex(link):
            try:
                os.startfile(link)
            except OSError:
                feedback.set("No se pudo abrir Codex. Usá el comando para retomar desde la terminal.")

        destinations = {}
        for run in sorted(task.attempts, key=lambda item: item.role != 'consult'):
            if run.chat.cwd and coord_chat.resume_argv(run.agent, run.chat):
                destinations.setdefault(run.agent, run)

        def open_in_cli(agent):
            run = selected()
            if run.agent != agent or not run.chat.cwd or not coord_chat.resume_argv(agent, run.chat):
                run = destinations[agent]
            try:
                from .live import codex_exe
                coord_chat.open_cli(agent, run.chat, fallback=codex_exe if agent == 'codex' else None)
                feedback.set(f"Terminal abierta · {coordinator.AGENTS[agent]}")
            except (OSError, ValueError) as exc:
                feedback.set(str(exc))

        for agent in destinations:
            ttk.Button(shortcuts, text=f"Abrir {coordinator.AGENTS[agent]} CLI",
                       command=lambda agent=agent: open_in_cli(agent)).pack(side="left", padx=(0, 6))

        copy_title = ttk.Button(actions, text="Copiar título", command=lambda: copy(title_field.get()))
        copy_title.pack(side="left", padx=(0, 6))
        copy_command = ttk.Button(actions, text="Copiar comando para retomar")
        copy_command.pack(side="left", padx=(0, 6))
        ide_button = ttk.Button(actions)
        ide_button.pack(side="left", padx=(0, 6))
        origin_button = ttk.Button(body, text="Copiar enlace de origen")
        origin_button.grid(row=12, column=0, sticky="w", pady=(6, 0))

        def show_attempt(_event=None):
            run = selected()
            chat = run.chat
            project.set(chat.cwd or run.project)
            origin.set(chat.origin or "Sin ID informado")
            session.set(chat.session or "Sin ID informado")
            command = coord_chat.resume_command(run.agent, chat)
            copy_command.configure(command=lambda: copy(command), state="normal" if command else "disabled")
            link = coord_chat.uri(run.agent, chat.session)
            if link and run.agent == 'codex':
                ide_button.configure(text="Abrir en Codex", command=lambda: open_codex(link))
                ide_button.pack(side="left")
            elif link and run.agent == 'claude':
                ide_button.configure(text="Copiar enlace de VS Code", command=lambda: copy(link))
                ide_button.pack(side="left")
            else:
                ide_button.pack_forget()
            origin_link = coord_chat.uri(chat.origin_agent, chat.origin)
            origin_button.configure(command=lambda: copy(origin_link))
            if origin_link:
                origin_button.grid()
            else:
                origin_button.grid_remove()
            if run.agent == 'claude' and link:
                feedback.set('Para usar el enlace de VS Code, abrí primero el proyecto de la tarea.')
            elif run.agent == 'antigravity' and not chat.session:
                feedback.set(f'Vinculá el chat de Antigravity con coord chat {run.id} --sesion ID.')
            else:
                feedback.set('')

        table.bind('<<TreeviewSelect>>', show_attempt)
        show_attempt()

        def dismiss():
            self.coord_dialog = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", dismiss)
        win.bind("<Escape>", lambda _event: dismiss())
        win.attributes("-topmost", True)
        win.lift()

    def _coord_profile(self, role, agent):
        if self.coord_dialog:
            self.coord_dialog.lift()
            return
        if not self.coord_script or self.coord_pending:
            return
        win = self.coord_dialog = tk.Toplevel(self.root)
        role_label = "Piensa" if role == "think" else "Ejecuta"
        win.title(f"{role_label} · {coordinator.AGENTS[agent]}")
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        default = "Predeterminado del agente"
        profile = self.coord_state.profile(agent)
        catalog = coord_models.catalog_for(agent)
        labels = coord_models.EFFORT_LABELS
        by_label = {label: value for value, label in labels.items()}
        model = tk.StringVar(win, value=profile.model or default)
        effort = tk.StringVar(win, value=labels.get(profile.effort, default))
        status = tk.StringVar(win)
        ttk.Label(body, text="Modelo").grid(row=0, column=0, sticky="w", pady=4)
        model_box = ttk.Combobox(body, textvariable=model, values=(default, *catalog), width=32)
        model_box.grid(row=0, column=1, sticky="ew", padx=(12, 0))
        ttk.Label(body, text="Razonamiento").grid(row=1, column=0, sticky="w", pady=4)
        effort_box = ttk.Combobox(body, textvariable=effort, state="readonly")
        effort_box.grid(row=1, column=1, sticky="ew", padx=(12, 0))
        help_text = {
            "antigravity": "Elegí estas preferencias en el selector de Antigravity antes de enviar el encargo.",
            "gemini-cli": "El modelo se aplica a futuras tareas. El razonamiento se ajusta desde Gemini CLI.",
        }.get(agent, "Se aplica a las próximas tareas del Coordinador. Podés escribir el ID de otro modelo.")
        ttk.Label(body, text=help_text, wraplength=360, justify="left").grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(10, 4))
        ttk.Label(body, textvariable=status, wraplength=360).grid(row=3, column=0, columnspan=2, sticky="w")

        def current_model():
            value = model.get().strip()
            return "" if value == default else value

        def refresh_efforts(*_):
            picked = current_model()
            levels = coord_models.levels_for(agent, picked, catalog)
            if picked == profile.model and profile.effort and profile.effort not in levels:
                levels = (*levels, profile.effort)
            choices = (default, *(labels[level] for level in levels))
            effort_box.configure(values=choices, state="readonly" if levels else "disabled")
            if effort.get() not in choices:
                effort.set(default)

        def dismiss():
            self.coord_dialog = None
            win.destroy()

        def save():
            picked = current_model()
            if not coord_models.valid_model(picked):
                status.set("Ingresá un ID de modelo válido o elegí el predeterminado.")
                return
            level = by_label.get(effort.get(), "")
            if coord_models.Profile(picked, level) != profile:
                self._save_coord(profile=(agent, picked, level))
            dismiss()

        model.trace_add("write", refresh_efforts)
        refresh_efforts()
        ttk.Button(body, text="Cancelar", command=dismiss).grid(row=4, column=0, sticky="w", pady=(8, 0))
        ttk.Button(body, text="Guardar", command=save).grid(row=4, column=1, sticky="e", pady=(8, 0))
        win.protocol("WM_DELETE_WINDOW", dismiss)
        win.bind("<Escape>", lambda _event: dismiss())
        win.attributes("-topmost", True)
        win.lift()

    def _coord_brief(self):
        """Elegir el perfil de pre-instrucciones del pensador, ver sus pautas y crear perfiles propios."""
        if self.coord_dialog:
            self.coord_dialog.lift()
            return
        if not self.coord_script or self.coord_pending:
            return
        state = self.coord_state
        win = self.coord_dialog = tk.Toplevel(self.root)
        win.title("Coordinador · Cómo escribe el pensador")
        win.resizable(False, False)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        labels = dict(state.brief_profiles)
        by_label = {label: key for key, label in state.brief_profiles}
        prof = tk.StringVar(win, value=labels.get(state.brief_profile, state.brief_profile))
        level = tk.IntVar(win, value=state.expressiveness)
        ttk.Label(body, text="Perfil").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Combobox(body, textvariable=prof, values=list(by_label), state="readonly", width=30).grid(
            row=0, column=1, sticky="ew", padx=(12, 0))
        ttk.Label(body, text="Expresividad").grid(row=1, column=0, sticky="w", pady=4)
        lv = ttk.Frame(body)
        lv.grid(row=1, column=1, sticky="ew", padx=(12, 0))
        level_name = tk.StringVar(win)
        ttk.Scale(lv, from_=1, to=5, orient="horizontal", length=220,
                  command=lambda v: level.set(int(round(float(v))))).pack(side="left")
        lv.winfo_children()[0].set(state.expressiveness)
        ttk.Label(lv, textvariable=level_name, width=12).pack(side="left", padx=(8, 0))
        task = tk.StringVar(win)
        ttk.Label(body, text="Probá con un pedido").grid(row=2, column=0, sticky="w", pady=(10, 2))
        ttk.Entry(body, textvariable=task, width=44).grid(row=2, column=1, sticky="ew", padx=(12, 0), pady=(10, 2))
        suggestion = tk.StringVar(win)
        ttk.Label(body, textvariable=suggestion, foreground="#2b7de9").grid(row=3, column=0, columnspan=2,
                                                                          sticky="w")
        preview = tk.Text(body, width=66, height=14, wrap="word", relief="flat", font=("Segoe UI", 9))
        preview.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(6, 0))

        def update(*_):
            cfg = {"brief_profile": by_label.get(prof.get(), state.brief_profile), "expressiveness": level.get(),
                   "profiles": self._custom_profiles()}
            level_name.set("%d · %s" % (level.get(), coord_expression.LEVELS[level.get()][0]))
            text = task.get().strip()
            if text:
                key, label, hits = coord_expression.suggest(text, cfg)
                why = ("por: " + ", ".join(hits)) if hits else "sin pistas claras"
                suggestion.set("Perfil sugerido para ese pedido: %s (%s)" % (label, why))
            else:
                suggestion.set("Escribí un pedido para ver qué perfil sugiere el sistema.")
            preview.configure(state="normal")
            preview.delete("1.0", "end")
            preview.insert("1.0", coord_expression.guide(cfg, task=text or None))
            preview.configure(state="disabled")

        prof.trace_add("write", update)
        level.trace_add("write", update)
        task.trace_add("write", update)
        update()
        # perfil propio
        new = ttk.LabelFrame(body, text="Nuevo perfil propio (opcional)", padding=8)
        new.grid(row=10, column=0, columnspan=2, sticky="ew", pady=(12, 0))
        new.columnconfigure(1, weight=1)
        key_var, label_var = tk.StringVar(win), tk.StringVar(win)
        ttk.Label(new, text="Id (a-z, 0-9)").grid(row=0, column=0, sticky="w")
        ttk.Entry(new, textvariable=key_var, width=16).grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Label(new, text="Nombre").grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Entry(new, textvariable=label_var, width=30).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(4, 0))
        ttk.Label(new, text="Instrucciones").grid(row=2, column=0, sticky="nw", pady=(4, 0))
        instr = tk.Text(new, width=50, height=5, wrap="word", font=("Segoe UI", 9))
        instr.grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=(4, 0))
        status = tk.StringVar(win)
        ttk.Label(body, textvariable=status, wraplength=440).grid(row=11, column=0, columnspan=2, sticky="w")

        def dismiss():
            self.coord_dialog = None
            win.destroy()

        def save():
            text = instr.get("1.0", "end").strip()
            key = key_var.get().strip().lower()
            if text or key:
                if not key or not text:
                    status.set("Para crear un perfil completá el id y las instrucciones.")
                    return
                self._save_coord(new_profile=(key, label_var.get().strip() or key, text))
                # después de crearlo, elegirlo (se aplica al terminar el guardado anterior)
                self._after_coord_save = ("expression", (level.get(), key))
            else:
                picked = by_label.get(prof.get(), state.brief_profile)
                if picked != state.brief_profile or level.get() != state.expressiveness:
                    self._save_coord(expression=(level.get(), picked))
            dismiss()

        ttk.Button(body, text="Cancelar", command=dismiss).grid(row=12, column=0, sticky="w", pady=(10, 0))
        ttk.Button(body, text="Guardar", command=save).grid(row=12, column=1, sticky="e", pady=(10, 0))
        win.protocol("WM_DELETE_WINDOW", dismiss)
        win.bind("<Escape>", lambda _event: dismiss())
        win.attributes("-topmost", True)
        win.lift()

    def _custom_profiles(self):
        try:
            import json as _json
            path = os.path.join(os.path.expanduser(os.environ.get("AGENT_COORD_HOME") or "~/.agent-coordinator"),
                                "config.json")
            with open(path, encoding="utf-8-sig") as fh:
                return (_json.load(fh) or {}).get("profiles") or {}
        except (OSError, ValueError):
            return {}

    def _coord_install(self):
        if self.coord_dialog:
            self.coord_dialog.lift()
        else:
            self._hide_panel_tip()
            self.coord_dialog = coord_install.InstallDialog(self)

    def _coord_form(self, title):
        if self.coord_dialog:
            self.coord_dialog.lift()
            return None
        self._hide_panel_tip()
        win = self.coord_dialog = tk.Toplevel(self.root)
        win.title(title)
        win.resizable(True, False)
        win.attributes('-topmost', True)
        body = ttk.Frame(win, padding=16)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)

        def dismiss():
            self.coord_dialog = None
            win.destroy()

        win.protocol('WM_DELETE_WINDOW', dismiss)
        win.bind('<Escape>', lambda _event: dismiss())
        return win, body, dismiss

    def _coord_roles(self):
        form = self._coord_form('Coordinador · Roles')
        if form is None:
            return
        win, body, dismiss = form
        names = {label: agent for agent, label in coordinator.AGENTS.items()}
        role_vars = []
        for row, (label, role) in enumerate((("Piensa", self.coord_state.thinker),
                                             ("Ejecuta", self.coord_state.executor))):
            value = tk.StringVar(win, value=coordinator.AGENTS[role])
            ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=4)
            ttk.Combobox(body, textvariable=value, values=list(names),
                         state='readonly', width=30).grid(row=row, column=1, sticky='ew', padx=(12, 0))
            role_vars.append(value)
        status = tk.StringVar(win)

        def save():
            roles = tuple(names[var.get()] for var in role_vars)
            if roles[0] == roles[1]:
                status.set('Elegí dos agentes distintos.')
                return
            if roles != (self.coord_state.thinker, self.coord_state.executor):
                self._save_coord(roles=roles)
            dismiss()

        def install_more():
            dismiss()
            self._coord_install()

        ttk.Label(body, textvariable=status).grid(row=2, column=0, columnspan=2, sticky='w')
        ttk.Button(body, text='Instalar skill en otros agentes…', command=install_more).grid(
            row=3, column=0, columnspan=2, sticky='w', pady=(4, 6))
        ttk.Button(body, text='Cancelar', command=dismiss).grid(row=4, column=0, sticky='w')
        ttk.Button(body, text='Guardar', command=save).grid(row=4, column=1, sticky='e')

    def _coord_folders(self):
        form = self._coord_form('Coordinador · Carpetas')
        if form is None:
            return
        win, body, dismiss = form
        archive = coordinator.archive_directory()
        destination = tk.StringVar(win, value=str(archive) if archive else '')
        ttk.Label(body, text='Carpeta de comunicación e informes', font=('Segoe UI', 10, 'bold')).grid(
            row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(body, text='Las nuevas tareas guardan aquí los planes, mensajes e informes, agrupados por proyecto.',
                  wraplength=420).grid(row=1, column=0, columnspan=2, sticky='w', pady=(4, 6))
        shown = tk.StringVar(win, value=destination.get() or 'Carpeta .coord de cada proyecto')
        ttk.Entry(body, textvariable=shown, state='readonly', width=58).grid(
            row=2, column=0, columnspan=2, sticky='ew')

        def choose():
            selected = filedialog.askdirectory(parent=win, title='Elegí la carpeta de comunicación e informes')
            if selected:
                destination.set(str(Path(selected)))
                shown.set(destination.get())

        def use_project():
            destination.set('')
            shown.set('Carpeta .coord de cada proyecto')

        ttk.Button(body, text='Elegir carpeta…', command=choose).grid(row=3, column=0, sticky='w', pady=6)
        ttk.Button(body, text='Usar carpeta del proyecto', command=use_project).grid(row=3, column=1, sticky='w')
        ttk.Label(body, text='Historial de proyectos', font=('Segoe UI', 10, 'bold')).grid(
            row=4, column=0, columnspan=2, sticky='w', pady=(12, 4))
        ttk.Label(body, text='Agregá proyectos con historial en sus carpetas .coord para incluirlos en Comunicación.',
                  wraplength=420).grid(row=5, column=0, columnspan=2, sticky='w', pady=(0, 6))
        folders = tk.Listbox(body, width=58, height=5, exportselection=False)
        folders.grid(row=6, column=0, columnspan=2, sticky='ew')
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

        status = tk.StringVar(win)

        def save():
            if self.coord_pending:
                status.set('Esperá a que termine el cambio en curso.')
                return
            try:
                if destination.get() != (str(archive) if archive else ''):
                    if destination.get():
                        coord_install.enable_archive_support()
                    coordinator.save_archive(destination.get())
            except (OSError, ValueError) as error:
                status.set(str(error))
                return
            self.set_cfg(coord_folders=list(folders.get(0, "end")))
            dismiss()

        ttk.Button(body, text='Agregar proyecto…', command=add).grid(row=7, column=0, sticky='w', pady=6)
        ttk.Button(body, text='Quitar seleccionado', command=remove).grid(row=7, column=1, sticky='w', pady=6)
        ttk.Label(body, textvariable=status, wraplength=420).grid(row=8, column=0, columnspan=2, sticky='w')
        ttk.Button(body, text='Cancelar', command=dismiss).grid(row=9, column=0, sticky='w', pady=(8, 0))
        ttk.Button(body, text='Guardar', command=save).grid(row=9, column=1, sticky='e', pady=(8, 0))

    # ------------------------------------------------------------------ tooltip
    def show_pill_action_tip(self):
        label = 'Expandir control' if self.pill_compact else 'Contraer control'
        img, margin = views.button_tip(label, self.t, self.u)
        sw, sh = self.screen()
        center = self.pill.w/2 if self.pill_compact else (self._collapse_hit[0]+self._collapse_hit[2])/2
        x = max(-margin, min(self.pill.x+center-img.width/2, sw-img.width+margin))
        gap = 6*self.dpi-margin
        y = self.pill.y-img.height-gap if self.pill.y > sh/2 else self.pill.y+self.pill.h+gap
        self.tipw.show(img, x, y, 255)

    def show_tip(self, i):
        rows = self.bar_rows()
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

    def _panel_button_label(self, button):
        if button == 'claude_resets:usage':
            return 'Abrir Configuración → Uso de Claude'
        if button == 'claude_resets:edit':
            return 'Registrar los resets que figuran en Claude'
        if button and button.startswith('diagnosis:'):
            return 'Ver diagnóstico, avisos e historial de la cuenta'
        if button == "close":
            return "Cerrar resets otorgados" if self.reset_panel else "Cerrar panel de límites"
        if button == "back":
            return "Volver al panel de límites"
        if button and button.startswith('claude:'):
            return views.CLAUDE_ACTIONS[button.split(':')[1]][1]
        if button == 'page:prev':
            return 'Proveedores anteriores'
        if button == 'page:next':
            return 'Proveedores siguientes'
        if button and button.startswith("resets:"):
            account = self._panel_accounts[int(button.removeprefix("resets:"))]
            return "Ver resets otorgados · " + account.get("name", "Codex")
        if button == "refresh":
            return "Actualizando límites…" if self._refresh_jobs else "Actualizar límites"
        if button == views.FAST_TOGGLE:
            if self._fast_pending:
                return 'Modo Fast · Guardando…'
            if self._fast_mode is None:
                return 'Modo Fast · No se pudo leer la configuración de Codex'
            action = 'desactivar' if self._fast_mode else 'activar'
            return f'Modo Fast · 2×–2,5× de cuota según el modelo · Clic para {action}'
        if button == "settings":
            return "Configurar cuentas"
        if button == "coord:panel":
            return "Plegar Coordinador" if self.coord_side else "Abrir lateral del Coordinador"
        if button == coord_views.APPLY:
            if self.coord_pending:
                return 'Guardando configuración del Coordinador…'
            if self._coord_rules_status is None:
                return 'Estado de la skill no disponible'
            agents = self._coord_rules_status[0]
            if not agents:
                return 'No se detectaron agentes compatibles'
            names = ', '.join(coordinator.AGENTS[agent] for agent in agents)
            mode = coordinator.MODES[self.coord_state.mode]
            return f'Instalar la skill y aplicar las reglas en modo {mode} · {names}'
        if button == coord_views.INSTALL:
            return "Abrir el asistente de instalación del Coordinador"
        if button == coord_views.ROLES:
            return 'Elegir qué agente piensa y cuál ejecuta'
        if button == coord_views.FOLDERS:
            return 'Elegir la carpeta de comunicación e informes'
        if button == "coord:communication":
            return "Plegar comunicación" if self._comm_open else "Ver comunicación entre agentes"
        if button and button.startswith("coord:task:"):
            return "Ver ejecuciones, proyecto y chats de la tarea"
        if button and button.startswith("coord:profile:"):
            agent = button.rsplit(":", 1)[-1]
            return "Configurar modelo y razonamiento · " + coordinator.AGENTS[agent]
        if button and button.startswith("coord:expr:"):
            level = int(button.rsplit(":", 1)[1])
            name, words, _ = coord_expression.LEVELS[level]
            return "Expresividad %d/5 · %s (~%d palabras por sección). Clic o arrastrá para cambiar" % (level, name, words)
        if button == "coord:brief":
            return "Perfil de pre-instrucciones del pensador · " + self.coord_state.brief_label
        if button and button.startswith("coord:"):
            if not self.coord_state.installed:
                return "Instalá la skill Coordinador para cambiar el modo"
            if self.coord_pending:
                return "Guardando el modo del Coordinador…"
            mode = button.split(":", 1)[1]
            if mode == self.coord_state.mode:
                return f"Modo actual: {coordinator.MODES[mode]}"
            return {"off": "Apagar el Coordinador", "auto": "Coordinar sólo cuando lo pidas",
                    "on": "Activar el Coordinador automáticamente"}.get(mode)
        return None

    def _hide_panel_tip(self):
        if self._panel_tip_after is not None:
            self.root.after_cancel(self._panel_tip_after)
            self._panel_tip_after = None
        self._panel_tip_button = self._panel_tip_key = None
        self.panel_tipw.hide()

    def _hover_panel_tip(self, x, y):
        controls = self._panel_controls
        button = next((name for name, (box, _) in controls.buttons.items()
                       if name not in (coord_views.MODE_STRIP, coord_views.COMM_BODY)
                       and self._hit_rect(box, x, y)), None) if controls else None
        if button == self._panel_tip_button:
            return
        self._hide_panel_tip()
        if button:
            self._panel_tip_button = button
            self._panel_tip_after = self.root.after(BUTTON_TIP_MS, self._show_panel_tip)

    def _show_panel_tip(self):
        self._panel_tip_after = None
        controls = self._panel_controls
        button = self._panel_tip_button
        if not self.panel_open or self.anim or not controls or button not in controls.buttons:
            self._hide_panel_tip()
            return
        label = self._panel_button_label(button)
        if not label:
            self._hide_panel_tip()
            return
        x1, y1, x2, y2 = controls.buttons[button][0]
        key = button, label, x1, y1, x2, y2, self.panel.x, self.panel.y, self.panel_u, id(self.t)
        if key == self._panel_tip_key:
            return
        img, margin = views.button_tip(label, self.t, self.panel_u)
        width, height = self.screen()
        gap = 6*self.dpi
        x = self.panel.x+(x1+x2-img.width)/2
        y = self.panel.y+y2+gap-margin
        if y+img.height > height:
            y = self.panel.y+y1-gap-img.height+margin
        self.panel_tipw.show(img, max(0, min(x, width-img.width)), max(0, y), 255)
        self._panel_tip_key = key

    # ------------------------------------------------------------------ panel
    def _panel_dimensions(self, row_count, scale):
        if self._diagnosis_key:
            w, h = views.diagnosis_geometry(scale)
            return w, h, views.M*scale
        if self.reset_panel:
            w, h = views.reset_geometry(len(self.resets), scale, self._claude_reset_account())
            return w, h, views.M*scale
        drawer = self._comm_open or self._comm_slide is not None
        w, h, _, _, margin = views.panel_geometry(
            row_count, scale, self.coord_state if self.coord_side else None, drawer)
        return w, h, margin

    def _toggle_communication(self):
        self._comm_open = not self._comm_open
        if self._comm_after is not None:
            self.root.after_cancel(self._comm_after)
            self._comm_after = None
        end = float(self._comm_open)
        if not self.motion:
            self._comm_progress, self._comm_slide = end, None
            self.render_panel()
            return
        self._comm_slide = (self._comm_progress, end, time.monotonic())
        self.render_panel()
        self._comm_frame()

    def _comm_frame(self):
        self._comm_after = None
        if not self._comm_slide:
            return
        start, end, when = self._comm_slide
        if not self.panel_open or not self.coord_side or self.reset_panel:
            self._comm_progress, self._comm_slide = end, None
            return
        k = min(1., (time.monotonic()-when)/.2)
        self._comm_progress = start+(end-start)*ui.ease_out(k)
        self._paint_drawer()
        if not self.anim:
            self.panel.update(alpha=self._panel_alpha)
        if k < 1:
            self._comm_after = self.root.after(16, self._comm_frame)
        else:
            self._comm_slide = None
            self.render_panel()

    def _paint_drawer(self):
        controls = self._panel_controls
        if not controls:
            return
        for key in (coord_views.COMM_HEADER, coord_views.COMM_BODY):
            if key in controls.buttons:
                pos, tile = controls.tile(key, self.hover_btn == key,
                                          self.press_amount if self.press_btn == key else 0,
                                          reveal=self._comm_progress)
                self.panel.patch_image(pos, tile)

    def _toggle_fast(self):
        if self._fast_pending or self._fast_mode is None:
            return
        enable = not self._fast_mode
        self._fast_pending = True
        self.render_panel()

        def save():
            error = None
            try:
                codex_speed.set_fast(enable)
            except (OSError, RuntimeError) as exc:
                error = str(exc)
            self.q.put(('fast_saved', error))

        threading.Thread(target=save, daemon=True).start()

    def _start_fast_wave(self):
        if self._fast_wave_after is not None:
            self.root.after_cancel(self._fast_wave_after)
            self._fast_wave_after = None
        if self.motion and self._fast_mode:
            self._paint_fast_wave(time.monotonic())

    def _paint_fast_wave(self, started):
        self._fast_wave_after = None
        controls = self._panel_controls
        key = views.FAST_TOGGLE
        if (not self.panel_open or self.anim or self._fast_pending or not self._fast_mode or
                not controls or key not in controls.buttons):
            return
        phase = min(1., (time.monotonic()-started)*1000/FAST_WAVE_MS)
        tile = controls.tile(key, self.hover_btn == key, self.press_amount if self.press_btn == key else 0,
                             wave=phase if phase < 1 else None)
        self.panel.patch_image(*tile)
        self.panel.update(alpha=self._panel_alpha)
        if phase < 1:
            self._fast_wave_after = self.root.after(16, self._paint_fast_wave, started)

    def render_panel(self, present=True, capture=False, *, sidebar_target=False):
        # Eventos leave/move encolados antes de hide nunca deben resucitar la ventana.
        if not self.panel_open or (self._sidebar_resize is not None and not sidebar_target):
            return
        rows = self.view_rows()
        detail_row = self._diagnosis_row()
        if self._diagnosis_key and detail_row is None:
            self._diagnosis_key = None
        has_codex = any(ui.kind_of(row['account']) == 'codex' for row in rows)
        now = time.time()
        previous_fast = self._fast_mode
        max_w, max_h = (length - 16*self.dpi for length in self.screen())
        if not detail_row and self.reset_panel:
            account = self._reset_account
            reset_rows = rows
            if account is not None:
                key = views.reset_account_key(account)
                reset_rows = [row for row in rows if views.reset_account_key(row["account"]) == key]
                if not reset_rows:
                    reset_rows = [{"account": account, "data": {}}]
            _, self.resets = views.banked_resets(reset_rows, now)
        elif not detail_row:
            capacity = views.panel_capacity(max_h, self.u)
            pages = max(1, (len(rows)+capacity-1)//capacity)
            self._provider_page = min(self._provider_page, pages-1)
            start = self._provider_page*capacity
            rows = rows[start:start+capacity]
        width, height, _ = self._panel_dimensions(len(rows), self.u)
        self.panel_u = self.u*min(1, max_w/width, max_h/height)
        width, height, margin = self._panel_dimensions(len(rows), self.panel_u)
        x, y = self.panel_xy(width, height, margin)
        if capture or (self._backdrop is not None and (self._backdrop.size != (width, height)
                                                      or self._backdrop_xy != (int(x), int(y)))):
            self._capture_backdrop(x, y, width, height)
        backdrop = self._backdrop if self._backdrop is not None and self._backdrop.size == (width, height) else None
        theme = self.t
        if backdrop is not None:
            theme = dict(theme, panel_bg=ui.with_alpha(theme['panel_bg'], round(150+54*self.opacity)))
        self._panel_alpha = 255 if backdrop is not None else self._surface_alpha
        if detail_row:
            key = self._diagnosis_key
            retry_at = max(((detail_row['data'].get(win) or {}).get('retry_at') or 0
                            for win, _ in views.usage_windows(detail_row)), default=0)
            points = self._monitor.history(detail_row, self.rows, self._ledger(),
                                           now-self._history_days*quota_monitor.DAY) if self._history_days else None
            img, self.panel_hits, self.panel_m, controls = views.diagnosis_panel(
                detail_row, theme, self.panel_u, now, self._monitor.state.get(key, {}),
                key == self._active_refresh or key in self._retry_queue,
                points, self._history_days, self._history_series,
                now < retry_at or time.monotonic() < self._retry_until.get(key, 0))
        elif self.reset_panel:
            img, self.panel_hits, self.panel_m, controls = views.reset_panel(
                self.resets, theme, self.panel_u, self.motion, account.get("name") if account else None,
                claude=self._claude_reset_account())
        else:
            if not self._fast_pending:
                self._fast_mode = codex_speed.fast_enabled()
            if self._claude_login_task:
                _, home = self._claude_login_task
                rows = [dict(row, data=dict(row['data'], claude_action='waiting'))
                        if row['account'].get('type') == 'claude_exact'
                        and claude_connection.config_dir(row['account'].get('claude_dir')) == home
                        else row for row in rows]
            self._panel_accounts = [row["account"] for row in rows]
            controls = {}
            img, self.panel_hits, self.panel_m = views.panel(
                rows, theme, self.panel_u, now, self.last_refresh, motion=self.motion,
                coord_state=self.coord_state if self.coord_side else None,
                coord_pending=self.coord_pending, coord_button=True, controls=controls,
                mode_selection=self._mode_position(), pending_mode=self._coord_saving_mode,
                comm_reveal=self._comm_progress, comm_layout=self._comm_open or self._comm_slide is not None,
                expr_position=self._expr_position(), fast_mode=self._fast_mode, fast_pending=self._fast_pending,
                coord_rules=self._coord_rules_status, coord_applying=self._coord_applying,
                has_codex=has_codex, page=self._provider_page, pages=pages)
        if backdrop is not None:
            img = views.with_backdrop(img, backdrop, self.panel_m, theme['panel_r'] * self.panel_u)
        elif self.style != 'win11':
            surface = Image.new('RGBA', img.size, theme['panel_bg'])
            img = views.with_backdrop(img, surface, self.panel_m, theme['panel_r'] * self.panel_u)
        self._panel_controls = views.PanelControls(img, controls, theme, backdrop)
        self._panel_hot.clear()
        self.panel.set_image(self._panel_controls.normal)
        self._paint_panel_controls(present, x, y)
        if self.panel_tipw.visible:
            self._show_panel_tip()
        if present and self._fast_mode and not previous_fast:
            self._start_fast_wave()
        return x, y

    def _paint_panel_controls(self, present=True, x=None, y=None):
        if not self.panel_open or self._panel_controls is None or (present and self._sidebar_resize is not None):
            return
        for pos, tile in self._panel_controls.patches(
                self._panel_hot, self.hover_btn, self.press_btn, self.press_amount):
            self.panel.patch_image(pos, tile)
        self._panel_hot = {name for name in (self.hover_btn, self.press_btn if self.press_amount else None)
                           if name in self._panel_controls.buttons}
        if self._comm_slide:
            self._paint_drawer()
        if coord_views.EXPRESSION in self._panel_controls.buttons:
            hovered = self.hover_btn or ''
            active_level = int(hovered[-1]) if hovered.startswith('coord:expr:') and self._expr_drag is None else None
            pos, tile = self._panel_controls.tile(coord_views.EXPRESSION, False, 0, position=self._expr_position(),
                                                  active_level=active_level, chip_hover=hovered == 'coord:brief',
                                                  chip_press=self.press_amount if self.press_btn == 'coord:brief' else 0)
            self.panel.patch_image(pos, tile)
        for key, (started, duration, degrees, _) in self._header_spins.items():
            if key in self._panel_controls.buttons:
                progress = min(1., (time.monotonic()-started)*1000/duration)
                pos, tile = self._panel_controls.tile(key, self.hover_btn == key,
                                                      self.press_amount if self.press_btn == key else 0,
                                                      rotation=degrees*ui.ease_out(progress))
                self.panel.patch_image(pos, tile)
        if present and not self.anim:
            self.panel.update(x, y, self._panel_alpha)

    def _spin_header(self, button, action=None):
        if not self.motion:
            if action:
                action()
            return
        if button in self._header_spins:
            return
        duration, degrees = (REFRESH_SPIN_MS, 360) if button == 'refresh' else (GEAR_SPIN_MS, 90)
        self._header_spins[button] = (time.monotonic(), duration, degrees, action)
        if self._header_spin_after is None:
            self._header_spin_frame()

    def _header_spin_frame(self):
        self._header_spin_after = None
        if not self.panel_open or not self._header_spins:
            return
        self._paint_panel_controls()
        now = time.monotonic()
        finished = [key for key, (started, duration, _, _) in self._header_spins.items()
                    if (now-started)*1000 >= duration]
        actions = [self._header_spins.pop(key)[3] for key in finished]
        if self._header_spins:
            self._header_spin_after = self.root.after(16, self._header_spin_frame)
        for action in actions:
            if action:
                action()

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
        x, y = self.render_panel(present=False, capture=True)
        self.uit.watch_outside(True)
        self.anim = ("open", time.monotonic(), x, y, 0.0, y + self._slide(), 1.0, y)
        self._anim_step()

    def close_panel(self, instant=False):
        if not self.panel_open:
            return
        self.panel_open = False
        self._diagnosis_key = None
        self._sidebar_resize = None
        self._hide_panel_tip()
        self._panel_controls = None
        self._expr_drag = self._expr_preview = None
        self.hover_btn = self.press_btn = self._press_origin = None
        self.uit.watch_outside(False)
        self._cancel_anim()
        if self._press_after is not None:
            self.root.after_cancel(self._press_after)
            self._press_after = None
        self._header_spins.clear()
        if self._header_spin_after is not None:
            self.root.after_cancel(self._header_spin_after)
            self._header_spin_after = None
        if instant or not self.panel.visible:
            self.panel.hide()
            self._backdrop = None
            self.anim = None
            return
        x, y = self.panel_xy(self.panel.w, self.panel.h, self.panel_m)
        opacity = max(1, self._panel_alpha)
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

    def _capture_backdrop(self, x, y, width, height):
        previous, previous_xy = self._backdrop, self._backdrop_xy
        self._backdrop = self._backdrop_xy = None
        if self.style != 'win11' or not self.blur_radius:
            return
        from PIL import ImageGrab, ImageFilter
        try:
            x, y = int(x), int(y)
            pad = self.blur_radius * 2
            image = ImageGrab.grab(bbox=(x-pad, y-pad, x+width+pad, y+height+pad),
                                   all_screens=True)
            self._backdrop = image.filter(ImageFilter.GaussianBlur(self.blur_radius)).crop(
                (pad, pad, pad+width, pad+height)).convert('RGBA')
            if self.panel.visible and previous is not None and previous_xy is not None:
                self._backdrop.paste(previous, (previous_xy[0]-x, previous_xy[1]-y))
            self._backdrop_xy = (x, y)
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
        alpha = self._panel_alpha * (a0 + (a1-a0)*e)
        self.panel.update(x, y0 + (y1-y0)*e, alpha)
        if k < 1.0:
            self._anim_after = self.root.after(10, self._anim_step)
        else:
            self.panel.update(x, y, alpha)
            if kind == "close":
                self.panel.hide()
                self._backdrop = None
            self.anim = None
            if kind == 'open':
                self._start_fast_wave()

    def panel_event(self, kind, x, y):
        if (not self.panel_open or self._sidebar_resize is not None or
                isinstance(self.coord_dialog, coord_install.InstallDialog)):
            return
        btn = None
        for name, (x1, y1, x2, y2) in self.panel_hits.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                btn = name
        if self._expression_event(kind, x, btn):
            return
        account = self._panel_accounts[int(btn.removeprefix("resets:"))] if btn and btn.startswith("resets:") else None
        claude_action = None
        diagnosis = None
        if btn and btn.startswith('diagnosis:'):
            diagnosis = self._panel_accounts[int(btn.split(':')[1])]
        if btn and btn.startswith('claude:'):
            _, action, index = btn.split(':')
            profile = self._panel_accounts[int(index)].get('claude_dir')
            claude_action = action, claude_connection.config_dir(profile)
        origin = ((btn, views.reset_account_key(account)) if account is not None
                  else (btn, claude_action[1]) if claude_action else
                  (btn, core.row_key(diagnosis)) if diagnosis is not None else btn)
        if kind == 'down':
            self._hide_panel_tip()
            self._press_origin = origin
            if btn is not None and btn != 'close':
                self._button_feedback(btn, 1.0)
        elif kind in ('up', 'cancel'):
            if self.press_btn is not None:
                self._button_feedback(self.press_btn, 0.0)
            if kind == 'cancel':
                self._press_origin = None
        elif kind == "move":
            self._hover_panel_tip(x, y)
            if btn != self.hover_btn:
                self.hover_btn = btn
                if not self.anim:
                    self._paint_panel_controls()
        elif kind == "leave":
            self._hide_panel_tip()
            if self.hover_btn:
                self.hover_btn = None
                if not self.anim:
                    self._paint_panel_controls()
        elif kind == "click":
            if origin != self._press_origin:
                return
            if btn == "close":
                self.close_panel(instant=True)
            elif diagnosis is not None:
                self._open_diagnosis(diagnosis)
            elif btn and btn.startswith('diag:'):
                self._diagnosis_action(btn)
            elif btn == "back":
                self.close_panel(instant=True)
                self.reset_panel = False
                self._reset_account = None
                self.open_panel()
            elif btn == 'claude_resets:usage':
                import webbrowser
                webbrowser.open('https://claude.ai/settings/usage')
            elif btn == 'claude_resets:edit':
                self._edit_claude_resets()
            elif account is not None:
                self._toggle_resets(account)
            elif claude_action:
                self._claude_action(*claude_action)
            elif btn in ('page:prev', 'page:next'):
                self._provider_page += 1 if btn == 'page:next' else -1
                self.render_panel()
            elif btn == "refresh":
                self._spin_header('refresh')
                self.refresh()
            elif btn == coord_views.APPLY:
                self._apply_coord_rules()
            elif btn == views.FAST_TOGGLE:
                self._toggle_fast()
            elif btn == "settings":
                self._spin_header('settings', lambda: Settings(self))
            elif btn == "coord:panel":
                self._toggle_coord()
            elif btn == coord_views.INSTALL:
                self._coord_install()
            elif btn == coord_views.ROLES:
                self._coord_roles()
            elif btn == coord_views.FOLDERS:
                self._coord_folders()
            elif btn == "coord:communication":
                self._toggle_communication()
            elif btn and btn.startswith("coord:task:"):
                self._show_coord_task(btn.removeprefix("coord:task:"))
            elif btn and btn.startswith("coord:profile:"):
                _, _, role, agent = btn.split(":")
                self._coord_profile(role, agent)
            elif btn == "coord:brief":
                self._coord_brief()
            elif btn and btn.startswith("coord:"):
                mode = btn.split(":", 1)[1]
                if mode != self.coord_state.mode:
                    self._save_coord(mode=mode)
        elif kind == "rup":
            self._hide_panel_tip()
            self.show_menu()

    def _connect_claude_statusline(self, home):
        here = Path(__file__).resolve().parent
        python = Path(sys.executable)
        if python.name.lower() == 'pythonw.exe':
            python = python.with_name('python.exe')
        return claude_connection.set_statusline(home, python, here / 'claude_statusline.py', core.CONFIG_DIR)

    def _diagnosis_row(self):
        if self._diagnosis_key:
            return next((r for r in self.view_rows() if core.row_key(r['account']) == self._diagnosis_key), None)
        return None

    def _refresh_detail(self):
        if self.panel_open and self._diagnosis_key and not self.anim:
            self.render_panel()

    def _open_diagnosis(self, account):
        self._diagnosis_key = core.row_key(account)
        self._history_days = self._history_series = 0
        self.reset_panel, self._reset_account = False, None
        self._hide_panel_tip()
        if self.panel_open:
            self._cancel_anim()
            self.render_panel()
        else:
            self.open_panel()

    def _diagnosis_action(self, button):
        row = self._diagnosis_row()
        if row is None:
            return
        account = row['account']
        if button == 'diag:back':
            if self._history_days:
                self._history_days = 0
            else:
                self._diagnosis_key = None
        elif button == 'diag:retry':
            self.refresh(account)
            return
        elif button == 'diag:claude':
            if action := row['data'].get('claude_action'):
                self._claude_action(action, claude_connection.config_dir(account.get('claude_dir')))
            return
        elif button == 'diag:alerts':
            self._quota_alert_dialog(row)
            return
        elif button == 'diag:history':
            self._history_days, self._history_series = 1, 0
        elif button == 'diag:series':
            self._history_series += 1
        elif button.startswith('diag:range:'):
            self._history_days, self._history_series = int(button.rsplit(':', 1)[1]), 0
        self.render_panel()

    def _quota_alert_dialog(self, row):
        from tkinter import messagebox
        key = core.row_key(row['account'])
        previous = (self.cfg.get('quota_alerts') or {}).get(key, {})
        window = tk.Toplevel(self.root)
        window.title('Avisos · ' + row['account']['name'])
        window.resizable(False, False)
        body = ttk.Frame(window, padding=16)
        body.pack(fill='both')
        ttk.Label(body, text='Avisos de Windows por ventana').grid(row=0, column=0, columnspan=4, sticky='w', pady=(0, 10))
        controls = {}
        for index, (win, label) in enumerate(views.usage_windows(row), 1):
            pref = previous.get(win, {})
            low = tk.BooleanVar(window, pref.get('low', False))
            renew = tk.BooleanVar(window, pref.get('renew', False))
            threshold = tk.StringVar(window, str(pref.get('threshold', 15)))
            controls[win] = low, renew, threshold
            ttk.Label(body, text=label).grid(row=index, column=0, sticky='w', padx=(0, 10))
            ttk.Checkbutton(body, text='Cuota baja (%)', variable=low).grid(row=index, column=1, sticky='w')
            ttk.Spinbox(body, from_=1, to=99, width=4, textvariable=threshold).grid(row=index, column=2, padx=6)
            ttk.Checkbutton(body, text='Renovación', variable=renew).grid(row=index, column=3, sticky='w')

        def save():
            settings = {}
            for win, (low, renew, threshold) in controls.items():
                value = threshold.get().strip()
                if not (value.isdecimal() and len(value) <= 2 and 1 <= int(value) <= 99):
                    messagebox.showerror('Avisos', 'Ingresá un umbral de 1 a 99 %.', parent=window)
                    return
                settings[win] = {'low': low.get(), 'renew': renew.get(), 'threshold': int(value)}
            alerts = dict(self.cfg.get('quota_alerts') or {})
            alerts[key] = settings
            self.set_cfg(quota_alerts=alerts)
            window.destroy()

        ttk.Button(body, text='Guardar', command=save).grid(row=len(controls)+1, column=3, sticky='e', pady=(12, 0))
        window.bind('<Escape>', lambda _: window.destroy())

    def _order_pill(self):
        current = getattr(self, '_pill_settings_window', None)
        if current is not None and current.winfo_exists():
            current.lift()
            winshell.force_front(winshell.toplevel_hwnd(current))
            return
        window = self._pill_settings_window = tk.Toplevel(self.root)
        window.title('Configurar píldora')
        window.attributes('-topmost', True)
        body = ttk.Frame(window, padding=16)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='Elegí qué cuentas aparecen en la píldora.', font=('Segoe UI', 11, 'bold')).grid(
            row=0, column=0, columnspan=3, sticky='w')
        ttk.Label(body, text='Quitar oculta la cuenta de la píldora. El escaneo sigue activo.').grid(
            row=1, column=0, columnspan=3, sticky='w', pady=(4, 12))

        rows = quota_monitor.ordered(self.view_rows(), self.cfg)
        keys = [core.row_key(row['account']) for row in rows]
        favorites = set(self.cfg.get('bar_favorites') or ())
        selected = self.cfg.get('visible_bar_accounts')
        visible = (set(selected) if selected is not None else
                   {core.row_key(row['account']) for row in self.bar_rows()})
        listing = ttk.Treeview(body, columns=('account', 'visibility', 'pin'), show='headings',
                               selectmode='browse', height=min(12, max(4, len(rows))))
        for column, title, width in (('account', 'Cuenta detectada', 235),
                                     ('visibility', 'En píldora', 90), ('pin', 'Fijada', 60)):
            listing.heading(column, text=title)
            listing.column(column, width=width, stretch=column == 'account',
                           anchor='w' if column == 'account' else 'center')

        listing.grid(row=2, column=0, rowspan=6, sticky='nsew')
        scrollbar = ttk.Scrollbar(body, command=listing.yview)
        scrollbar.grid(row=2, column=1, rowspan=6, sticky='ns')
        listing.configure(yscrollcommand=scrollbar.set)
        body.rowconfigure(7, weight=1)
        body.columnconfigure(0, weight=1)

        def selected_index():
            return int(listing.selection()[0]) if listing.selection() else None

        def same_group(index, other):
            return (0 <= other < len(keys) and
                    (keys[index] in favorites) == (keys[other] in favorites))

        def sync_buttons(_=None):
            index = selected_index()
            key = keys[index] if index is not None else None
            show.state(['!disabled'] if key is not None and key not in visible else ['disabled'])
            remove.state(['!disabled'] if key in visible else ['disabled'])
            pin.configure(text='Desfijar' if key in favorites else 'Fijar')
            pin.state(['!disabled'] if key in visible else ['disabled'])
            for delta, button in ((-1, up), (1, down)):
                button.state(['!disabled'] if index is not None and same_group(index, index+delta) else ['disabled'])

        def draw(index=None):
            listing.delete(*listing.get_children())
            for i, row in enumerate(rows):
                key = keys[i]
                listing.insert('', 'end', iid=str(i), values=(
                    row['account']['name'], 'Sí' if key in visible else 'No', 'Sí' if key in favorites else '—'))
            if index is not None and rows:
                listing.selection_set(str(index))
                listing.focus(str(index))
                listing.see(str(index))
            sync_buttons()

        def set_visible(want_visible):
            index = selected_index()
            if index is None:
                return
            key = keys[index]
            if want_visible:
                visible.add(key)
            else:
                visible.discard(key)
                if key in favorites:
                    change_pin()
                    return
            draw(index)

        def change_pin():
            index = selected_index()
            if index is None:
                return
            key = keys[index]
            favorites.symmetric_difference_update((key,))
            rows.sort(key=lambda row: core.row_key(row['account']) not in favorites)
            keys[:] = [core.row_key(row['account']) for row in rows]
            draw(keys.index(key))

        def move(delta):
            index = selected_index()
            if index is not None and same_group(index, index+delta):
                other = index+delta
                rows[index], rows[other] = rows[other], rows[index]
                keys[index], keys[other] = keys[other], keys[index]
                draw(other)

        def save():
            order = keys + [key for key in self.cfg.get('bar_account_order', []) if key not in keys]
            self._save_pill_preferences(visible_bar_accounts=sorted(visible), bar_account_order=order,
                                        bar_favorites=sorted(favorites))
            window.destroy()

        show = ttk.Button(body, text='Mostrar', command=lambda: set_visible(True))
        remove = ttk.Button(body, text='Quitar', command=lambda: set_visible(False))
        pin = ttk.Button(body, text='Fijar', command=change_pin)
        up = ttk.Button(body, text='Subir', command=lambda: move(-1))
        down = ttk.Button(body, text='Bajar', command=lambda: move(1))
        for i, button in enumerate((show, remove, pin, up, down), 2):
            button.grid(row=i, column=2, sticky='ew', padx=(12, 0), pady=(0, 4))
        if not rows:
            ttk.Label(body, text='Las cuentas aparecerán cuando termine la detección.').grid(
                row=8, column=0, columnspan=3, sticky='w', pady=(8, 0))
        footer = ttk.Frame(body)
        footer.grid(row=9, column=0, columnspan=3, sticky='e', pady=(12, 0))
        ttk.Button(footer, text='Cancelar', command=window.destroy).pack(side='left', padx=(0, 8))
        ttk.Button(footer, text='Guardar', command=save, state='normal' if rows else 'disabled').pack(side='left')
        listing.bind('<<TreeviewSelect>>', sync_buttons)
        window.bind('<Escape>', lambda _: window.destroy())
        draw(0)
        listing.focus_set()

    def _refresh_claude(self, home):
        rows = [r['account'] for r in self.view_rows() if r['account'].get('type') == 'claude_exact'
                and claude_connection.config_dir(r['account'].get('claude_dir')) == home]
        for account in rows:
            self.refresh(account, force=False)

    def _claude_action(self, action, home):
        from tkinter import messagebox

        if action == 'desktop':
            messagebox.showinfo('Actualizar uso de Claude Desktop',
                                'En Claude Desktop, abrí la pestaña Code y hacé clic en el indicador de uso '
                                'debajo del cuadro de mensaje. Si Desktop te pide iniciar sesión, hacelo ahí.\n\n'
                                'Límites IA lee los datos que Desktop guarda y se actualiza automáticamente.',
                                parent=self.root)
            self._refresh_claude(home)
            return
        if action == 'install':
            import webbrowser
            webbrowser.open('https://code.claude.com/docs/en/setup')
            return
        if action in ('setup', 'custom'):
            try:
                state = self._connect_claude_statusline(home) if action == 'setup' else 'custom'
            except OSError:
                messagebox.showerror('Claude Code', 'No se pudo guardar la conexión. Revisá el acceso a settings.json.',
                                     parent=self.root)
                return
            if state == 'custom':
                messagebox.showinfo('Claude Code',
                                    'Tu perfil usa una configuración de barra de estado. Para conectarlo, agregá '
                                    'claude_statusline.py a tu barra o seleccioná la de Límites IA en ese perfil.',
                                    parent=self.root)
            else:
                self._refresh_claude(home)
            return
        if self._claude_login_task:
            return
        exe = claude_connection.cli_exe()
        if not exe:
            self._claude_action('install', home)
            return
        args = ['auth', 'login'] if action == 'login' else []
        try:
            process = subprocess.Popen([exe, *args], env=claude_connection.cli_env(home), cwd=Path.home(),
                                       creationflags=subprocess.CREATE_NEW_CONSOLE)
        except OSError:
            messagebox.showerror('Claude Code', 'No se pudo abrir Claude Code. Podés iniciar sesión con /login '
                                 'desde tu propia terminal.', parent=self.root)
            return
        if action == 'login':
            self._claude_login_task = process, home
            if self.panel_open and not self.anim:
                self.render_panel()
            self.root.after(700, self._wait_claude_login)

    def _wait_claude_login(self):
        process, home = self._claude_login_task
        result = process.poll()
        if result is None:
            self.root.after(700, self._wait_claude_login)
            return
        self._claude_login_task = None
        if result == 0:
            try:
                self._connect_claude_statusline(home)
            except OSError:
                pass
        self._refresh_claude(home)

    def _button_feedback(self, btn, target):
        if self._press_after is not None:
            self.root.after_cancel(self._press_after)
        self.press_btn = btn
        if not self.motion:
            self.press_amount = target
            if not self.anim:
                self._paint_panel_controls()
            if target == 0:
                self.press_btn = None
            return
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
                self._paint_panel_controls()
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
                 for v, label in BLUR_LEVELS]
        styles = [("item", "style:" + k, label, self.style == k) for k, label in views.STYLES]
        layouts = [("item", "layout:horizontal", "Horizontal (en la barra de tareas)", self.layout == "horizontal"),
                   ("item", "layout:vertical", "Vertical (tarjeta)", self.layout == "vertical")]
        detected = {core.provider_id(row['account']) for row in self.view_rows()}
        visible = {core.row_key(row['account']) for row in self.bar_rows()}
        partially_hidden = {core.provider_id(row['account']) for row in self.view_rows()
                            if core.row_key(row['account']) not in visible}
        bar_providers = [('item', 'bar_provider:'+key, label, key not in partially_hidden)
                         for key, label in core.BAR_PROVIDERS.items() if key in detected]
        manual = [("item", "manual:%d" % i, a["name"], False)
                  for i, a in enumerate(self.cfg["accounts"]) if a.get("type") == "manual"]
        e = [("item", "toggle", "Mostrar / ocultar panel", False), ("item", "refresh", "Actualizar ahora", False),
             ("item", "coord_panel", "Abrir Coordinador", False),
             ("item", "reset_panel", "Resets otorgados", False),
             ("sep",),
             ("sub", "Estilo", styles), ("sub", "Disposición", layouts),
             ("sub", "Tamaño", sizes)]
        if self.style == 'win11':
            e += [("sub", "Opacidad", ops), ("sub", "Desenfoque del panel (Windows 11)", blurs)]
        if bar_providers:
            e.append(('sub', 'Mostrar en la barra', bar_providers))
        e.append(('item', 'order_pill', 'Configurar píldora…', False))
        e += [("item", "dock", "Anclar a la barra de tareas", self.dock),
             ("item", "bubble", "Mostrar píldora", self.show_bubble),
             ("item", "pill_coordinator", "Mostrar Coordinador", self.show_pill_coordinator),
             ("item", "reset_total", "Mostrar contador general de resets en la píldora", self.show_reset_total),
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

    def set_cfg(self, **kw):
        self.cfg.update(kw)
        core.save_config(self.cfg)

    def command(self, c):
        if c == "toggle":
            if time.monotonic() - self._outside_closed_at >= 0.4:
                if not self.panel_open:
                    self.reset_panel = False
                self.toggle_panel()
        elif c == "refresh":
            self.refresh()
        elif c == 'order_pill':
            self._order_pill()
        elif c.startswith('bar_provider:'):
            key = c.removeprefix('bar_provider:')
            if key in core.BAR_PROVIDERS:
                selected = self.cfg.get('visible_bar_accounts')
                if selected is None:
                    hidden = set(self.cfg.get('hidden_bar_providers') or ())
                    hidden.symmetric_difference_update((key,))
                    self._save_pill_preferences(hidden_bar_providers=sorted(hidden))
                else:
                    visible = set(selected)
                    group = {core.row_key(row['account']) for row in self.view_rows()
                             if core.provider_id(row['account']) == key}
                    visible = visible - group if group <= visible else visible | group
                    self._save_pill_preferences(visible_bar_accounts=sorted(visible))
        elif c == "coord_panel":
            if not self.panel_open or not self.coord_side or self.reset_panel:
                self._toggle_coord()
        elif c == "reset_panel":
            if not self.panel_open or not self.reset_panel or self._reset_account is not None:
                self._toggle_resets()
        elif c == "reset_total":
            self.show_reset_total = not self.show_reset_total
            self.set_cfg(show_reset_total=self.show_reset_total)
            self.render_pill()
            if self.panel_open and not self.anim:
                self.render_panel()
        elif c == "dock":
            self.dock = not self.dock
            if self.dock:
                self.pill_compact = False
            self.hover = None
            self._pill_action_hover = False
            self.pill.drag_threshold = int((12 if self.dock else 5) * self.dpi)
            self.set_cfg(dock=self.dock, pill_compact=self.pill_compact)
            self.tb = winshell.taskbar()
            self.close_panel(instant=True)
            self.render_pill()
        elif c == "bubble":
            self.show_bubble = not self.show_bubble
            self.set_cfg(show_bubble=self.show_bubble)
            self.render_pill()
        elif c == 'pill_coordinator':
            self.show_pill_coordinator = not self.show_pill_coordinator
            self.set_cfg(show_pill_coordinator=self.show_pill_coordinator)
            self._rerender()
        elif c.startswith("style:"):
            self.style = c[6:]
            self.t = views.theme(self.style)
            self.set_cfg(style=self.style)
            self._rerender()
        elif c.startswith("layout:"):
            self.layout = c[7:]
            if self.layout != 'horizontal':
                self.pill_compact = False
            self.set_cfg(layout=self.layout, pill_compact=self.pill_compact)
            self.hover = None
            self._pill_action_hover = False
            self._rerender()
        elif c.startswith("size:"):
            self.ui_scale = float(c[5:])
            self.set_cfg(ui_scale=self.ui_scale)
            self._rerender()
        elif c.startswith('blur:'):
            self.blur_radius = max(0, min(BLUR_MAX, int(c[5:])))
            self.set_cfg(blur_radius=self.blur_radius, blur_profile=2)
            if self.panel_open:
                self.close_panel(instant=True)
                self.open_panel()
        elif c.startswith("opacity:"):
            self.opacity = float(c[8:])
            self.set_cfg(opacity=self.opacity)
            self._rerender()
        elif c == "about":
            about.show_about(self)
        elif c == "settings":
            Settings(self)
        elif c == "calibrate":
            cl = [a for a in self.cfg["accounts"] if a.get("type") in ("claude", "claude_exact")]
            if cl:
                CalibrateDialog(self, cl[0])
        elif c.startswith("manual:"):
            ManualDialog(self, self.cfg["accounts"][int(c[7:])])
        elif c == "claude_login":
            account = next((a for a in self.cfg['accounts'] if a.get('type') == 'claude_exact' and not a.get('hidden')), {})
            self._claude_action('login', claude_connection.config_dir(account.get('claude_dir')))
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
        rows = self.bar_rows() if self._rows_loaded else ()
        for r in rows:
            f = views.worst(r)
            c = views.level(views.theme("oscuro"), f)
            levels.append((f, tuple(c[:3])))
            tip.append(views.short_name(r['account']['name'])[:18] + ' ' + views.usage_summary(r))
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
                if self.panel_tipw.visible:
                    self.panel_tipw.top()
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
