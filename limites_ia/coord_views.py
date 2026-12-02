"""Indicadores de roles y actividad del Coordinador."""
from dataclasses import dataclass
from functools import lru_cache, partial
from math import cos, sin, pi
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import coord_expression, coord_models, coordinator as coord, ui

ACCOUNT_PAD = 5


def _icon(c, role, x, y, s, color):
    def line(a, b, d, e):
        c.d.line(c.box(x+a*s, y+b*s, x+d*s, y+e*s), fill=color, width=max(1, int(c.s(s*.14))))
    if role == 'think':  # burbuja de pensamiento: dos puntos y un globo (se lee a cualquier tamaño)
        c.circle(x-.36*s, y+.34*s, .09*s, fill=color)
        c.circle(x-.13*s, y+.12*s, .15*s, fill=color)
        c.circle(x+.22*s, y-.20*s, .27*s, outline=color, width=max(.8, s*.12))
    else:  # ejecuta: rayo
        pts = [(.10, -.50), (-.28, .06), (-.02, .06), (-.12, .50), (.30, -.10), (.04, -.10)]
        c.d.polygon([(c.s(x+a*s), c.s(y+b*s)) for a, b in pts], fill=color)
    _ = line


def _brief_chip(c, box, hover, amount, *, u, t, card, label, enabled, muted):
    from .views import solid
    grow = (1.0*u if hover else 0) - .6*u*amount   # crece al pasar el mouse, se hunde al presionar
    x1, y1, x2, y2 = box
    c.rrect(x1 - grow, y1 - grow*.5, x2 + grow, y2 + grow*.5, 9*u,
            fill=solid(card, t['pill_hover'] if hover else t['button']))
    c.text(x1 + 9*u, (y1+y2)/2, label, 9*u, 'semibold', fill=t['text'] if enabled else muted)
    _chevron(c, x2 - 9*u, (y1+y2)/2 + (1.2*u if hover else 0), 3*u, muted)


def _expr_dot(c, box, hover, amount, *, u, t, card, color, on, cx, cy, enabled, knob):
    """Punto del selector: crece al pasar el mouse. El del nivel elegido lo tapa la perilla."""
    from .views import solid
    if knob:
        return
    # El sistema de controles dibuja cada uno en su propio lienzo: usar el centro del recuadro (relativo).
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    r = (3.2 + (1.6 if hover else 0) - .8*amount)*u
    fill = (color if on else solid(card, t['sub'])) if enabled else color
    c.circle(cx, cy, r, fill=fill)
    if on:  # sobre la parte llena: centro hueco para que se vea la posición
        c.circle(cx, cy, r*.42, fill=card)


def _chevron(c, x, y, s, color):
    """Flechita '▾' dibujada (la fuente no trae el carácter y salía un cuadradito)."""
    w = max(1, round(c.s(s*.42)))
    c.d.line([c.s(x-s), c.s(y-s*.45), c.s(x), c.s(y+s*.5), c.s(x+s), c.s(y-s*.45)], fill=color, width=w,
             joint='curve')


def _provider(c, agent, x, y, size, theme, color, base):
    if agent == 'gemini-cli':
        points = [(c.s(x), c.s(y-size/2)), (c.s(x+size/2), c.s(y)),
                  (c.s(x), c.s(y+size/2)), (c.s(x-size/2), c.s(y))]
        c.d.polygon(points, fill=color)
    else:
        c.mark(agent, x, y, size, color, light_bg=theme['light'], bg=base)


MODE_COLORS = {
    'auto': ((126, 88, 0, 255), (255, 220, 87, 255)),
    'on': ((17, 121, 66, 255), (83, 213, 142, 255)),
    'off': ((172, 53, 58, 255), (235, 114, 119, 255)),
}


def _mode_color(mode, light):
    return MODE_COLORS[mode][0 if light else 1]


def state_colors(state, light):
    if state.active:
        return ((0, 151, 193, 255), (36, 92, 227, 255)) if light else (
            (120, 231, 255, 255), (64, 124, 255, 255))
    color = _mode_color(state.mode if state.installed and not state.error else 'off', light)
    return color, color


def _flow(c, x, y, width, h, state, t):
    off = not state.installed or (state.mode == 'off' and not state.active)
    fg = t['faint'] if off else t['text']
    p = h * .48
    thinker, executor = state.pair
    color, target = state_colors(state, t['light'])
    _paint_logo(c, thinker, x+p, y, h*.48, color)
    _icon(c, 'think', x+p*1.96, y+h*.18, h*.27, fg)
    _icon(c, 'execute', x+width-p*1.96, y+h*.18, h*.29, fg)
    _paint_logo(c, executor, x+width-p, y, h*.48, target)
    a, b = x+2.65*p, x+width-2.65*p
    if b <= a:
        return
    sy = y
    stroke = max(1, round(h*.06*c.SS))
    for i in range(18):
        c.d.line(c.box(a+(b-a)*i/18, sy, a+(b-a)*(i+1)/18, sy),
                 fill=ui.blend(color, target, i/17), width=stroke)
    for offset in (-h*.14, h*.14):
        c.d.line(c.box(b-h*.14, sy+offset, b, sy), fill=target, width=stroke)


def _profile_target(c, box, hover, pressed, *, u, t):
    if hover or pressed:
        from .views import solid
        accent = ui.with_alpha(t['text'], 50 + round(50*pressed))
        c.rrect(*box, 6*u, outline=solid(t['panel_bg'], accent), width=u)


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


def _paint_logo(c, agent, x, y, size, color):
    alpha = _logo_mask(agent, max(2, round(c.s(size))))
    pos = round(c.s(x)-alpha.width/2), round(c.s(y)-alpha.height/2)
    c.img.alpha_composite(_color_layer(alpha, color), pos)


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
    thinker, executor = state.pair
    size = min(h*.37, 16*u)
    cx, cy = w*.49, h*.49
    start = cx-size*.31, cy-size*.28
    end = cx+size*.31, cy+size*.28
    front_pos, back_pos = (tuple(c.s(value) for value in center) for center in (start, end))
    extent = max(2, round(c.s(size)))
    front = _placed_logo(thinker, c.img.size, extent, front_pos)
    back = _placed_logo(executor, c.img.size, extent, back_pos)
    padding = max(2, round(c.s(size*.14)))
    footprint = front.point(lambda a: 255 if a >= 35 else 0)
    cut = footprint.filter(ImageFilter.MaxFilter(2*padding+1))
    back = ImageChops.multiply(back, ImageChops.invert(cut))
    primary, secondary = state_colors(state, t['light'])
    surface = c.img.getchannel('A').point(lambda a: 255 if a else 0)
    glow_alpha = 116 if transparent else 78
    for center, color in ((front_pos, primary), (back_pos, secondary)):
        glow = _glow_mask(c.img.size, center, extent*.50, glow_alpha, extent*.24)
        c.img.alpha_composite(_color_layer(ImageChops.multiply(glow, surface), color))
    c.img.alpha_composite(_color_layer(back, secondary))
    # El margen alrededor del logo delantero sólo recorta el logo de atrás (arriba, con `cut`).
    # Transparente: el brillo de atrás sigue visible en ese margen (antes se borraba y "cortaba" el brillo).
    # Opaco: no hay nada detrás que preservar; se rellena con el fondo para separar los logos.
    if not transparent:
        c.img.paste(bg, (0, 0, *c.img.size), cut)
    c.img.alpha_composite(_color_layer(front, primary))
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
    if not transparent:
        side.paste(bg, (0, 0, w, h), clear)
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
COMM_HEADER = 'coord:communication'
COMM_BODY = 'coord:communication-body'
MODE_STRIP = 'coord:mode-strip'
APPLY = 'coord:apply'
ROLES = 'coord:roles'
FOLDERS = 'coord:folders'
EXPRESSION = 'coord:expression'
MODE_ORDER = tuple(coord.MODES)
MODE_HELP = {
    'auto': ('Se coordina sólo cuando pedís', 'trabajar con otro agente.'),
    'on': ('Lee la skill al empezar tareas de varios', 'pasos. Las tareas simples quedan acá.'),
    'off': ('Cada agente trabaja por su cuenta.', 'Las tareas en curso pueden terminar.'),
}


def communication_layout(state, expanded, stats=None):
    if stats is None:
        stats = coord.communication(state)
    header = max(333+52+18, 324+52+18+max(0, min(len(state.tasks), 3)-1)*35)
    body_height = 70+25*len(stats[2]) if stats[2] else 53
    height = header+109+(6+body_height if expanded else 0)
    return header, body_height, height


def _mode_track(c, box, _hover, _amount, *, u, t, selected, enabled, position=None):
    from .views import solid
    left, top, right, bottom = box
    bg = t['panel_bg']
    fill = solid(bg, t['button'])
    c.rrect(*box, (bottom-top)/2, fill=fill, outline=solid(bg, t['track']))
    width = (right-left-6*u)/len(MODE_ORDER)
    index = selected if position is None else position
    x = left+3*u+index*width
    lower = int(index)
    upper = min(len(MODE_ORDER)-1, lower+1)
    accent = ui.blend(_mode_color(MODE_ORDER[lower], t['light']),
                      _mode_color(MODE_ORDER[upper], t['light']), index-lower)
    selection = solid(bg, ui.with_alpha(accent, 46 if t['light'] else 64))
    c.rrect(x, top+3*u, x+width, bottom-3*u, (bottom-top-6*u)/2, fill=selection)
    for i, mode in enumerate(MODE_ORDER):
        nearest = abs(i-index) < .5
        color = _mode_color(mode, t['light']) if nearest else t['text'] if enabled else t['sub']
        c.text(left+3*u+(i+.5)*width, (top+bottom)/2, coord.MODES[mode], 9.5*u,
               'semibold', fill=color, anchor='mm')


def draw_mode_patch(controls, selection):
    return controls.tile(MODE_STRIP, False, 0, position=selection)


def _side_button(c, box, hover, amount, *, u, t, accent, label, enabled):
    from .views import solid
    x1, y1, x2, y2 = box
    bg = t['panel_bg']
    base = solid(bg, t['button'])
    if enabled and hover:
        base = solid(base, t['pill_hover'])
    if enabled and amount:
        base = ui.blend(base, solid(bg, ui.with_alpha(accent, 75)), amount)
    c.rrect(*box, 6*u, fill=base)
    c.text((x1+x2)/2, (y1+y2)/2, label, 10*u, 'semibold',
           fill=t['text'] if enabled else t['sub'], anchor='mm')


def _comm_header(c, box, hover, amount, *, u, t, stats, opened, reveal=None):
    from .views import solid
    left, top, right, bottom = box
    bg = t['panel_bg']
    accent = (0, 87, 176, 255) if t['light'] else (101, 184, 255, 255)
    base = solid(bg, t['pill_hover'] if hover else t['button'])
    c.rrect(*box, 7*u, fill=ui.blend(base, solid(bg, ui.with_alpha(accent, 55)), amount))
    cy = (top+bottom)/2
    c.text(left+10*u, cy, 'Comunicación entre IAs', 10*u, 'semibold')
    count, _, _ = stats
    if count:
        c.text(right-27*u, cy, str(count), 9*u, 'semibold', fill=accent, anchor='rm')
    angle = pi*(opened if reveal is None else reveal)
    cx = right-13*u
    points = [(c.s(cx+x*u*cos(angle)-y*u*sin(angle)), c.s(cy+x*u*sin(angle)+y*u*cos(angle)))
              for x, y in ((-3.5,-1.6), (0,2.0), (3.5,-1.6))]
    c.d.line(points, fill=t['sub'], width=max(1, round(c.s(1.3))), joint='curve')


def _usage_number(n):
    return f'{n:,}'.replace(',', '.') if n is not None else '—'


def _comm_body(c, box, _hover, _amount, *, u, t, stats, initial, reveal=None):
    from .views import solid
    reveal = initial if reveal is None else reveal
    if not reveal:
        return
    x1, y1, x2, y2 = box
    bg = t['panel_bg']
    card = ui.blend(bg, solid(bg, t['card']), reveal)
    color = ui.blend(bg, t['text'], reveal)
    muted = ui.blend(bg, t['sub'], reveal)
    x, right = x1+10*u, x2-10*u
    c.rrect(x1, y1, x2, y2, 7*u, fill=card)
    # Entra desde arriba unos píxeles y aparece con el giro del chevrón.
    y = y1+(13-5*(1-reveal))*u
    count, words, agents = stats
    if not agents:
        c.text(x, y, 'Todavía no hay datos de intercambio.', 9.5*u, 'semibold', fill=color)
        c.text(x, y+17*u, 'La actividad nueva aparece acá.', 9.3*u, fill=muted)
        return
    summary = f'{_usage_number(count)} mensajes · {_usage_number(words)} palabras'
    c.text(x, y, summary, 10*u, 'semibold', fill=color)
    c.text(x, y+17*u, 'Aporte por palabras enviadas', 9.2*u, fill=muted)
    for i, (name, contribution, tokens) in enumerate(agents):
        baseline = y+(36+i*25)*u
        percentage = f'{100*contribution/words:.0f}%' if words else '—'
        detail = f'{percentage} · {_usage_number(contribution)} pal.'
        space = right-x-c.textlen(detail, 9.4*u, 'semibold')-8*u
        c.text(x, baseline, c.fit(name, 9.4*u, 'semibold', space), 9.4*u,
               'semibold', fill=color)
        c.text(right, baseline, detail, 9.4*u, 'semibold', fill=color, anchor='rm')
        c.text(x, baseline+11*u, f'{_usage_number(tokens)} tokens registrados' if tokens is not None
               else 'Tokens no informados', 8.2*u, fill=muted)
    c.text(x, y2-11*u, 'Tokens incluyen contexto y trabajo.', 8.4*u, fill=muted)


INSTALL = 'coord:install'


def _install_button(c, box, hover, pressed, *, u, t):
    x1, y1, x2, y2 = box
    inset = pressed * u
    color = (0, 78, 162, 255) if t['light'] else (31, 103, 194, 255)
    if hover:
        color = ui.blend(color, (87, 165, 255, 255), .24)
    c.rrect(x1+inset, y1+inset, x2-inset, y2-inset, 8*u, fill=color)
    c.text((x1+x2)/2, (y1+y2)/2, 'Instalar skill', 11*u, 'semibold',
           fill=(255, 255, 255, 255), anchor='mm')


def _install_overlay(c, t, u, bounds, hits, controls, hover, press, amount):
    x1, y1, x2, y2 = bounds
    region = tuple(round(coord) for coord in c.box(*bounds))
    underlay = c.img.crop(region).filter(ImageFilter.GaussianBlur(c.s(5*u)))
    tint = Image.new('RGBA', underlay.size, ui.with_alpha(t['panel_bg'], 172))
    blur = Image.alpha_composite(underlay, tint)
    mask = Image.new('L', blur.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, blur.width-1, blur.height-1), radius=c.s(8*u), fill=255)
    c.img.paste(blur, region[:2], mask)
    cx, cy = (x1+x2)/2, (y1+y2)/2
    button = cx-63*u, cy-15*u, cx+63*u, cy+15*u
    draw = partial(_install_button, u=u, t=t)
    hits[INSTALL] = button
    if controls is None:
        draw(c, button, hover == INSTALL, amount if press == INSTALL else 0)
    else:
        controls[INSTALL] = (button, draw)
    c.text(cx, cy+32*u, 'Activá los controles del Coordinador', 9.5*u, anchor='mm')


def _expression(c, box, _hover, _amount, *, u, t, card, accent, picker, chip_label,
                position, active_level=None, chip_hover=False, chip_press=0):
    from .views import solid
    x1, top, x2, _ = box
    left, right = x1+7*u, x2-7*u
    muted = t['sub']
    level = min(5, max(1, round(position)))
    name = coord_expression.LEVELS[level][0]
    c.text(left, top+12*u, 'Expresividad', 9*u, fill=muted)
    c.text(left+c.textlen('Expresividad ', 9*u), top+12*u, name, 9*u, 'semibold', fill=accent if picker else muted)
    width = c.textlen(chip_label, 9*u, 'semibold')+26*u
    chip = (right-width, top+3*u, right, top+21*u)
    _brief_chip(c, chip, chip_hover, chip_press, u=u, t=t, card=card, label=chip_label, enabled=picker, muted=muted)
    sy = top+36*u
    color = accent if picker else muted
    c.rrect(left, sy-2*u, right, sy+2*u, 2*u, fill=solid(card, t['track']))
    step = (right-left)/4
    knob = left+step*(position-1)
    if knob > left:
        c.rrect(left, sy-2*u, knob, sy+2*u, 2*u, fill=color)
    for i in range(1, 6):
        cx = left+step*(i-1)
        if abs(cx-knob) < 6*u:
            continue
        cell = (cx-step/2, sy-10*u, cx+step/2, sy+10*u)
        _expr_dot(c, cell, i == active_level, 0, u=u, t=t, card=card, color=color, on=cx < knob,
                  cx=cx, cy=sy, enabled=picker, knob=False)
    c.circle(knob, sy, 6*u, fill=color)
    c.circle(knob, sy, 2.4*u, fill=card)
    detail = coord_expression.LEVEL_DETAIL[level]
    c.text(left, top+56*u, c.fit(detail, 8.6*u, 'regular', right-left), 8.6*u, fill=muted)


def sidebar(c, t, u, x, y, h, state, hover, press, amount, hits, pending, controls=None,
            selection=None, pending_mode=None, comm_reveal=0, comm_layout=False, expr_position=None,
            rules_status=None, applying=False):
    from .views import solid
    x1, x2 = x+16*u, x+(SIDE_WIDTH-16)*u
    bg = t['panel_bg']
    accent = (0, 87, 176, 255) if t['light'] else (101, 184, 255, 255)
    muted = t['sub']
    c.d.line(c.box(x+SIDE_WIDTH*u, y+12*u, x+SIDE_WIDTH*u, y+h-12*u),
             fill=solid(bg, t['track']), width=max(1, round(c.SS*u)))
    c.text(x1, y+21*u, 'Coordinador', 15*u, 'semibold')
    availability = ('Skill no instalada' if not state.installed else 'Guardando…' if pending else
                    'Configuración no disponible' if state.error else
                    'En curso' if state.active else 'Sin actividad')
    c.text(x2, y+22*u, availability, 10*u, 'semibold',
           fill=state_colors(state, t['light'])[0], anchor='rm')

    def button(key, label, bx, by, width, *, available=None):
        box = bx, by, bx+width, by+26*u
        enabled = not pending and (state.installed if available is None else available)
        draw = partial(_side_button, u=u, t=t, accent=accent, label=label, enabled=enabled)
        if controls is None:
            draw(c, box, key == hover, amount if key == press else 0)
        else:
            controls[key] = (box, draw)
        if enabled:
            hits[key] = box

    bottom = y+h
    button(ROLES, 'Roles…', x1, y+37*u, x2-x1)
    y += 31*u
    card = solid(bg, t['card'])
    c.rrect(x1, y+42*u, x2, y+(120+52+18)*u, 8*u, fill=card)
    think, execute = state.pair
    left, right = x1+11*u, x2-11*u
    _flow(c, left, y+63*u, right-left, 34*u, state, t)
    c.text(left, y+89*u, coord.AGENTS[think], 10*u, 'semibold')
    c.text(right, y+89*u, coord.AGENTS[execute], 10*u, 'semibold', anchor='rm')
    picker = state.installed and not state.error
    # debajo de cada nombre: modelo y nivel de razonamiento (lo elegido o el predeterminado del agente)
    half = (right-left)/2 - 10*u
    for agent, xx, anchor in ((think, left, 'lm'), (execute, right, 'rm')):
        prof, _default = state.effective_profile(agent)
        label = c.fit(coord_models.describe(prof), 9*u, 'regular', half - (12*u if picker else 0))
        if anchor == 'lm':
            c.text(xx, y+105*u, label, 9*u, fill=muted)
            if picker:
                _chevron(c, xx + c.textlen(label, 9*u) + 6*u, y+105*u, 3.2*u, muted)
        else:
            if picker:
                _chevron(c, xx - 3*u, y+105*u, 3.2*u, muted)
            c.text(xx - (11*u if picker else 0), y+105*u, label, 9*u, fill=muted, anchor='rm')
    if picker and not pending:
        draw = partial(_profile_target, u=u, t=t)
        for role, agent, outer, inner in (('think', think, x1+4*u, x1+99*u),
                                          ('execute', execute, x2-99*u, x2-4*u)):
            key = f'coord:profile:{role}:{agent}'
            box = (outer, y+46*u, inner, y+114*u)
            hits[key] = box
            if controls is None:
                draw(c, box, key == hover, amount if key == press else 0)
            else:
                controls[key] = (box, draw)
    c.d.line(c.box(left, y+118*u, right, y+118*u), fill=solid(card, t['track']), width=max(1, round(c.SS*u*.8)))
    pos = float(expr_position) if expr_position is not None else float(state.expressiveness)
    chip_label = c.fit('Automático' if state.brief_profile == coord_expression.AUTO else state.brief_label,
                       9*u, 'semibold', 84*u)
    cw = c.textlen(chip_label, 9*u, 'semibold') + 26*u
    chip = (right - cw, y+123*u, right, y+141*u)
    box = (left-7*u, y+120*u, right+7*u, y+184*u)
    draw = partial(_expression, u=u, t=t, card=card, accent=accent, picker=picker, chip_label=chip_label, position=pos)
    if controls is None:
        draw(c, box, False, 0, chip_hover=hover == 'coord:brief', chip_press=amount if press == 'coord:brief' else 0)
    else:
        controls[EXPRESSION] = (box, draw)
    if picker and not pending:
        hits['coord:brief'] = chip
        if controls is not None:
            controls['coord:brief'] = (chip, None)
        step = (right-left)/4
        for i in range(1, 6):
            cx = left+step*(i-1)
            half_step = step/2
            cell = (max(x1, cx-half_step), y+146*u, min(x2, cx+half_step), y+166*u)
            key = f'coord:expr:{i}'
            hits[key] = cell
            if controls is not None:
                controls[key] = (cell, None)

    enabled = state.installed and not pending
    track = (x1, y+202*u, x2, y+235*u)
    width = (x2-x1-6*u)/len(MODE_ORDER)
    for i, mode in enumerate(MODE_ORDER):
        item = 'coord:'+mode
        cell = (x1+3*u+i*width, track[1], x1+3*u+(i+1)*width, track[3])
        if enabled:
            hits[item] = cell
        if controls is not None and state.installed:
            controls[item] = (cell, None)  # zona de interacción de la ranura compartida
    chosen = MODE_ORDER.index(state.mode) if selection is None else selection
    draw = partial(_mode_track, u=u, t=t, enabled=enabled, selected=chosen)
    if controls is None or not state.installed:
        draw(c, track, False, 0)
    else:
        controls[MODE_STRIP] = (track, draw)

    if pending_mode:
        prefix = f'{coord.MODES[pending_mode]} · Guardando'
        description = MODE_HELP[pending_mode]
    else:
        prefix = coord.MODES[state.mode]
        description = MODE_HELP[state.mode]
    mode_color = _mode_color(pending_mode or state.mode, t['light']) if state.installed and not state.error else muted
    c.text(x1, y+253*u, prefix, 10.5*u, 'semibold', fill=mode_color)
    for i, line in enumerate(description):
        c.text(x1, y+(269+i*13)*u, c.fit(line, 10*u, 'regular', x2-x1), 10*u, fill=muted)
    if not state.installed:
        _install_overlay(c, t, u, (x1, y+42*u, x2, y+290*u), hits, controls, hover, press, amount)
    active_tasks = sum(task.status == 'running' for task in state.tasks)
    activity = f'Tareas · {active_tasks} en curso' if active_tasks else 'Tareas recientes'
    c.text(x1, y+310*u, activity, 11*u, 'semibold', fill=accent if state.active else t['text'])
    if not state.tasks:
        c.text(x1, y+334*u, 'Todavía no hay actividad.', 10*u, fill=muted)
        if not state.folders:
            c.text(x1, y+350*u, 'Agregá carpetas para ver el historial.', 9.5*u, fill=muted)
    for i, task in enumerate(state.tasks[:3]):
        row = y+(331+i*35)*u
        key = 'coord:task:'+task.id
        box = x1, row-10*u, x2, row+23*u
        draw = partial(_task_row, u=u, t=t, accent=accent, task=task)
        hits[key] = box
        if controls is None:
            draw(c, box, key == hover, amount if key == press else 0)
        else:
            controls[key] = (box, draw)
    stats = coord.communication(state)
    offset, height, _ = communication_layout(state, comm_layout, stats)
    button(FOLDERS, 'Carpetas…', x1, y+(offset-33)*u, x2-x1, available=True)
    header = (x1, y+offset*u, x2, y+(offset+28)*u)
    body = (x1, y+(offset+34)*u, x2, y+(offset+34+height)*u)
    draw_header = partial(_comm_header, u=u, t=t, stats=stats, opened=comm_reveal)
    draw_body = partial(_comm_body, u=u, t=t, stats=stats, initial=comm_reveal)
    hits[COMM_HEADER] = header
    if controls is None:
        draw_header(c, header, hover == COMM_HEADER, amount if press == COMM_HEADER else 0)
        if comm_layout:
            draw_body(c, body, False, 0)
    else:
        controls[COMM_HEADER] = (header, draw_header)
        if comm_layout:
            controls[COMM_BODY] = (body, draw_body)

    targets, applied = rules_status or ((), ())
    if not applied:
        label = 'No aplicada'
    elif len(applied) < len(targets):
        label = f'Aplicada a {len(applied)} de {len(targets)} agentes'
    else:
        count = len(applied)
        label = f"Aplicada a {count} {'agente' if count == 1 else 'agentes'}"
    foot = bottom-40*u
    c.text(x1, foot+6*u, 'Skill Coordinador', 9.5*u, 'semibold', fill=t['text'])
    c.text(x1, foot+20*u, label, 9.5*u, fill=muted)
    if applying or not applied or len(applied) < len(targets):
        button(APPLY, 'Aplicando…' if applying else 'Aplicar', x2-72*u, foot, 72*u, available=bool(targets))


def _task_row(c, box, hovered, pressed, *, u, t, accent, task):
    from .views import solid
    x1, y1, x2, y2 = box
    if hovered or pressed:
        c.rrect(*box, 6*u, fill=solid(t['panel_bg'], t['card']))
    left, right = x1+5*u, x2-19*u
    latest = task.attempts[0]
    heading = task.title or latest.id
    heading = heading.removeprefix('Coordinador: ')
    status = coord.STATES[task.status]
    heading = c.fit(heading, 10*u, 'semibold', right-left-c.textlen(status, 9*u)-8*u)
    c.text(left, y1+10*u, heading, 10*u, 'semibold')
    c.text(right, y1+10*u, status, 9*u, fill=accent if task.status == 'running' else t['sub'], anchor='rm')
    roles = sorted(task.attempts, key=lambda run: run.role != 'consult')
    agents = ' → '.join(dict.fromkeys(coord.AGENTS[run.agent] for run in roles))
    detail = f'{agents} · {latest.project}'
    c.text(left, y1+25*u, c.fit(detail, 9*u, 'regular', right-left), 9*u, fill=t['sub'])
    c.text(x2-5*u, (y1+y2)/2, '›', 13*u, fill=t['sub'], anchor='rm')
