"""Indicadores de roles y actividad del Coordinador."""
from functools import partial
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


def _flow(c, x, y, width, h, state, t, phase):
    off = not state.installed or (state.mode == 'off' and not state.active)
    fg = t['faint'] if off else t['text']
    accent = (0, 94, 202, 255) if t['light'] else (101, 184, 255, 255)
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
    color = accent if state.active else t['faint']
    sy = y
    stroke = max(1, round(h*.06*c.SS))
    c.d.line(c.box(a, sy, b, sy), fill=color, width=stroke)
    if phase is not None and state.active:
        center = (phase % 1.0)*1.8-.4
        for i in range(24):
            f = i/24
            light = max(0.0, 1-abs(f-center)/.28)
            if light:
                c.d.line(c.box(a+(b-a)*f, sy, a+(b-a)*(i+1)/24, sy),
                         fill=ui.blend(accent, (220, 242, 255, 255), light),
                         width=stroke+max(1, int(stroke*light)))
    for offset in (-h*.14, h*.14):
        c.d.line(c.box(b-h*.14, sy+offset, b, sy), fill=color, width=stroke)


def attach_pill(base, t, u, state, layout, phase=None):
    h = base.height if layout == 'horizontal' else max(24, round(32*u))
    w = max(round(29*u), h) if layout == 'horizontal' else base.width
    c = ui.Canvas(w, h)
    transparent = t['name'] == 'win11'
    bg = t['pill_bg'] if layout == 'horizontal' else t['panel_bg']
    if not transparent:
        bg = (*bg[:3], 255)
    c.rrect(0, 0, w-1, h-1, min(6*u, h/2), fill=bg, outline=t['pill_border'])
    if layout != 'horizontal':
        c.d.line(c.box(w*.1, 1, w*.9, 1), fill=t['sub'], width=1)
    thinker, executor = state.pair
    size = min(h*.55, 21*u)
    cx, cy = w*.5, h*.47
    foreground = t['text'] if state.installed and state.mode != 'off' or state.active else t['sub']
    back, front = ui.Canvas(w, h), ui.Canvas(w, h)
    _provider(back, executor, cx+size*.25, cy-size*.16, size, t, t['sub'], None)
    _provider(front, thinker, cx-size*.23, cy+size*.12, size, t, foreground, None)
    mask = front.img.getchannel('A').filter(ImageFilter.MaxFilter(2*max(1, round(u*c.SS))+1))
    back.img.putalpha(ImageChops.multiply(back.img.getchannel('A'), ImageChops.invert(mask)))
    c.img.alpha_composite(back.img)
    if not transparent:
        c.img.paste(bg, (0, 0, *c.img.size), mask)
    c.img.alpha_composite(front.img)
    c.d = ImageDraw.Draw(c.img, 'RGBA')
    dot = (0, 100, 205, 255) if t['light'] else (101, 184, 255, 255)
    rx, ry = cx+size*.46, cy+size*.45
    if state.installed and state.mode == 'auto':
        c.circle(rx, ry, max(1.25, 1.45*u), outline=dot, width=max(.65, .75*u))
    else:
        color = dot if state.installed and state.mode == 'on' else t['faint']
        c.circle(rx, ry, max(1.25, 1.45*u), fill=color)
    side = c.image()
    size = (base.width+w, h) if layout == 'horizontal' else (w, base.height+h)
    offset = (base.width, 0) if layout == 'horizontal' else (0, base.height)
    combined = Image.new('RGBA', size)
    combined.alpha_composite(base)
    combined.alpha_composite(side, offset)
    if layout == 'horizontal':
        logos = ImageChops.lighter(back.img.getchannel('A'), front.img.getchannel('A'))
        logo_box = logos.getbbox()
        ring_right = base.width-(ACCOUNT_PAD+1+t['ring_w']/2)*u
        logos_left = base.width+(logo_box[0]/c.SS if logo_box else w/2)
        separator = round((ring_right+logos_left)/2)
        ImageDraw.Draw(combined, 'RGBA').line((separator, round(h*.27), separator, round(h*.73)),
                                               fill=t['faint'], width=1)
    bounds = (*offset, size[0], size[1])
    if state.active:
        combined = activity_frame(combined, bounds, t['light'], phase)
    return combined, bounds


def activity_frame(base, bounds, light, phase):
    """Borde azul de la corrida. Sólo toca unos píxeles de la píldora ya dibujada."""
    result = base.copy()
    x1, y1, x2, y2 = bounds
    center = (x1+x2)//2
    span = min(x2-x1-8, y2-y1-8)
    left, right = center-span//2, center+span//2
    blue = (0, 94, 202, 255) if light else (75, 166, 255, 255)
    d = ImageDraw.Draw(result)
    line_y = y2-3
    d.line((left, line_y, right, line_y), fill=blue, width=2)
    if phase is not None:
        peak = (phase % 1)*1.6-.3
        for x in range(left, right+1):
            f = (x-left)/max(1, right-left)
            gain = max(0, 1-abs(f-peak)/.28)
            if gain:
                d.line((x, line_y-1, x, line_y), fill=ui.blend(blue, (224, 243, 255, 255), gain))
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
           fill=accent if state.installed and state.mode != 'off' else muted, anchor='rm')
    card = solid(bg, t['card'])
    c.rrect(x1, y+42*u, x2, y+120*u, 8*u, fill=card)
    think, execute = state.pair
    left, right = x1+11*u, x2-11*u
    _flow(c, left, y+63*u, right-left, 34*u, state, t, None)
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
