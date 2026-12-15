"""Prueba real Win32 sin mover el cursor, sin logins, sin escribir configuración personal.
Ejecutar con Python 3.13 desde Windows: python tests/windows_smoke.py [directorio-resultados]
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageChops, ImageGrab
from limites_ia import app, coord_chat, coord_models, coord_signal, coordinator, coord_views, core, ui, views
from limites_ia.usage_ledger import Ledger

# Evita que el IPC de prueba se cruce con el widget que usa la persona.
coord_signal.WINDOW_TITLE += f'.test.{os.getpid()}'

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix='limites-test-'))
out.mkdir(parents=True, exist_ok=True)
os.environ["AGENT_COORD_HOME"] = str(out / "skill")
skill_config = Path(os.environ["AGENT_COORD_HOME"]) / "config.json"
skill_config.parent.mkdir(exist_ok=True)
skill_config.write_text('{"mode":"auto","thinker":"claude","executor":"codex"}', encoding="utf-8")
skill_stub = out / "coord-test.py"
skill_stub.touch()
os.environ["LIMITES_IA_COORD_SCRIPT"] = str(skill_stub)
codex_home = out / "codex-home"
codex_home.mkdir(exist_ok=True)
os.environ["CODEX_HOME"] = str(codex_home)
(codex_home / "models_cache.json").write_text(json.dumps({"models": [
    {"slug": "gpt-prueba-equilibrado", "visibility": "list",
     "supported_reasoning_levels": [{"effort": "medium"}, {"effort": "high"}]},
    {"slug": "gpt-prueba-rapido", "visibility": "list", "supported_reasoning_levels": [{"effort": "low"}]},
]}), encoding="utf-8")
project = out / "Proyecto demo"
run_folder = project / ".coord" / "demo-01"
run_folder.mkdir(parents=True, exist_ok=True)
meta = run_folder / "meta.json"
if meta.exists():
    meta.unlink()
core.CONFIG_DIR = str(out)
core.load_config = lambda: dict(accounts=[], style='win11', opacity=.9, dock=False,
                                position=[30, 50], blur_radius=16, coord_folders=[str(project)])
core.save_config = lambda cfg: None
app.winshell.Tray = lambda *a, **kw: None
app.App.refresh = lambda self, *args, **kwargs: None
a = app.App()
a._usage_ledger = Ledger(str(out / 'uso_historial.jsonl'))
# El cursor real puede entrar o salir de la ventana durante una prueba de hover
# sintético. Conservar la ruta Win32 de clics y el leave tardío inyectado abajo.
native_panel_event = a.panel.on_event
def panel_test_events(kind, x, y):
    if kind not in ('move', 'leave') or (kind, x, y) == ('leave', 7, 0):
        native_panel_event(kind, x, y)
a.panel.on_event = panel_test_events
now = time.time()
a.rows = [dict(account=dict(id=name, name=name, type=kind, color='#10a37f'), data={
    '5h': dict(used_pct=36, resets_at=now+7200, source='exacto', updated_at=now),
    'week': dict(used_pct=62, resets_at=now+3*86400, source='exacto', updated_at=now)})
    for name, kind in [('Codex · Personal','codex'),('Codex · Business','codex'),
                       ('Claude','claude'),('Antigravity · Gemini','antigravity'),
                       ('Antigravity · Claude/GPT','antigravity')]]
a.rows[0]['data']['banked_resets'] = {'count': 2, 'entries': [
    {'type': 'Reset de límites de Codex', 'expires_at': int(now+86400), 'expiration_known': True}]}
a.rows[1]['data']['banked_resets'] = {'count': 0, 'entries': []}
a._rows_loaded = True
a.render_pill()
checks=[]
alphas=[]
original=a.panel.update
def update(*args, **kw):
    original(*args, **kw)
    if a.anim and a.anim[0]=='close':
        alphas.append(a.panel.alpha)
a.panel.update=update
def check(name, condition, **details):
    checks.append(dict(name=name, passed=bool(condition), **details))
def closed(name, *, animated=True):
    check(name, not a.panel_open and not a.panel.visible and a.uit.hook is None)
    check(name + (' / animación' if animated else ' / cierre inmediato'),
          len(set(alphas)) >= 3 and alphas[-1] == 0 if animated else not alphas,
          alphas=list(alphas))
    alphas.clear()
def send(msg, name='close', outside=False):
    x1,y1,x2,y2=a.panel_hits[name]
    x,y=(int((x1+x2)/2),int((y1+y2)/2)) if not outside else (-10,-10)
    ui.user32.PostMessageW(a.panel.hwnd,msg,1 if msg==0x201 else 0,((y&65535)<<16)|(x&65535))

def hover(name):
    x1, y1, x2, y2 = a._panel_controls.buttons[name][0]
    a.panel_event('move', int((x1+x2)/2), int((y1+y2)/2))

def test_mode_change(script, mode=None, roles=None, profile=None, expression=None, new_profile=None):
    # Guardado deliberadamente más lento que la animación, sin editar reglas reales.
    time.sleep(.22)
    cfg = json.loads(skill_config.read_text(encoding='utf-8'))
    if profile:
        agent, model, effort = profile
        cfg.setdefault('agents', {})[agent] = {'model': model, 'reasoning_effort': effort}
    elif mode is not None:
        cfg['mode'] = mode
    skill_config.write_text(json.dumps(cfg), encoding='utf-8')
def outside():
    a.uit.outside_at(-30000,-30000)
def scenarios():
    a.open_panel(); yield 1000
    check('Hook instalado', bool(a.uit.hook))
    # Hover sin TrackMouseEvent: el leave se entrega DESPUÉS de hide, como al salir de la superficie.
    b=a.panel_hits['close']; a.panel_event('move',int((b[0]+b[2])/2),int((b[1]+b[3])/2))
    send(0x201); yield 100
    check('La X abre la captura de clic sin animar presión', a._press_origin == 'close' and a.press_amount == 0)
    send(0x202); yield 350
    ui.user32.PostMessageW(a.panel.hwnd,0x2a3,0,7); yield 150
    a.render_panel(); a.keep_top(); a.tick(); yield 100
    closed('X + leave tardío + render/tick/keep_top', animated=False)

    a.open_panel(); yield 400
    a.uit.outside_at(a.panel.x+a.panel.w//2,a.panel.y+a.panel.h//2); yield 300
    check('Clic dentro no cierra', a.panel_open and a.panel.visible)
    a.uit.outside_at(a.pill.x+1,a.pill.y+1); yield 100
    check('Píldora excluida del hook', a.panel_open)
    outside(); yield 100
    a.q.put(('cmd','toggle')); yield 400
    closed('Outside + toggle a 100 ms')

    a.open_panel(); yield 350
    outside(); yield 400
    closed('Outside animado')

    a.open_panel(); yield 350
    a.pill_event('click',1,1); yield 400
    closed('Clic en píldora cierra')

    a.open_panel(); yield 40
    a.close_panel(); yield 40
    a.open_panel(); yield 500
    check('Interrupción abrir/cerrar/abrir', a.panel_open and a.panel.visible and a.anim is None)
    alphas.clear()
    send(0x201,'settings'); yield 60
    send(0x202,'settings',outside=True); yield 200
    check('Soltar fuera no ejecuta botón', not any(w.winfo_viewable() for w in a.root.winfo_children()))
    a.close_panel(); yield 400
    closed('Cierre tras interrupción')

    for radius in (0,8,16,24):
        a.command('blur:%d'%radius); a.open_panel(); yield 350
        check('Blur %d'%radius, (a._backdrop is not None)==bool(radius))
        a.close_panel(instant=True); yield 100
    a.command('blur:16'); a.open_panel(); yield 400
    check('El fondo desenfocado impide que se filtre el escritorio nítido',
          a._backdrop is not None and a._panel_alpha == 255)
    ImageGrab.grab(bbox=(a.panel.x,a.panel.y,a.panel.x+a.panel.w,a.panel.y+a.panel.h),
                   all_screens=True).save(out/'panel-demo.png')
    for style in ('win11','claro','oscuro'):
        for scale in (1,1.3,1.75):
            image,hits,margin=views.panel(a.rows,views.theme(style),scale,now,now)
            check('Geometría %s %.2f'%(style,scale), all(0<=x1<x2<image.width and 0<=y1<y2<image.height
                   for x1,y1,x2,y2 in hits.values()))
            if scale==1:
                image.save(out/('vista-%s.png'%style))
    t=views.left_text(dict(resets_at=now+7200),'5h',now)
    check('Hora local del reinicio', time.strftime('%H:%M',time.localtime(now+7200)) in t, text=t)
    t=views.left_text(dict(resets_at=now+3*86400),'week',now)
    check('Fecha de reinicio futuro',time.strftime('%d/%m',time.localtime(now+3*86400)) in t,text=t)
    a.close_panel(instant=True); yield 150
    check('Hooks balanceados', a.uit.hook is None and a.uit.hook_installs==a.uit.hook_removals,
          installed=a.uit.hook_installs, removed=a.uit.hook_removals)

    a.coord_side = False
    a.open_panel(); yield 300
    hover('coord:panel'); yield app.BUTTON_TIP_MS+100
    check('Tooltip del lateral plegado', a.panel_tipw.visible and
          a._panel_tip_key[1] == 'Abrir lateral del Coordinador')
    check('Flecha para abrir hacia la izquierda',
          a._panel_controls.buttons['coord:panel'][1].keywords['glyph'] == 'coord_open')
    send(0x201,'coord:panel'); send(0x202,'coord:panel'); yield 350
    for _ in range(8):
        if a._sidebar_resize is None:
            break
        yield 50
    check('Clic pliega tooltip y abre lateral', a.coord_side and not a.panel_tipw.visible)
    hover('coord:panel'); yield app.BUTTON_TIP_MS+100
    check('Tooltip y flecha cambian con lateral abierto', a.panel_tipw.visible and
          a._panel_tip_key[1] == 'Plegar Coordinador' and
          a._panel_controls.buttons['coord:panel'][1].keywords['glyph'] == 'coord_close',
          tooltip=str(a._panel_tip_key), visible=a.panel_tipw.visible, resizing=a._sidebar_resize is not None)
    hover('coord:auto'); yield app.BUTTON_TIP_MS+100
    check('Modo actual tiene tooltip contextual', a.panel_tipw.visible and
          a._panel_tip_key[1] == 'Modo actual: A pedido')
    a.coord_pending = True
    a.render_panel()
    check('Tooltip informa guardado aunque el control esté desactivado',
          a.panel_tipw.visible and a._panel_tip_key[1] == 'Guardando el modo del Coordinador…' and
          'coord:auto' not in a.panel_hits)
    a.coord_pending = False
    a.render_panel()
    original_change = coordinator.change
    coordinator.change = test_mode_change
    a.motion = True
    labels = [coordinator.MODES[mode] for mode in coord_views.MODE_ORDER]
    check('Orden de los tres modos en una misma ranura',
          labels == ['A pedido', 'Activado', 'Desactivado'] and
          coord_views.MODE_STRIP in a._panel_controls.buttons)
    a._save_coord(mode='off')
    check('Selector se anima desde el modo visible', a._mode_slide is not None and a._coord_saving_mode == 'off')
    yield 420
    check('Selector se asienta en el modo confirmado',
          a.coord_state.mode == 'off' and a._mode_position() == 2 and a._mode_after is None)
    a._save_coord(mode='auto'); yield 420
    for role, agent, choice, level, title in (
        ('think', 'claude', 'opus', 'Alto', 'Piensa · Claude Code'),
        ('execute', 'codex', 'gpt-prueba-rapido', 'Bajo', 'Ejecuta · Codex'),
    ):
        key = f'coord:profile:{role}:{agent}'
        send(0x201, key); send(0x202, key); yield 160
        check('El icono abre ajustes del agente: '+agent, a.coord_dialog is not None and a.coord_dialog.title() == title)
        body = a.coord_dialog.winfo_children()[0]
        model, effort = [child for child in body.winfo_children() if child.winfo_class() == 'TCombobox']
        check('El selector lista el modelo esperado: '+agent, choice in model.cget('values'))
        model.set(choice)
        opts = effort.cget('values')
        check('El razonamiento sigue las capacidades del modelo: '+agent,
              level in opts and (agent != 'codex' or 'Alto' not in opts))
        effort.set(level)
        next(child for child in body.winfo_children()
             if child.winfo_class() == 'TButton' and child.cget('text') == 'Guardar').invoke()
        yield 500
        check('El ajuste vuelve del almacén global: '+agent,
              a.coord_state.profile(agent) == coord_models.Profile(choice, 'high' if agent == 'claude' else 'low'))
    coordinator.change = original_change
    hover('refresh'); yield app.BUTTON_TIP_MS+100
    check('Actualizar tiene tooltip', a.panel_tipw.visible and a._panel_tip_key[1] == 'Actualizar límites')
    a._refresh_jobs = 1
    a._show_panel_tip()
    check('Tooltip indica actualización en curso', a._panel_tip_key[1] == 'Actualizando límites…')
    a._refresh_jobs = 0
    a.panel_event('leave',0,0)
    check('Tooltip desaparece al salir', not a.panel_tipw.visible)
    hover('close')
    a.close_panel(instant=True); yield app.BUTTON_TIP_MS+100
    check('El cierre cancela un tooltip pendiente', not a.panel_tipw.visible and a._panel_tip_after is None)

    chat_id = '00000000-0000-4000-8000-000000000001'
    origin_id = '00000000-0000-4000-8000-000000000002'
    think_id = 'demo-think-01'
    blocked_id = 'demo-exec-blocked'
    chat_meta = dict(agent='codex', role='execute', cwd=str(project.resolve()), title='Coordinador: Prueba',
                     sender='claude', origin_chat=origin_id, session_id=chat_id,
                     task_id=think_id, parent=blocked_id, created='2026-11-28T20:03:00')
    for key, info in (
        (think_id, dict(chat_meta, agent='claude', role='consult', status='done', parent=None,
                        session_id=origin_id, created='2026-11-28T20:01:00')),
        (blocked_id, dict(chat_meta, status='done', parent=think_id, created='2026-11-28T20:02:00')),
    ):
        folder = run_folder.parent / key
        folder.mkdir(exist_ok=True)
        (folder/'meta.json').write_text(json.dumps(info), encoding='utf-8')
    (run_folder.parent/blocked_id/'report.json').write_text('{"status":"blocked"}', encoding='utf-8')
    meta.write_text(json.dumps(dict(chat_meta, status='running', pid=os.getpid())), encoding='utf-8')
    yield 1100
    state = a.coord_state
    check('Detector del coordinador lee la corrida activa', state.active == 1 and state.pair == ('claude','codex'))
    a.render_pill()
    frames = [coord_views.attach_pill(a._pill_base, a.t, a.u, state, a.layout, phase)[0]
              for phase in (.30, .56)]
    check('Brillo cambia de posición', ImageChops.difference(*[frame.convert('RGB') for frame in frames]).getbbox())
    frames[1].save(out/'coordinador-pildora.png')
    left, top, right, bottom = a.coord_hit
    a.pill_event('click',(left+right)//2,(top+bottom)//2)
    yield 450
    check('Píldora abre el lateral', a.panel_open and a.coord_side and
          {coord_views.ROLES, coord_views.FOLDERS}.issubset(a.panel_hits))
    key = 'coord:task:'+think_id
    check('Consulta, intento y reintento ocupan una sola fila',
          {name for name in a.panel_hits if name.startswith('coord:task:')} == {key})
    send(0x201, key); send(0x202, key); yield 180
    check('Clic Win32 abre el detalle de la tarea', a.coord_dialog is not None)
    body = a.coord_dialog.winfo_children()[0]
    fields = {child.get() for child in body.winfo_children() if child.winfo_class() == 'TEntry'}
    check('Ficha muestra título, proyecto y ambos IDs',
          {'Coordinador: Prueba', str(project.resolve()), chat_id, origin_id} <= fields)
    actions = {button.cget('text'): button for frame in body.winfo_children() if frame.winfo_class() == 'TFrame'
               for button in frame.winfo_children() if button.winfo_class() == 'TButton'}
    check('El detalle ofrece ambos CLI además del acceso al IDE',
          {'Abrir en Codex', 'Abrir Claude Code CLI', 'Abrir Codex CLI', 'Copiar comando para retomar'} <= actions.keys())
    table = next(child for frame in body.winfo_children() if frame.winfo_class() == 'TFrame'
                 for child in frame.winfo_children() if child.winfo_class() == 'Treeview')
    check('El detalle conserva el intento bloqueado', len(table.get_children()) == 3 and
          table.set(blocked_id, 'status') == 'Bloqueada')
    launched = []
    old_open_cli = coord_chat.open_cli
    coord_chat.open_cli = lambda agent, chat, **kw: launched.append((agent, chat.session, chat.cwd))
    try:
        actions['Abrir Claude Code CLI'].invoke()
        actions['Abrir Codex CLI'].invoke()
    finally:
        coord_chat.open_cli = old_open_cli
    check('Cada CLI recibe su conversación exacta y la carpeta del proyecto',
          launched == [('claude', origin_id, str(project.resolve())), ('codex', chat_id, str(project.resolve()))])
    a.root.tk.call(a.coord_dialog.protocol('WM_DELETE_WINDOW'))
    send(0x201, coord_views.COMM_HEADER); send(0x202, coord_views.COMM_HEADER); yield 420
    check('Comunicación abre y completa el giro', a._comm_open and a._comm_progress == 1 and
          coord_views.COMM_BODY in a._panel_controls.buttons)
    send(0x201, coord_views.COMM_HEADER); send(0x202, coord_views.COMM_HEADER); yield 420
    check('Comunicación vuelve a plegarse', not a._comm_open and a._comm_progress == 0 and
          coord_views.COMM_BODY not in a._panel_controls.buttons)
    # Render sintético para compartir. La captura del escritorio puede incluir otras ventanas.
    image, _, _ = views.panel(a.rows, a.t, 1, now,now,coord_state=state,coord_button=True)
    image.save(out/'coordinador-demo.png')
    meta.write_text(json.dumps(dict(chat_meta, status='done')), encoding='utf-8')
    yield 1200
    check('Estado y brillo se detienen al terminar', a.coord_state.active == 0 and
          a.coord_state.runs[0].status == 'done')
    skill_config.write_text('{"mode":"off","thinker":"codex","executor":"claude"}', encoding="utf-8")
    yield 1200
    check('Lee cambio externo de modo y roles', a.coord_state.mode == 'off' and a.coord_state.pair == ('codex','claude'))
    outside(); yield 400
    closed('Clic fuera cierra ambas secciones')

    sent = dict(id='test-ipc', agent='claude', role='consult', status='running', pid=os.getpid(),
                sender='codex', prompt_words=38, title='Coordinador: Otro tema', origin_chat=chat_id,
                cwd=str((out / 'Otro proyecto').resolve()))
    sender = Path(coord_signal.__file__).resolve()
    child = subprocess.run([sys.executable, '-c',
                            'import json,sys; sys.path.insert(0,sys.argv[1]); '
                            'import coord_signal; coord_signal.WINDOW_TITLE=sys.argv[3]; '
                            'sys.exit(not coord_signal.notify(json.loads(sys.argv[2])))',
                            str(sender.parent), json.dumps(sent), coord_signal.WINDOW_TITLE],
                           capture_output=True, timeout=5)
    check('Notificación Win32 aceptada desde otro proceso', child.returncode == 0)
    yield 140
    check('Notificación directa sin carpeta seleccionada', a.coord_state.active == 1 and
          a.coord_state.runs[0].id == 'test-ipc')
    check('Aviso directo lleva cantidades de comunicación', a.coord_state.runs[0].exchange.sent == 38 and
          a.coord_state.runs[0].exchange.sender == 'codex')
    check('Aviso directo lleva proyecto, tema e ID de origen',
          a.coord_state.runs[0].chat.cwd == sent['cwd'] and a.coord_state.runs[0].chat.origin == chat_id
          and a.coord_state.runs[0].chat.title == sent['title'])
    check('Recepción no abre el panel', not a.panel_open)
    check('Notificación de fin aceptada', coord_signal.notify(dict(sent, status='done', session_id=origin_id), 'blocked'))
    yield 140
    check('Fin directo detiene el brillo', a.coord_state.active == 0 and a._coord_after is None)
    check('Aviso de fin informa bloqueo y chat de destino',
          a.coord_state.runs[0].status == 'blocked' and a.coord_state.runs[0].chat.session == origin_id)
    check('Separador compacto', a.coord_hit[2]-a.coord_hit[0] <= 1.3*a.pill.h)
    coords = a.hits
    check('Distancia uniforme por proveedor', len(coords) > 2 and
          max(coords[i+1][0]-coords[i][0] for i in range(len(coords)-1))-
          min(coords[i+1][0]-coords[i][0] for i in range(len(coords)-1)) < .01)
    check('Contador general oculto por defecto', a.reset_hit is None and not a.show_reset_total)
    pill_width = a._pill_frame.width
    a.command('toggle'); yield 400
    reset_buttons = {key: draw.keywords['count'] for key, (_, draw) in a._panel_controls.buttons.items()
                     if key.startswith('resets:')}
    check('Cada tarjeta de Claude y Codex tiene su saldo', reset_buttons == {'resets:0': '2', 'resets:1': '0', 'resets:2': '—'})
    hover('resets:0'); yield app.BUTTON_TIP_MS+100
    check('El tooltip del saldo identifica la cuenta', a.panel_tipw.visible and 'Personal' in a._panel_tip_key[1])
    send(0x201, 'resets:0'); send(0x202, 'resets:0'); yield 400
    check('Saldo de Personal abre su propio detalle con vencimiento', a.reset_panel and
          set(a.panel_hits) == {'close', 'back'} and len(a.resets) == 2 and
          all('Personal' in name for name, _, _ in a.resets) and ' · ' in a.resets[0][2])
    a.rows[:2] = reversed(a.rows[:2]); a.render_panel()
    check('El detalle sigue ligado a la cuenta si cambia el orden', all('Personal' in name for name, _, _ in a.resets))
    a.rows[:2] = reversed(a.rows[:2])
    send(0x201, 'back'); send(0x202, 'back'); yield 400
    check('La flecha vuelve a las tarjetas', a.panel_open and not a.reset_panel and 'resets:1' in a.panel_hits)
    send(0x201, 'resets:1'); send(0x202, 'resets:1'); yield 400
    check('Business muestra su propio saldo cero', a.resets == [('Codex · Business', '0 disponibles', '—')])
    send(0x201); send(0x202); yield 400
    closed('Cierra detalle por cuenta', animated=False)
    a.command('reset_total'); yield 100
    check('Contador general se activa desde la opción', a.cfg['show_reset_total'] and a.reset_hit is not None and
          a.reset_count == '2+' and a._pill_frame.width > pill_width)
    x1,y1,x2,y2 = a.reset_hit
    a.pill_event('click', (x1+x2)//2, (y1+y2)//2)
    yield 400
    check('Contador general abre todos los otorgamientos', a.panel_open and a.reset_panel and
          set(a.panel_hits) == {'close'} and len(a.resets) == 4)
    hover('close'); yield app.BUTTON_TIP_MS+100
    check('Cerrar reinicios tiene su propio tooltip', a.panel_tipw.visible and
          a._panel_tip_key[1] == 'Cerrar resets otorgados')
    img, _, _, _ = views.reset_panel(a.resets, a.t, 1, a.motion)
    img.save(out/'reinicios-demo.png')
    a._pill_frame.save(out/'pildora-compacta.png')
    send(0x201); send(0x202); yield 400
    closed('Cierra la vista de reinicios', animated=False)
    a.command('reset_total'); yield 100
    check('Contador general vuelve a ocultarse', not a.cfg['show_reset_total'] and a.reset_hit is None and
          a._pill_frame.width == pill_width)

    taskbar = a.tb
    a.tb = {'edge': 'bottom', 'rect': (0, 800, 1200, 840), 'tray_left': 1080}
    a.pill.dragging = True
    a.pill_event('dragmove', 600, 820); yield 260
    check('Arrastre sobre barra muestra Anclar y resalta píldora', a.tipw.visible and a._anchor_progress == 1)
    a.pill_event('dragmove', 600, 700); yield 260
    check('Al salir de barra vuelve al aspecto anterior', not a.tipw.visible and a._anchor_progress == 0)
    a.pill_event('dragmove', 600, 820); yield 200
    a.pill.dragging = False
    a.pill_event('drop', 100, 60)
    check('Soltar sobre la barra ancla y limpia el aviso', a.dock and a.cfg['dock'] and not a.tipw.visible)
    a.tb = taskbar

    a._monitor.consume(a.rows, {}, lambda *_: False)
    original = a.rows[2]
    broken = dict(original, data={'5h': core._empty('error', 'Sin conexión'), 'claude_action': 'desktop'})
    a._monitor.consume([broken], {}, lambda *_: False)
    a.rows[2] = broken
    a.render_pill()
    x1, x2 = a.hits[2]
    a.pill_event('click', (x1+x2)/2, a.pill.h/2)
    yield 400
    check('Burbuja de error abre diagnóstico propio', a._diagnosis_key == 'Claude' and
          {'diag:retry', 'diag:claude', 'diag:alerts', 'diag:history'}.issubset(a.panel_hits))
    calls = []
    a.refresh = lambda target=None, **_: calls.append(target)
    send(0x201, 'diag:retry'); send(0x202, 'diag:retry'); yield 200
    check('Reintentar apunta a una sola cuenta', calls == [broken['account']])
    send(0x201, 'diag:history'); send(0x202, 'diag:history'); yield 250
    check('Historial abre el gráfico y tiene rangos y series', a._history_days == 1 and
          {'diag:range:7', 'diag:range:30', 'diag:series'}.issubset(a.panel_hits))
    if 'diag:range:30' in a.panel_hits:
        send(0x201, 'diag:range:30'); send(0x202, 'diag:range:30'); yield 200
    check('El rango de 30 días se puede seleccionar', a._history_days == 30)
    send(0x201, 'diag:back'); send(0x202, 'diag:back'); yield 200
    check('Volver del historial conserva la cuenta', a._history_days == 0 and a._diagnosis_key == 'Claude')
    send(0x201, 'diag:alerts'); send(0x202, 'diag:alerts'); yield 200
    dialog = next(w for w in a.root.winfo_children() if getattr(w, 'title', lambda: '')().startswith('Avisos ·'))
    body = dialog.winfo_children()[0]
    spins = [w for w in body.winfo_children() if w.winfo_class() == 'TSpinbox']
    spins[0].set('24')
    next(w for w in body.winfo_children() if w.winfo_class() == 'TCheckbutton').invoke()
    next(w for w in body.winfo_children() if w.winfo_class() == 'TButton').invoke()
    check('Avisos guarda el umbral configurable', a.cfg['quota_alerts']['Claude']['5h']['threshold'] == 24 and
          a.cfg['quota_alerts']['Claude']['5h']['low'])
    a.close_panel(instant=True)
    a.command('order_pill'); yield 150
    dialog = next(w for w in a.root.winfo_children() if getattr(w, 'title', lambda: '')() == 'Configurar píldora')
    body = dialog.winfo_children()[0]
    listing = next(w for w in body.winfo_children() if w.winfo_class() == 'Treeview')
    buttons = {w.cget('text'): w for w in body.winfo_children() if w.winfo_class() == 'TButton'}
    listing.selection_set('0'); yield 30
    buttons['Quitar'].invoke()
    check('La cuenta quitada sigue en la lista', listing.item('0', 'values')[:2] == ('Codex · Personal', 'No'))
    listing.selection_set('1'); yield 30
    buttons['Fijar'].invoke()
    footer = next(w for w in body.winfo_children() if w.winfo_class() == 'TFrame')
    next(w for w in footer.winfo_children() if w.cget('text') == 'Guardar').invoke()
    check('Favorito individual aparece primero', a.bar_rows()[0]['account']['name'] == 'Codex · Business')
    check('Quitar sólo afecta la píldora', 'Codex · Personal' not in {r['account']['name'] for r in a.bar_rows()} and
          'Codex · Personal' in {r['account']['name'] for r in a.view_rows()})
    a.command('bar_provider:codex')
    check('Mostrar un proveedor vuelve a incluir sus dos cuentas', sum(
        core.provider_id(r['account']) == 'codex' for r in a.bar_rows()) == 2)
    a.command('bar_provider:codex')
    check('Ocultar el proveedor prevalece sobre el favorito', all(core.provider_id(r['account']) != 'codex' for r in a.bar_rows()))

steps=scenarios()
def advance():
    try:
        delay=next(steps)
    except StopIteration:
        a.quit()
        check('UIThread terminado', not a.uit._thread.is_alive())
        check('Sin widget, el aviso se ignora', not coord_signal.notify(
            dict(id='closed', agent='claude', role='consult', status='running', pid=os.getpid())))
        (out/'results.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(checks,ensure_ascii=False))
        return
    except BaseException:
        a.quit()
        raise
    a.root.after(delay,advance)
a.root.after(50,advance)
a.run()
sys.exit(0 if checks and all(c['passed'] for c in checks) else 1)
