"""Vistas de Límites IA: píldora (horizontal/vertical), panel y tooltip, en dos estilos:
'oscuro' (diseño propio) y 'win11' (se integra con la barra y los flyouts de Windows 11)."""
import os
import time
import datetime as dt
from functools import lru_cache, partial
from math import ceil, cos, floor, pi, sin

from PIL import Image, ImageDraw, ImageFilter, ImageFont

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


def _dark(panel_alpha=255, pill=None, font="segoe", radius=16, card_r=12):
    return {"name": "oscuro", "light": False, "font": font,
            "pill_bg": pill or ui.with_alpha(ui.PILL_BG, 255), "pill_border": None if pill else ui.BORDER,
            "pill_hover": (255, 255, 255, 18), "pill_radius": None if not pill else 6,
            "panel_bg": (24, 26, 32, panel_alpha), "panel_border": (255, 255, 255, 24), "panel_r": radius,
            "card": (255, 255, 255, 10), "card_border": None, "card_r": card_r,
            "text": ui.TEXT, "sub": ui.SUB, "faint": ui.FAINT, "track": (255, 255, 255, 28),
            "good": ui.GREEN, "warn": ui.YELLOW, "bad": ui.RED, "chip_alpha": 46,
            "button": (255, 255, 255, 12), "shadow": 120, "ring_w": 3.0}


def _light(panel_alpha=255, pill=None, font="segoe", radius=16, card_r=12):
    return {"name": "claro", "light": True, "font": font,
            "pill_bg": pill or (250, 250, 251, 255), "pill_border": None if pill else (0, 0, 0, 30),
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


def reset_account_key(account):
    return (account.get("type"), account.get("workspace_key") or account.get("codex_home") or account.get("name"))


def _reset_inventory(summary, now):
    entries = summary["entries"]
    available = [item for item in entries if item["expires_at"] is None or item["expires_at"] > now]
    return available, max(0, summary["count"] - len(entries))


def banked_resets(rows, now):
    lines, seen = [], set()
    known, unknown, total = False, False, 0
    # Si la misma cuenta está configurada dos veces, preferir su lectura consultada.
    rows = sorted(rows, key=lambda row: bool((row.get("data") or {}).get("banked_resets")), reverse=True)
    for row in rows:
        account = row["account"]
        if not account.get("type", "").startswith("codex"):
            continue
        name = account.get("name", "Codex")
        summary = (row.get("data") or {}).get("banked_resets")
        key = (summary or {}).get("account_key") or account.get("workspace_key") or name
        if key in seen:
            continue
        seen.add(key)
        if summary is None:
            unknown = True
            lines.append((float("inf"), name, "Saldo no informado", "—"))
            continue
        known = True
        entries, remaining = _reset_inventory(summary, now)
        for item in entries:
            stamp = item["expires_at"]
            if stamp is not None:
                expires = dt.datetime.fromtimestamp(stamp).strftime("%d/%m/%Y · %H:%M")
            else:
                expires = "Sin vencimiento" if item["expiration_known"] else "Sin fecha informada"
            lines.append((stamp if stamp is not None else float("inf"), name, item["type"], expires))
        total += len(entries) + remaining
        if remaining:
            lines.append((float("inf"), name, f"{remaining} sin detalle de tipo o vencimiento", "—"))
        elif not entries:
            lines.append((float("inf"), name, "0 disponibles", "—"))
    # Un guion distingue un dato pendiente o incompleto sin saldo observado de un 0 confirmado.
    badge = "—" if not known or unknown and total == 0 else str(total) + ("+" if unknown else "")
    return badge, [(name, kind, expires) for _, name, kind, expires in sorted(lines)]


def reset_badge(base, theme, u, layout, count):
    horizontal = layout == "horizontal"
    h = base.height if horizontal else max(24, round(28*u))
    w = max(round((29+6*len(str(count)))*u), h) if horizontal else base.width
    c = C(w, h, theme)
    bg = theme["pill_bg"] if horizontal else theme["panel_bg"]
    c.rrect(0, 0, w-1, h-1, min(7*u, h/2), fill=bg, outline=theme["pill_border"])
    text = str(count)
    color = theme["sub"] if text in ("0", "—") else theme["text"]
    glyph = min(12*u, h*.36)
    number_size = min(11*u, h*.31)
    left = (w-glyph-c.textlen(text, number_size, "semibold")-5*u)/2
    _glyph(c, "reset_count", left+glyph/2, h/2, glyph, color)
    c.text(left+glyph+5*u, h/2, text, number_size, "semibold", fill=color)
    size = (base.width+w, h) if horizontal else (w, base.height+h)
    offset = (base.width, 0) if horizontal else (0, base.height)
    result = Image.new("RGBA", size)
    result.alpha_composite(base)
    result.alpha_composite(c.image(), offset)
    return result, (*offset, *size)


def floating_pill_theme(t):
    card = (*solid(t['panel_bg'], t['card'])[:3], 255)
    return dict(t, pill_bg=card, pill_border=None, pill_radius=0)


def floating_pill_frame(image, t):
    w, h = image.size
    canvas = C(w, h, t)
    canvas.rrect(0, 0, w, h, min(w, h)/2, fill=t['pill_bg'])
    rounded = canvas.image()
    frame = Image.new('RGBA', image.size, t['pill_bg'])
    frame.alpha_composite(image)
    frame.putalpha(rounded.getchannel('A'))
    return frame


def pill_dividers(image, t, layout, boundaries):
    draw = ImageDraw.Draw(image, 'RGBA')
    w, h = image.size
    color = ui.with_alpha(t['faint'], 125)
    for boundary in boundaries:
        if layout == 'horizontal':
            line = (boundary, round(h*.28), boundary, round(h*.72))
        else:
            line = (round(w*.1), boundary, round(w*.9), boundary)
        draw.line(line, fill=color)


def pill_transition(source, target, t, progress):
    w, h = (round(a+(b-a)*progress) for a, b in zip(source.size, target.size))
    old, new = (Image.new('RGBA', (w, h)) for _ in range(2))
    old.paste(source, (w-source.width, (h-source.height)//2))
    new.paste(target, (w-target.width, (h-target.height)//2))
    return floating_pill_frame(Image.blend(old, new, progress), t)


def _pill_chevrons(c, cx, cy, u, color, *, expand=False):
    outer, inner = (1.3, 4.1) if expand else (4.1, 1.3)
    for side in (-1, 1):
        points = [(c.s(cx+side*outer*u), c.s(cy-3.2*u)), (c.s(cx+side*inner*u), c.s(cy)),
                  (c.s(cx+side*outer*u), c.s(cy+3.2*u))]
        c.d.line(points, fill=color, width=max(1, round(c.s(1.25*u))), joint='curve')


def collapse_pill_button(base, t, u, hover):
    h = base.height
    w = max(round(27*u), round(h*.7))
    c = C(w, h, t)
    c.rrect(0, 0, w, h, 6*u, fill=t['pill_bg'], outline=t['pill_border'])
    if hover:
        c.rrect(3*u, 5*u, w-4*u, h-5*u, 6*u, fill=t['pill_hover'])
    _pill_chevrons(c, w/2, h/2, u, t['text'] if hover else t['sub'])
    result = Image.new('RGBA', (base.width+w, h))
    result.alpha_composite(base)
    result.alpha_composite(c.image(), (base.width, 0))
    return result, (base.width, 0, result.width, h)


def compact_pill(rows, t, u, hover):
    size = round(58*u)
    c = C(size, size, t)
    cx = size/2
    card = floating_pill_theme(t)['pill_bg']
    fill = solid(card, t['pill_hover']) if hover else card
    edge = solid(fill, t['track'])
    c.circle(cx, cx, cx-1.5*u, fill=fill, outline=edge, width=u)

    orbit = 15*u
    c.circle(cx, cx, orbit, outline=edge, width=.7*u)
    radius = min(6.3*u, orbit*sin(pi/max(2, len(rows)))*.85)
    for index, row in enumerate(rows):
        angle = 2*pi*index/len(rows)-pi/2
        x, y = cx+orbit*cos(angle), cx+orbit*sin(angle)
        f = worst(row)
        color = level(t, f)
        if radius < 3*u:
            c.circle(x, y, radius, fill=color)
            continue
        stroke = min(1.15*u, radius*.24)
        c.circle(x, y, radius, fill=fill)
        c.ring(x, y, radius, None if f is None else f/100, color, stroke,
               track=solid(fill, ui.with_alpha(color, 92)))
        c.mark(ui.kind_of(row['account']), x, y, radius, acc_color(row), light_bg=t['light'], bg=fill)

    _pill_chevrons(c, cx, cx, u, t['text'] if hover else t['faint'], expand=True)
    return c.image()


# ====================================================================== píldora horizontal
def pill_h(rows, t, u, H, hover=None):
    pad, gap = coord_views.ACCOUNT_PAD*u, 3*u
    D = max(8, H - 8*u)
    Wd = int(round(pad*2 + len(rows)*D + max(0, len(rows)-1)*gap))
    c = C(Wd, H, t)
    rad = t["pill_radius"] if t["pill_radius"] is not None else H / 2.0
    c.rrect(0, 0, Wd, H, rad * (u if t["pill_radius"] is not None else 1), fill=t["pill_bg"],
            outline=t["pill_border"], width=1)
    hits, x = [], pad
    for i, r in enumerate(rows):
        cx, cy = x + D / 2.0, H / 2.0
        if hover == i:
            c.rrect(x - 2 * u, 3 * u, x + D + 2 * u, H - 3 * u, 6 * u, fill=t["pill_hover"])
        f = worst(r)
        rw = t["ring_w"] * u
        c.ring(cx, cy, D / 2.0 - rw / 2.0 - 1 * u, None if f is None else f / 100.0, level(t, f), rw,
               track=t["track"])
        k = ui.kind_of(r["account"])
        c.mark(k, cx, cy, D * 0.48, acc_color(r), light_bg=t["light"], dot=acc_color(r) if k == "codex" else None,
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
        c.mark(k, cx, cy, 11 * u, acc_color(r), light_bg=t["light"], dot=acc_color(r) if k == "codex" else None,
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
FAST_TOGGLE = 'codex:fast'


class PanelCanvas(C):
    SS = 1  # fuentes rasterizadas a la resolución final; los botones mantienen 2x


def panel_geometry(row_count, u, sidebar, communication=False):
    body_w = PANEL_W + (coord_views.SIDE_WIDTH if sidebar else 0)
    body_h = 98 + row_count * 120
    if sidebar:
        body_h = max(body_h, coord_views.communication_layout(sidebar, communication)[2])
    return int((body_w + 2*M)*u), int((body_h + 2*M)*u), body_w*u, body_h*u, M*u


@lru_cache(maxsize=3)
def _panel_shadow(size, bounds, radius, blur, alpha):
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rounded_rectangle(bounds, radius=radius, fill=alpha)
    result = Image.new("RGBA", size)
    result.putalpha(mask.filter(ImageFilter.GaussianBlur(blur)))
    return result


def _header_button(c, box, hover, amount, *, u, t, glyph, selected, motion, rotation=0):
    x1, y1, x2, y2 = box
    fill = solid(t["panel_bg"], t["pill_hover"] if hover or selected else t["button"])
    fill = ui.blend(fill, solid(t["panel_bg"], ui.with_alpha(t["text"], 60)), amount)
    inset = amount * u if motion else 0
    c.rrect(x1+inset, y1+inset, x2-inset, y2-inset, 7*u, fill=fill)
    _glyph(c, glyph, (x1+x2)/2, (y1+y2)/2, 13*u*(1-.06*amount if motion else 1),
           t["text"] if hover else t["sub"], rotation=rotation)


def reset_geometry(count, u):
    return int(420*u), int((122+max(1, count)*49)*u)


def reset_panel(resets, t, u, motion, account=None):
    w, h = reset_geometry(len(resets), u)
    m = M*u
    bg = t["panel_bg"]
    radius = t["panel_r"]*u
    c = PanelCanvas(w, h, t)
    c.img.paste(_panel_shadow((w, h), (m, m+6*u, w-m, h-m+6*u), radius, 14*u, t["shadow"]))
    c.rrect(m, m, w-m, h-m, radius, fill=bg, outline=t["panel_border"])
    left, right = m+15*u, w-m-15*u
    start = left + 38*u if account else left
    c.text(start, m+22*u, "Resets otorgados", 15*u, "semibold")
    subtitle = f"{account} · Hora local" if account else "Disponibles para canjear en Codex · Hora local"
    c.text(start, m+42*u, c.fit(subtitle, 10*u, "regular", right-start), 10*u, fill=t["sub"])
    close = (right-28*u, m+10*u, right, m+38*u)
    controls = {"close": (close, partial(_header_button, u=u, t=t, glyph="close",
                                         selected=False, motion=motion))}
    if account:
        back = (left, m+10*u, left+28*u, m+38*u)
        controls["back"] = (back, partial(_header_button, u=u, t=t, glyph="back",
                                          selected=False, motion=motion))
    if not resets:
        c.text(left, m+76*u, "Todavía no hay una cuenta de Codex para consultar.",
               10*u, fill=t["sub"])
    for idx, (name, label, deadline) in enumerate(resets):
        y = m+(59+idx*49)*u
        c.rrect(left, y, right, y+42*u, 6*u, fill=solid(bg, t["card"]))
        deadline_width = c.textlen(deadline, 10*u, "semibold")
        name_limit = right-left-deadline_width-30*u
        if account:
            c.text(left+10*u, y+21*u, c.fit(label, 11*u, "semibold", name_limit), 11*u, "semibold")
        else:
            c.text(left+10*u, y+13*u, c.fit(name, 11*u, "semibold", name_limit), 11*u, "semibold")
            c.text(left+10*u, y+30*u, c.fit(label, 9.5*u, "regular", name_limit), 9.5*u, fill=t["sub"])
        c.text(right-10*u, y+21*u, deadline, 10*u, "semibold", anchor="rm")
    return c.img, {name: bounds for name, (bounds, _) in controls.items()}, m, controls


class PanelControls:
    """Dibuja sólo los rectángulos de los botones sobre una escena ya preparada."""

    def __init__(self, blank, buttons, theme, backdrop):
        self.blank, self.buttons, self.theme, self.backdrop = blank, buttons, theme, backdrop
        self.normal = blank.copy()
        for name, (_, draw) in buttons.items():
            if draw is None:
                continue
            pos, tile = self.tile(name, False, 0)
            self.normal.paste(tile, pos)

    def tile(self, name, hover, amount, **draw_options):
        (x1, y1, x2, y2), draw = self.buttons[name]
        x, y = floor(x1), floor(y1)
        bounds = (x, y, ceil(x2)+1, ceil(y2)+1)
        patch = C(bounds[2]-x, bounds[3]-y, self.theme)
        draw(patch, (x1-x, y1-y, x2-x, y2-y), hover, amount, **draw_options)
        # Pintar sobre el color del panel conservando su alfa y el borde antialias.
        overlay = patch.image()
        color = overlay.convert("RGB")
        color.putalpha(self.theme["panel_bg"][3])
        if self.backdrop is not None:
            color = Image.alpha_composite(self.backdrop.crop(bounds), color)
        tile = self.blank.crop(bounds)
        tile.paste(color, (0, 0), overlay.getchannel("A").point(
            lambda a: min(255, round(a*255/max(1, self.theme["panel_bg"][3])))))
        return (x, y), tile

    def patches(self, previous, hover, press, amount):
        current = {name for name in (hover, press if amount else None) if name in self.buttons}
        for name in current | previous:
            if self.buttons[name][1] is not None:
                yield self.tile(name, name == hover, amount if name == press else 0)

def with_backdrop(image, backdrop, margin, radius):
    """Instantánea desenfocada en RAM; sólo bajo el cuerpo redondeado, sin tapar sombra."""
    mask = Image.new('L', image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((margin, margin, image.width-margin, image.height-margin),
                                           radius=radius, fill=255)
    blurred = backdrop.copy()
    blurred.putalpha(mask)
    return Image.alpha_composite(blurred, image)


def _fast_button(c, box, hover, amount, *, t, u, active, pending, motion, wave=None):
    x1, y1, x2, y2 = box
    cx, cy = (x1+x2)/2, (y1+y2)/2
    inset = amount*u if motion else 0
    gold = (132, 84, 0, 255) if t['light'] else (255, 209, 112, 255)
    bg = t['panel_bg']
    fill = solid(bg, t['pill_hover'] if hover else t['button'])
    if active:
        fill = solid(fill, ui.with_alpha(gold, 35 if hover else 23))
    color = gold if active else t['sub'] if active is not None else t['faint']
    outline = solid(fill, ui.with_alpha(gold, 115)) if active else None
    c.rrect(x1+inset, y1+inset, x2-inset, y2-inset, 8*u, fill=fill, outline=outline, width=u)
    if pending:
        c.text(cx, cy, '…', 12*u, 'semibold', fill=color, anchor='mm')
    else:
        _glyph(c, 'fast', cx, cy-u, 14*u, color)

    if wave is not None:
        left, right = x1+8*u, x2-8*u
        crest = left - 15*u + (right-left + 30*u)*wave
        for step in range(ceil(left), floor(right)):
            weight = max(0., 1-abs(step-crest)/(15*u))
            if weight:
                height = y2-5.5*u + weight*u*sin((step-crest)*pi/(9*u))
                c.circle(step, height, u*(.32+.45*weight), fill=ui.blend(fill, gold, weight))


def panel(rows, t, u, now, last_refresh, hover_btn=None, press_btn=None, press_amount=0.0, motion=True,
          *, coord_state=None, coord_pending=False, coord_button=False, controls=None,
          mode_selection=None, pending_mode=None, comm_reveal=0, comm_layout=False, expr_position=None,
          fast_mode=False, fast_pending=False, coord_rules=None, coord_applying=False):
    side = coord_views.SIDE_WIDTH * u if coord_state is not None else 0
    w, h, W_, H_, m = panel_geometry(len(rows), u, coord_state, comm_layout)
    p = 16 * u
    head = 56 * u
    rh, gap = 112 * u, 8 * u
    c = PanelCanvas(w, h, t)
    pr = t["panel_r"] * u
    c.img.paste(_panel_shadow((w, h), (m, m+6*u, m+W_, m+H_+6*u), pr, 14*u, t["shadow"]))
    c.rrect(m, m, m + W_, m + H_, pr, fill=t["panel_bg"], outline=t["panel_border"], width=1)
    # cabecera
    x0, y0 = m + side + p, m
    hits = {}
    bx = m + W_ - p
    bw = 30 * u
    buttons = [("close", "close"), ("settings", "gear"), ("refresh", "refresh")]
    if coord_button:
        buttons.append(("coord:panel", "coord_close" if coord_state is not None else "coord_open"))
    for name, glyph in buttons:
        is_coord = name == "coord:panel"
        left = x0 if is_coord else bx-bw
        b = (left, y0+15*u, left+bw, y0+15*u+bw)
        selected = is_coord and coord_state is not None
        draw = partial(_header_button, u=u, t=t, glyph=glyph, selected=selected, motion=motion)
        if controls is None:
            draw(c, b, hover_btn == name, press_amount if press_btn == name else 0)
        else:
            controls[name] = (b, draw)
        hits[name] = b
        if is_coord:
            x0 += bw + 8*u
        else:
            bx -= bw + 6*u
    if any(ui.kind_of(row['account']) == 'codex' for row in rows):
        b = (bx-30*u, y0+15*u, bx, y0+45*u)
        draw = partial(_fast_button, t=t, u=u, active=fast_mode, pending=fast_pending, motion=motion)
        if controls is None:
            draw(c, b, hover_btn == FAST_TOGGLE, press_amount if press_btn == FAST_TOGGLE else 0)
        else:
            controls[FAST_TOGGLE] = (b, draw)
        if fast_mode is not None and not fast_pending:
            hits[FAST_TOGGLE] = b
        bx = b[0]-6*u
    c.text(x0, y0+22*u, 'Límites IA', 15*u, 'semibold')
    updated = c.fit('Actualizado ' + core.fmt_ago(last_refresh, now), 10*u, 'regular', bx-x0)
    c.text(x0, y0+41*u, updated, 10*u, fill=t['sub'])
    # filas
    y = m + head
    for index, r in enumerate(rows):
        control = _row(c, t, u, r, m + side + p * 0.75, y, m + W_ - p * 0.75, rh, now, motion)
        if control is not None:
            name = f"resets:{index}"
            bounds, draw = control
            hits[name] = bounds
            if controls is None:
                draw(c, bounds, hover_btn == name, press_amount if press_btn == name else 0)
            else:
                controls[name] = control
        y += rh + gap
    c.text(m + side + (W_-side) / 2, m + H_ - 17*u, "Clic derecho: opciones  ·  pasá el mouse por la píldora para el detalle",
           9.5 * u, fill=t["faint"], anchor="mm")
    if coord_state is not None:
        coord_views.sidebar(c, t, u, m, m, H_, coord_state, hover_btn, press_btn, press_amount,
                            hits, coord_pending, controls, mode_selection, pending_mode, comm_reveal, comm_layout,
                            expr_position=expr_position, rules_status=coord_rules, applying=coord_applying)
    return c.img, hits, m


def _reset_chip(c, box, hover, amount, *, u, t, card, count, motion):
    left, top, right, bottom = box
    cy = (top + bottom) / 2
    inset = amount * u if motion else 0
    color = t["sub"] if count in ("0", "—") else t["text"]
    fill = solid(card, t["pill_hover"] if hover else t["button"])
    fill = ui.blend(fill, solid(card, ui.with_alpha(t["text"], 55)), amount)
    c.rrect(left+inset, top+inset, right-inset, bottom-inset, (bottom-top)/2-inset, fill=fill)
    _glyph(c, "reset_count", left+12*u, cy, 12*u, color)
    c.text(left+22*u, cy, count, 9.5*u, "semibold", fill=color)


def _row(c, t, u, r, x1, y, x2, rh, now, motion):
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
    name_end = chip[0] - 8*u
    reset = None
    if k == "codex":
        summary = r["data"].get("banked_resets")
        if summary is None:
            count = "—"
        else:
            entries, remaining = _reset_inventory(summary, now)
            count = str(len(entries) + remaining)
        right = name_end
        left = right - 29*u - c.textlen(count, 9.5*u, "semibold")
        reset = (left, chip[1], right, chip[3]), partial(_reset_chip, u=u, t=t, card=card, count=count, motion=motion)
        name_end = left - 8*u
    name = c.fit(a.get("name", "?"), 12.5 * u, "semibold", name_end - nx)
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
    return reset


def _glyph(c, kind, cx, cy, s, color, *, rotation=0):
    w = max(1, int(c.s(1.6 * s / 13)))
    h = s / 2.0
    if kind == 'fast':
        points = ((.16, -1), (-.66, .13), (-.13, .13), (-.24, 1), (.66, -.15), (.12, -.15))
        c.d.polygon([(c.s(cx+x*h), c.s(cy+y*h)) for x, y in points], fill=color)
    elif kind == "reset_count":
        c.circle(cx, cy, h*.84, outline=color, width=max(.8, s*.09))
        c.d.line(c.box(cx, cy-h*.55, cx, cy), fill=color, width=w)
        c.d.line(c.box(cx, cy, cx+h*.36, cy+h*.22), fill=color, width=w)
    elif kind == "back":
        for dy in (-.52, .52):
            c.d.line(c.box(cx-h*.63, cy, cx-h*.11, cy+h*dy), fill=color, width=w)
        c.d.line(c.box(cx-h*.63, cy, cx+h*.66, cy), fill=color, width=w)
    elif kind in ("coord_open", "coord_close"):
        direction = -1 if kind == "coord_open" else 1
        tip = cx+direction*h*.76
        elbow = cx+direction*h*.15
        c.d.line(c.box(cx-direction*h*.76, cy, tip, cy), fill=color, width=w)
        for offset in (-h*.54, h*.54):
            c.d.line(c.box(elbow, cy+offset, tip, cy), fill=color, width=w)
    elif kind == "close":
        c.d.line(c.box(cx - h * 0.7, cy - h * 0.7, cx + h * 0.7, cy + h * 0.7), fill=color, width=w)
        c.d.line(c.box(cx - h * 0.7, cy + h * 0.7, cx + h * 0.7, cy - h * 0.7), fill=color, width=w)
    elif kind == "refresh":
        c.d.arc(c.box(cx-h, cy-h, cx+h, cy+h), start=-60+rotation, end=250+rotation, fill=color, width=w)
        angle = rotation*pi/180
        sine, cosine = sin(angle), cos(angle)
        points = ((.95, -.916), (.35, -1.416), (.4, -.516))
        c.d.polygon([(c.s(cx+h*(x*cosine-y*sine)), c.s(cy+h*(x*sine+y*cosine))) for x, y in points], fill=color)
    elif kind == "gear":
        import math
        for k in range(8):
            a = math.radians(k * 45)
            c.d.line(c.box(cx + h * 0.55 * math.cos(a), cy + h * 0.55 * math.sin(a),
                           cx + h * 0.95 * math.cos(a), cy + h * 0.95 * math.sin(a)), fill=color, width=int(w * 1.6))
        c.circle(cx, cy, h * 0.62, outline=color, width=1.6 * s / 13)
        c.circle(cx, cy, h * 0.22, fill=color)


# ====================================================================== tooltip
def button_tip(text, t, u):
    margin, padding = 4*u, 9*u
    font_px = 10.5*u
    w = C(2, 2, t).textlen(text, font_px, "semibold") + 2*padding
    h = 25*u
    c = C(w+2*margin, h+2*margin, t)
    c.shadow(margin, margin, margin+w, margin+h, 6*u, blur=3*u, alpha=t["shadow"], dy=u)
    background = (*t["panel_bg"][:3], 255)
    c.rrect(margin, margin, margin+w, margin+h, 6*u, fill=background,
            outline=solid(background, t["track"]))
    c.text(margin+padding, margin+h/2, text, font_px, "semibold")
    return c.image(), margin


def anchor_preview(image, theme, progress, *, circular=False):
    if not progress:
        return image
    layer = Image.new('RGBA', image.size)
    x, y = image.size
    alpha = round(210*progress)
    color = (0, 135, 215, alpha) if theme['light'] else (100, 209, 255, alpha)
    radius = (y-3)/2 if circular else min(10, y//2)
    ImageDraw.Draw(layer).rounded_rectangle((1, 1, x-2, y-2), radius=radius,
                                           fill=(*color[:3], round(alpha*.2)), outline=color, width=2)
    return Image.alpha_composite(image, layer)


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
