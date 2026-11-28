"""Vistas de Límites IA: píldora (horizontal/vertical), panel y tooltip, en dos estilos:
'oscuro' (diseño propio) y 'win11' (se integra con la barra y los flyouts de Windows 11)."""
import os
import time
import datetime as dt

from PIL import Image, ImageDraw, ImageFont

from . import core, ui
from . import coord_views

# ====================================================================== estilos
_VAR_FONT = os.path.join(ui._FONT_DIR, "SegUIVar.ttf")
_var_cache = {}


def _var_font(px, weight):
    key = (int(px), weight)
    f = _var_cache.get(key)
    if f is None:
        try:
            f = ImageFont.truetype(_VAR_FONT, int(px))
            name = {"regular": b"Regular", "semibold": b"Semibold", "bold": b"Bold", "light": b"Light"}[weight]
            try:
                f.set_variation_by_name(name)
            except Exception:
                pass
        except OSError:
            f = ui.font(px, weight)
        _var_cache[key] = f
    return f


def _system_theme():
    """(taskbar_claro, apps_claro, acento_rgba) desde el registro de Windows."""
    light_sys = light_apps = False
    accent = (0, 120, 212, 255)
    try:
        import winreg
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        light_sys = bool(winreg.QueryValueEx(k, "SystemUsesLightTheme")[0])
        light_apps = bool(winreg.QueryValueEx(k, "AppsUseLightTheme")[0])
        winreg.CloseKey(k)
        k = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\DWM")
        v = winreg.QueryValueEx(k, "AccentColor")[0]  # 0xAABBGGRR
        winreg.CloseKey(k)
        accent = (v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, 255)
    except OSError:
        pass
    return light_sys, light_apps, accent


STYLES = [("win11", "Windows 11 (transparente, sigue el tema de Windows)"),
          ("claro", "Claro (opaco)"), ("oscuro", "Oscuro (opaco)")]


def _dark(panel_alpha=246, pill=None, font="segoe", radius=16, card_r=12):
    return {"name": "oscuro", "light": False, "font": font,
            "pill_bg": pill or ui.PILL_BG, "pill_border": None if pill else ui.BORDER,
            "pill_hover": (255, 255, 255, 18), "pill_radius": None if not pill else 6,
            "panel_bg": (24, 26, 32, panel_alpha), "panel_border": (255, 255, 255, 24), "panel_r": radius,
            "card": (255, 255, 255, 10), "card_border": None, "card_r": card_r,
            "text": ui.TEXT, "sub": ui.SUB, "faint": ui.FAINT, "track": (255, 255, 255, 28),
            "good": ui.GREEN, "warn": ui.YELLOW, "bad": ui.RED, "chip_alpha": 46,
            "button": (255, 255, 255, 12), "shadow": 120, "ring_w": 3.0}


def _light(panel_alpha=252, pill=None, font="segoe", radius=16, card_r=12):
    return {"name": "claro", "light": True, "font": font,
            "pill_bg": pill or (250, 250, 251, 245), "pill_border": None if pill else (0, 0, 0, 30),
            "pill_hover": (0, 0, 0, 14), "pill_radius": None if not pill else 6,
            "panel_bg": (250, 250, 251, panel_alpha), "panel_border": (0, 0, 0, 30), "panel_r": radius,
            "card": (0, 0, 0, 7), "card_border": (0, 0, 0, 12), "card_r": card_r,
            "text": (24, 26, 31, 255), "sub": (92, 98, 110, 255), "faint": (140, 145, 155, 255),
            "track": (0, 0, 0, 22), "good": (22, 150, 70, 255), "warn": (196, 120, 0, 255),
            "bad": (210, 50, 50, 255), "chip_alpha": 34, "button": (0, 0, 0, 8), "shadow": 55, "ring_w": 3.0}


def theme(name):
    if name == "win11":
        light, _, accent = _system_theme()
        # transparencia tipo flyout de Windows 11; la píldora casi invisible se funde con la barra
        if light:
            t = _light(panel_alpha=238, pill=(255, 255, 255, 3), font="var", radius=8, card_r=6)
            t.update(good=(15, 123, 15, 255), warn=(157, 93, 0, 255), bad=(196, 43, 28, 255), shadow=50)
        else:
            t = _dark(panel_alpha=236, pill=(255, 255, 255, 3), font="var", radius=8, card_r=6)
            t.update(good=(108, 203, 95, 255), warn=(252, 225, 0, 255), bad=(255, 153, 164, 255),
                     panel_bg=(32, 32, 32, 236), text=(255, 255, 255, 255), sub=(205, 205, 205, 255))
        t.update(name="win11", accent=accent, ring_w=2.6)
        return t
    if name == "claro":
        return _light()
    return _dark()


def solid(base, over):
    """Color opaco = 'over' (con su alfa) mezclado sobre 'base'; conserva el alfa de base."""
    a = over[3] / 255.0 if len(over) > 3 else 1.0
    return tuple(int(round(base[i] + (over[i] - base[i]) * a)) for i in range(3)) + (base[3],)


def level(t, free):
    if free is None:
        return t["faint"]
    return t["good"] if free > 50 else t["warn"] if free > 20 else t["bad"]


class C(ui.Canvas):
    """Lienzo que usa la fuente del estilo."""

    def __init__(self, w, h, t):
        super().__init__(w, h)
        self.t = t

    def _f(self, px, weight):
        if self.t["font"] == "var":
            return _var_font(self.s(px), weight)
        return ui.font(self.s(px), weight)

    def text(self, x, y, s, px, weight="regular", fill=None, anchor="lm"):
        self.d.text((self.s(x), self.s(y)), s, font=self._f(px, weight), fill=fill or self.t["text"], anchor=anchor)

    def textlen(self, s, px, weight="regular"):
        return self._f(px, weight).getlength(s) / self.SS


# ====================================================================== datos de una fila
def free_of(row, win):
    d = (row.get("data") or {}).get(win) or {}
    return None if d.get("used_pct") is None else max(0.0, 100.0 - d["used_pct"])


def worst(row):
    vals = [v for v in (free_of(row, "5h"), free_of(row, "week")) if v is not None]
    return min(vals) if vals else None


def acc_color(row):
    return ui.hex_rgba(row["account"].get("color", "#8f96a3"))


def short_name(name):
    return name.replace("Antigravity · ", "AG · ").replace("Codex · ", "")


def source_chip(t, d5):
    src = d5.get("source", "sin datos")
    det = d5.get("detail") or ""
    if src == "exacto" and det.startswith(("inactivo", "último", "Antigravity cerrado")):
        return "Último dato", t["faint"]
    return {"exacto": ("En vivo", t["good"]), "estimado": ("Estimado", t["warn"]),
            "manual": ("Manual", ui.BLUE), "error": ("Error", t["bad"])}.get(src, ("Sin datos", t["faint"]))


def left_text(d, win, now):
    if d.get("resets_at"):
        ts = d['resets_at']
        clock = dt.datetime.fromtimestamp(ts)
        day = '' if clock.date() == dt.datetime.fromtimestamp(now).date() else clock.strftime('%d/%m ')
        return '%s · %s%s' % (core.fmt_left(ts - now), day, clock.strftime('%H:%M'))
    if win == "week" and d.get("source") != "exacto":
        return "7 d móvil"
    return "sin uso"


# ====================================================================== píldora horizontal
def pill_h(rows, t, u, H, hover=None):
    pad, gap = 7 * u, 4 * u
    D = H - 8 * u                        # diámetro del anillo
    groups = []
    for r in rows:
        k = ui.kind_of(r["account"])
        groups.append(k)
    extra = sum(5 * u for i in range(1, len(rows)) if groups[i] != groups[i - 1])
    Wd = int(round(pad * 2 + len(rows) * D + max(0, len(rows) - 1) * gap + extra))
    c = C(Wd, H, t)
    rad = t["pill_radius"] if t["pill_radius"] is not None else H / 2.0
    c.rrect(0, 0, Wd, H, rad * (u if t["pill_radius"] is not None else 1), fill=t["pill_bg"],
            outline=t["pill_border"], width=1)
    hits, x = [], pad
    for i, r in enumerate(rows):
        if i and groups[i] != groups[i - 1]:
            if t["pill_border"]:
                c.d.line(c.box(x + gap * 0.2, H * 0.3, x + gap * 0.2, H * 0.7), fill=t["pill_border"],
                         width=max(1, int(c.s(1))))
            x += 5 * u
        cx, cy = x + D / 2.0, H / 2.0
        if hover == i:
            c.rrect(x - 2 * u, 3 * u, x + D + 2 * u, H - 3 * u, 6 * u, fill=t["pill_hover"])
        f = worst(r)
        rw = t["ring_w"] * u
        c.ring(cx, cy, D / 2.0 - rw / 2.0 - 1 * u, None if f is None else f / 100.0, level(t, f), rw,
               track=t["track"])
        k = ui.kind_of(r["account"])
        c.mark(k, cx, cy, D * 0.60, acc_color(r), light_bg=t["light"], dot=acc_color(r) if k == "codex" else None,
               bg=None)
        hits.append((x - gap / 2, x + D + gap / 2))
        x += D + gap
    return c.image(), hits


# ====================================================================== tarjeta vertical
def pill_v(rows, t, u, hover=None):
    Wd = int(232 * u)
    rh, pad = 40 * u, 8 * u
    H = int(pad * 2 + rh * len(rows))
    c = C(Wd, H, t)
    r_out = (t["panel_r"]) * u
    c.rrect(0, 0, Wd, H, r_out, fill=t["panel_bg"], outline=t["panel_border"], width=1)
    hits = []
    now = time.time()
    for i, r in enumerate(rows):
        y0 = pad + i * rh
        if hover == i:
            c.rrect(pad * 0.6, y0 + 1 * u, Wd - pad * 0.6, y0 + rh - 1 * u, 6 * u,
                    fill=solid(t["panel_bg"], t["pill_hover"]))
        cx, cy = pad + 15 * u, y0 + rh / 2
        f = worst(r)
        rw = t["ring_w"] * u * 0.85
        base = solid(t["panel_bg"], t["pill_hover"]) if hover == i else t["panel_bg"]
        c.ring(cx, cy, 12 * u, None if f is None else f / 100.0, level(t, f), rw, track=solid(base, t["track"]))
        k = ui.kind_of(r["account"])
        c.mark(k, cx, cy, 14 * u, acc_color(r), light_bg=t["light"], dot=acc_color(r) if k == "codex" else None,
               bg=solid(base, (0, 0, 0, 0)) if t["panel_bg"][3] == 255 else None)
        tx = pad + 36 * u
        name = c.fit(short_name(r["account"].get("name", "?")), 11 * u, "semibold", Wd - tx - 58 * u)
        c.text(tx, cy - 7 * u, name, 11 * u, "semibold")
        f5, fw = free_of(r, "5h"), free_of(r, "week")
        sub = "5 h %s · Sem %s" % ("—" if f5 is None else "%d%%" % f5, "—" if fw is None else "%d%%" % fw)
        c.text(tx, cy + 8 * u, sub, 9.5 * u, fill=t["sub"])
        c.text(Wd - pad - 4 * u, cy, "—" if f is None else "%d%%" % f, 14 * u, "semibold", fill=level(t, f),
               anchor="rm")
        hits.append((y0, y0 + rh))
    _ = now
    return c.image(), hits


# ====================================================================== panel
PANEL_W, M = 384, 18          # ancho y margen para la sombra (dp)


def with_backdrop(image, backdrop, margin, radius):
    """Instantánea desenfocada en RAM; sólo bajo el cuerpo redondeado, sin tapar sombra."""
    mask = Image.new('L', image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((margin, margin, image.width-margin, image.height-margin),
                                           radius=radius, fill=255)
    blurred = backdrop.copy()
    blurred.putalpha(mask)
    return Image.alpha_composite(blurred, image)


def panel(rows, t, u, now, last_refresh, hover_btn=None, press_btn=None, press_amount=0.0, motion=True,
          *, coord_state=None, coord_pending=False, coord_button=False):
    side = coord_views.SIDE_WIDTH * u if coord_state is not None else 0
    W_ = PANEL_W * u + side
    m = M * u
    p = 16 * u
    head = 56 * u
    rh, gap = 112 * u, 8 * u
    foot = 34 * u
    H_ = head + len(rows) * (rh + gap) - gap + p + foot
    if coord_state is not None:
        H_ = max(H_, coord_views.SIDE_MIN_H * u)
    c = C(W_ + 2 * m, H_ + 2 * m, t)
    pr = t["panel_r"] * u
    c.shadow(m, m, m + W_, m + H_, pr, blur=14 * u, alpha=t["shadow"], dy=6 * u)
    c.rrect(m, m, m + W_, m + H_, pr, fill=t["panel_bg"], outline=t["panel_border"], width=1)
    # cabecera
    x0, y0 = m + side + p, m
    c.text(x0, y0 + 22 * u, "Límites IA", 15 * u, "semibold")
    c.text(x0, y0 + 41 * u, "Actualizado " + core.fmt_ago(last_refresh, now), 10 * u, fill=t["sub"])
    hits = {}
    bx = m + W_ - p
    buttons = [("close", "close"), ("settings", "gear"), ("refresh", "refresh")]
    if coord_button:
        buttons.append(("coord:panel", "coord"))
    for name, glyph in buttons:
        bw = 30 * u
        b = (bx - bw, y0 + 15 * u, bx, y0 + 15 * u + bw)
        selected = name == "coord:panel" and coord_state is not None
        fill = solid(t["panel_bg"], t["pill_hover"] if hover_btn == name or selected else t["button"])
        amount = press_amount if press_btn == name else 0
        fill = ui.blend(fill, solid(t['panel_bg'], ui.with_alpha(t['text'], 60)), amount)
        inset = amount * u if motion else 0
        c.rrect(b[0]+inset, b[1]+inset, b[2]-inset, b[3]-inset, 7 * u, fill=fill)
        _glyph(c, glyph, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2,
               13 * u * (1-.06*amount if motion else 1), t["sub"] if hover_btn != name else t["text"])
        hits[name] = b
        bx -= bw + 6 * u
    # filas
    y = m + head
    for r in rows:
        _row(c, t, u, r, m + side + p * 0.75, y, m + W_ - p * 0.75, rh, now)
        y += rh + gap
    c.text(m + side + (W_-side) / 2, m + H_ - foot / 2, "Clic derecho: opciones  ·  pasá el mouse por la píldora para el detalle",
           9.5 * u, fill=t["faint"], anchor="mm")
    if coord_state is not None:
        coord_views.sidebar(c, t, u, m, m, H_, coord_state, hover_btn, press_btn, press_amount,
                            hits, coord_pending)
    return c.image(), hits, m


def _row(c, t, u, r, x1, y, x2, rh, now):
    a = r["account"]
    col = acc_color(r)
    card = solid(t["panel_bg"], t["card"])
    c.rrect(x1, y, x2, y + rh, t["card_r"] * u, fill=card,
            outline=solid(card, t["card_border"]) if t["card_border"] else None, width=1)
    ip = 14 * u
    cy = y + 22 * u
    # insignia
    bx = x1 + ip + 13 * u
    k = ui.kind_of(a)
    c.mark(k, bx, cy, 22 * u, col, light_bg=t["light"], dot=col if k == "codex" else None,
           bg=card if card[3] == 255 else None)
    # chip de fuente
    label, chip_col = source_chip(t, r["data"].get("5h", {}))
    tw = c.textlen(label, 9.5 * u, "semibold")
    chip = (x2 - ip - tw - 16 * u, cy - 10 * u, x2 - ip, cy + 10 * u)
    c.rrect(*chip, 10 * u, fill=solid(card, ui.with_alpha(chip_col, t["chip_alpha"])))
    c.text((chip[0] + chip[2]) / 2, cy, label, 9.5 * u, "semibold", fill=chip_col, anchor="mm")
    nx = bx + 13 * u + 10 * u
    name = c.fit(a.get("name", "?"), 12.5 * u, "semibold", chip[0] - nx - 8 * u)
    c.text(nx, cy, name, 12.5 * u, "semibold")
    # barras
    for i, (win, lab) in enumerate((("5h", "5 h"), ("week", "Semana"))):
        d = r["data"].get(win, {})
        yy = y + 49 * u + i * 34 * u
        c.text(x1 + ip, yy, lab, 10.5 * u, fill=t["sub"])
        bx1, bx2 = x1 + ip + 58 * u, x2 - ip - 48 * u
        f = free_of(r, win)
        if f is None:
            msg = c.fit(d.get("detail") or "sin datos", 10 * u, "regular", x2 - ip - bx1)
            c.text(bx1, yy, msg, 10 * u, fill=t["faint"])
            continue
        bh = 6 * u
        c.rrect(bx1, yy - bh / 2, bx2, yy + bh / 2, bh / 2, fill=solid(card, t["track"]))
        if f > 0.5:
            c.rrect(bx1, yy - bh / 2, max(bx1 + bh, bx1 + (bx2 - bx1) * f / 100.0), yy + bh / 2, bh / 2,
                    fill=level(t, f))
        lt = left_text(d, win, now)
        c.text(x2 - ip, yy + 15*u, 'Reinicio: ' + lt, 9 * u, fill=t["sub"], anchor="rm")
        c.text(x2 - ip, yy, "%d%%" % round(f), 12.5 * u, "semibold", fill=level(t, f), anchor="rm")


def _glyph(c, kind, cx, cy, s, color):
    w = max(1, int(c.s(1.6 * s / 13)))
    h = s / 2.0
    if kind == "coord":
        c.circle(cx-h*.7, cy, h*.24, fill=color)
        c.d.line(c.box(cx-h*.22, cy, cx+h*.76, cy), fill=color, width=w)
        for offset in (-h*.37, h*.37):
            c.d.line(c.box(cx+h*.32, cy+offset, cx+h*.76, cy), fill=color, width=w)
    elif kind == "close":
        c.d.line(c.box(cx - h * 0.7, cy - h * 0.7, cx + h * 0.7, cy + h * 0.7), fill=color, width=w)
        c.d.line(c.box(cx - h * 0.7, cy + h * 0.7, cx + h * 0.7, cy - h * 0.7), fill=color, width=w)
    elif kind == "refresh":
        c.d.arc(c.box(cx - h, cy - h, cx + h, cy + h), start=-60, end=250, fill=color, width=w)
        import math
        a = math.radians(-60)
        ex, ey = cx + h * math.cos(a), cy + h * math.sin(a)
        c.d.polygon([(c.s(ex + h * 0.45), c.s(ey - h * 0.05)), (c.s(ex - h * 0.15), c.s(ey - h * 0.55)),
                     (c.s(ex - h * 0.1), c.s(ey + h * 0.35))], fill=color)
    elif kind == "gear":
        import math
        for k in range(8):
            a = math.radians(k * 45)
            c.d.line(c.box(cx + h * 0.55 * math.cos(a), cy + h * 0.55 * math.sin(a),
                           cx + h * 0.95 * math.cos(a), cy + h * 0.95 * math.sin(a)), fill=color, width=int(w * 1.6))
        c.circle(cx, cy, h * 0.62, outline=color, width=1.6 * s / 13)
        c.circle(cx, cy, h * 0.22, fill=color)


# ====================================================================== tooltip
def tip(row, t, u, now):
    m = 12 * u
    p = 12 * u
    a = row["account"]
    lines = []
    for win, lab in (("5h", "5 h"), ("week", "Semana")):
        d = row["data"].get(win, {})
        f = free_of(row, win)
        if f is None:
            lines.append((lab, d.get("detail") or "sin datos", None, ""))
        else:
            lines.append((lab, "%d%% libre" % round(f), f, "reinicia en " + left_text(d, win, now)))
    d5 = row["data"].get("5h", {})
    foot = "%s · %s" % (source_chip(t, d5)[0], core.fmt_ago(d5.get("updated_at"), now))
    probe = C(10, 10, t)
    w_name = probe.textlen(a.get("name", "?"), 12 * u, "semibold") + 30 * u
    w_lines = max(probe.textlen(l[1], 11 * u, "semibold") + probe.textlen(l[3], 10.5 * u) + 64 * u for l in lines)
    w_foot = probe.textlen(foot, 9.5 * u)
    Wt = max(w_name, w_lines, w_foot) + 2 * p
    Ht = p + 20 * u + 2 * 22 * u + 18 * u + p
    c = C(Wt + 2 * m, Ht + 2 * m, t)
    c.shadow(m, m, m + Wt, m + Ht, t["panel_r"] * u * 0.75, blur=10 * u, alpha=t["shadow"], dy=4 * u)
    c.rrect(m, m, m + Wt, m + Ht, t["panel_r"] * u * 0.75, fill=t["panel_bg"], outline=t["panel_border"], width=1)
    col = acc_color(row)
    y = m + p + 9 * u
    k = ui.kind_of(a)
    c.mark(k, m + p + 7 * u, y, 15 * u, col, light_bg=t["light"], dot=col if k == "codex" else None)
    c.text(m + p + 20 * u, y, a.get("name", "?"), 12 * u, "semibold", fill=col)
    y += 26 * u
    for lab, val, f, rest in lines:
        c.text(m + p, y, lab, 10.5 * u, fill=t["sub"])
        c.text(m + p + 54 * u, y, val, 11 * u, "semibold", fill=level(t, f) if f is not None else t["faint"])
        if rest:
            vw = c.textlen(val, 11 * u, "semibold")
            c.text(m + p + 54 * u + vw + 8 * u, y, rest, 10.5 * u, fill=t["sub"])
        y += 22 * u
    c.text(m + p, y + 2 * u, foot, 9.5 * u, fill=t["faint"])
    return c.image(), m
