"""Indicadores de roles y actividad del Coordinador."""
from dataclasses import dataclass
from functools import lru_cache, partial
from math import sin, pi
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import coordinator as coord, ui

ACCOUNT_PAD = 5


def _icon(c, role, x, y, s, color):
    def line(a, b, d, e):
        c.d.line(c.box(x+a*s, y+b*s, x+d*s, y+e*s), fill=color, width=max(1, int(c.s(s*.14))))
    if role == 'think':
        for side in (-1, 1):
            c.circle(x+side*.23*s, y-.15*s, .27*s, fill=color)
            c.circle(x+side*.23*s, y+.17*s, .24*s, fill=color)
        line(0, -.42, 0, .42)
    else:
        line(-.38, .39, .23, -.22)
        line(-.15, -.43, .45, .15)
        line(-.28, -.31, .32, .29)


def _provider(c, agent, x, y, size, theme, color, base):
    if agent == 'gemini-cli':
        points = [(c.s(x), c.s(y-size/2)), (c.s(x+size/2), c.s(y)),
                  (c.s(x), c.s(y+size/2)), (c.s(x-size/2), c.s(y))]
        c.d.polygon(points, fill=color)
    else:
        c.mark(agent, x, y, size, color, light_bg=theme['light'], bg=base)


def state_colors(state, light):
    if state.active:
        return ((0, 151, 193, 255), (36, 92, 227, 255)) if light else (
            (120, 231, 255, 255), (64, 124, 255, 255))
    if state.installed and state.mode != 'off' and not state.error:
        color = (17, 121, 66, 255) if light else (83, 213, 142, 255)
    else:
        color = (172, 53, 58, 255) if light else (235, 114, 119, 255)
    return color, color


def _flow(c, x, y, width, h, state, t):
    off = not state.installed or (state.mode == 'off' and not state.active)
    fg = t['faint'] if off else t['text']
    p = h * .48
    base = t['panel_bg']
    thinker, executor = state.pair
    _provider(c, thinker, x+p, y, h*.48, t, fg, base)
    _icon(c, 'think', x+p*1.96, y+h*.18, h*.27, fg)
    _icon(c, 'execute', x+width-p*1.96, y+h*.18, h*.29, fg)
    _provider(c, executor, x+width-p, y, h*.48, t, fg, base)
    a, b = x+2.65*p, x+width-2.65*p
    if b <= a:
        return
    color, target = state_colors(state, t['light'])
    sy = y
    stroke = max(1, round(h*.06*c.SS))
    for i in range(18):
        c.d.line(c.box(a+(b-a)*i/18, sy, a+(b-a)*(i+1)/18, sy),
                 fill=ui.blend(color, target, i/17), width=stroke)
    for offset in (-h*.14, h*.14):
        c.d.line(c.box(b-h*.14, sy+offset, b, sy), fill=target, width=stroke)


@lru_cache(maxsize=32)
def _logo_mask(agent, extent):
    # El cuadro de un PNG puede tener márgenes distintos por marca. Medir la
    # tinta, en lugar del tamaño del archivo, iguala el peso de los dos logos.
    logo = ui.Canvas(64, 64)
    _provider(logo, agent, 32, 32, 52, {'light': False}, (255, 255, 255, 255), None)
    alpha = logo.img.getchannel('A')
    bounds = alpha.point(lambda a: 255 if a >= 28 else 0).getbbox()
    if bounds is None:
        return Image.new('L', (extent, extent))
    alpha = alpha.crop(bounds)
    factor = extent/max(alpha.size)
    return alpha.resize(tuple(max(1, round(k*factor)) for k in alpha.size), Image.LANCZOS)


def _placed_logo(agent, size, extent, center):
    logo = _logo_mask(agent, extent)
    mask = Image.new('L', size)
    mask.paste(logo, tuple(round(v-d/2) for v, d in zip(center, logo.size)))
    return mask


def _color_layer(mask, color):
    layer = Image.new('RGBA', mask.size, color)
    layer.putalpha(mask)
    return layer


def _glow_mask(size, center, radius, alpha, blur):
    x, y = center
    mask = Image.new('L', size)
    ImageDraw.Draw(mask).ellipse((x-radius, y-radius, x+radius, y+radius), fill=alpha)
    return mask.filter(ImageFilter.GaussianBlur(blur))


@dataclass(frozen=True)
class PillGlow:
    start: tuple[float, float]
    end: tuple[float, float]
    start_color: tuple[int, int, int, int]
    end_color: tuple[int, int, int, int]
    clip: Image.Image
    radius: float


def attach_pill(base, t, u, state, layout, phase=None):
    h = base.height if layout == 'horizontal' else max(24, round(32*u))
    w = max(round(29*u), h) if layout == 'horizontal' else base.width
    c = ui.Canvas(w, h)
    transparent = t['name'] == 'win11'
    bg = t['pill_bg'] if transparent or layout == 'horizontal' else t['panel_bg']
    if not transparent:
        bg = (*bg[:3], 255)
    c.rrect(0, 0, w-1, h-1, min(6*u, h/2), fill=bg, outline=t['pill_border'])
    if layout != 'horizontal':
        c.d.line(c.box(w*.1, 1, w*.9, 1), fill=t['sub'], width=1)
    thinker, executor = state.pair
    size = min(h*.46, 20*u)
    cx, cy = w*.49, h*.49
    start = cx-size*.31, cy-size*.28
    end = cx+size*.31, cy+size*.28
    front_pos, back_pos = (tuple(c.s(value) for value in center) for center in (start, end))
    extent = max(2, round(c.s(size)))
    front = _placed_logo(thinker, c.img.size, extent, front_pos)
    back = _placed_logo(executor, c.img.size, extent, back_pos)
    padding = max(2, round(c.s(h*.066)))
    footprint = front.point(lambda a: 255 if a >= 35 else 0)
    cut = footprint.filter(ImageFilter.MaxFilter(2*padding+1))
    back = ImageChops.multiply(back, ImageChops.invert(cut))
    primary, secondary = state_colors(state, t['light'])
    surface = c.img.getchannel('A').point(lambda a: 255 if a else 0)
    glow_alpha = 116 if transparent else 78
    for center, color in ((front_pos, primary), (back_pos, secondary)):
        glow = _glow_mask(c.img.size, center, extent*.50, glow_alpha, extent*.24)
        c.img.alpha_composite(_color_layer(ImageChops.multiply(glow, surface), color))
    back_ink = ui.blend(t['sub'], t['text'], .35)
    if state.active:
        back_ink = ui.blend(back_ink, secondary, .26)
    c.img.alpha_composite(_color_layer(back, back_ink))
    c.img.paste((0, 0, 0, 0) if transparent else bg, (0, 0, *c.img.size), cut)
    front_ink = ui.blend(t['text'], primary, .18) if state.active else t['text']
    c.img.alpha_composite(_color_layer(front, front_ink))
    c.d = ImageDraw.Draw(c.img, 'RGBA')
    rx, ry = cx+size*.64, cy-size*.51
    r = max(1.3, min(2, h*.053))
    if not state.active and state.installed and not state.error and state.mode == 'auto':
        c.circle(rx, ry, r, outline=primary, width=max(.85, .75*u))
    else:
        c.circle(rx, ry, r, fill=primary)
    side = c.image()
    # Mantener la franja libre aun ante el supermuestreo y el brillo en movimiento.
    gap = ImageChops.subtract(cut, front).resize(side.size, Image.Resampling.BOX)
    clear = gap.point(lambda a: 255 if a >= 192 else 0)
    side.paste((0, 0, 0, 0) if transparent else bg, (0, 0, w, h), clear)
    activity = None
    if state.active:
        clip = ImageChops.multiply(ImageChops.invert(gap), ImageChops.invert(clear))
        clip = ImageChops.multiply(clip, surface.resize(side.size, Image.Resampling.BOX))
        activity = PillGlow(start, end, primary, secondary, clip, size*.46)
    size = (base.width+w, h) if layout == 'horizontal' else (w, base.height+h)
    offset = (base.width, 0) if layout == 'horizontal' else (0, base.height)
    combined = Image.new('RGBA', size)
    combined.alpha_composite(base)
    combined.alpha_composite(side, offset)
    if layout == 'horizontal':
        logos = ImageChops.lighter(back, front)
        logo_box = logos.getbbox()
        ring_right = base.width-(ACCOUNT_PAD+1+t['ring_w']/2)*u
        logos_left = base.width+(logo_box[0]/c.SS if logo_box else w/2)
        separator = round((ring_right+logos_left)/2)
        ImageDraw.Draw(combined, 'RGBA').line((separator, round(h*.27), separator, round(h*.73)),
                                               fill=t['faint'], width=1)
    bounds = (*offset, size[0], size[1])
    if activity is not None and phase is not None:
        combined = activity_frame(combined, bounds, activity, phase)
    return combined, bounds, activity


def activity_frame(base, bounds, activity, phase):
    """Halo pequeño que va del pensador al ejecutor sin redibujar los logos."""
    progress = phase % 1.0
    x = activity.start[0] + (activity.end[0]-activity.start[0])*progress
    y = activity.start[1] + (activity.end[1]-activity.start[1])*progress
    color = ui.blend(activity.start_color, activity.end_color, progress)
    intensity = round(196*sin(pi*progress)**.65)
    halo = _glow_mask(activity.clip.size, (x, y), activity.radius, intensity, activity.radius*.55)
    result = base.copy()
    result.alpha_composite(_color_layer(ImageChops.multiply(halo, activity.clip), color), bounds[:2])
    return result


SIDE_WIDTH = 250
SIDE_MIN_H = 350


def _side_button(c, box, hover, amount, *, u, t, accent, label, selected, enabled):
    from .views import solid
    x1, y1, x2, y2 = box
    bg = t['panel_bg']
    base = solid(bg, ui.with_alpha(accent, 44)) if selected else solid(bg, t['button'])
    if enabled and hover:
        base = solid(base, t['pill_hover'])
    if enabled and amount:
        base = ui.blend(base, solid(bg, ui.with_alpha(accent, 75)), amount)
    c.rrect(*box, 6*u, fill=base)
    c.text((x1+x2)/2, (y1+y2)/2, label, 10*u, 'semibold',
           fill=accent if selected else t['text'] if enabled else t['sub'], anchor='mm')


def sidebar(c, t, u, x, y, h, state, hover, press, amount, hits, pending, controls=None):
    from .views import solid
    x1, x2 = x+16*u, x+(SIDE_WIDTH-16)*u
    bg = t['panel_bg']
    accent = (0, 87, 176, 255) if t['light'] else (101, 184, 255, 255)
    muted = t['sub']
    c.d.line(c.box(x+SIDE_WIDTH*u, y+12*u, x+SIDE_WIDTH*u, y+h-12*u),
             fill=solid(bg, t['track']), width=max(1, round(c.SS*u)))
    c.text(x1, y+21*u, 'Coordinador', 15*u, 'semibold')
    availability = ('Skill no instalada' if not state.installed else 'Guardando…' if pending else
                    'Configuración no disponible' if state.error else coord.MODES[state.mode])
    c.text(x2, y+22*u, availability, 10*u, 'semibold',
           fill=state_colors(state, t['light'])[0], anchor='rm')
    card = solid(bg, t['card'])
    c.rrect(x1, y+42*u, x2, y+120*u, 8*u, fill=card)
    think, execute = state.pair
    left, right = x1+11*u, x2-11*u
    _flow(c, left, y+63*u, right-left, 34*u, state, t)
    c.text(left, y+89*u, coord.AGENTS[think], 10*u, 'semibold')
    c.text(right, y+89*u, coord.AGENTS[execute], 10*u, 'semibold', anchor='rm')
    c.text(left, y+105*u, 'Piensa', 9*u, fill=muted)
    c.text(right, y+105*u, 'Ejecuta', 9*u, fill=muted, anchor='rm')

    def button(key, label, bx, by, width, selected=False):
        box = bx, by, bx+width, by+26*u
        enabled = not pending and (state.installed or key == 'coord:settings')
        draw = partial(_side_button, u=u, t=t, accent=accent, label=label, selected=selected, enabled=enabled)
        if controls is None:
            draw(c, box, key == hover, amount if key == press else 0)
        else:
            controls[key] = (box, draw)
        if enabled:
            hits[key] = box

    width = (x2-x1-8*u)/3
    for i, (mode, label) in enumerate(coord.MODES.items()):
        button('coord:'+mode, label, x1+i*(width+4*u), y+132*u, width, state.mode == mode)
    button('coord:settings', 'Roles y carpetas…', x1, y+168*u, x2-x1)
    activity = f'Actividad · {state.active} en curso' if state.active else 'Actividad reciente'
    c.text(x1, y+211*u, activity, 11*u, 'semibold', fill=accent if state.active else t['text'])
    if not state.runs:
        empty = 'Agregá una carpeta de trabajo' if not state.folders else 'No hay corridas en las carpetas'
        c.text(x1, y+236*u, empty, 10*u, fill=muted)
    for i, run in enumerate(state.runs):
        row = y+(235+i*39)*u
        heading = ('Pensar · ' if run.role == 'consult' else 'Ejecutar · ') + coord.AGENTS[run.agent]
        label = coord.STATES[run.status]
        heading = c.fit(heading, 10*u, 'semibold', x2-x1-c.textlen(label, 9*u)-8*u)
        c.text(x1, row, heading, 10*u, 'semibold')
        c.text(x2, row, label, 9*u, fill=accent if run.status == 'running' else muted, anchor='rm')
        project = c.fit(f'{run.project} · {run.id}', 9*u, 'regular', x2-x1)
        c.text(x1, row+15*u, project, 9*u, fill=muted)
