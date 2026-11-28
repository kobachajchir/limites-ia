"""Prueba real Win32 sin mover el cursor, sin logins, sin escribir configuración personal.
Ejecutar con Python 3.13 desde Windows: python tests/windows_smoke.py [directorio-resultados]
"""
import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageGrab
from limites_ia import app, core, ui, views

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix='limites-test-'))
out.mkdir(parents=True, exist_ok=True)
core.CONFIG_DIR = str(out)
core.load_config = lambda: dict(accounts=[], style='win11', opacity=.9, dock=False,
                                position=[30, 50], blur_radius=16)
core.save_config = lambda cfg: None
app.winshell.Tray = lambda *a, **kw: None
app.App.refresh = lambda self: None
a = app.App()
now = time.time()
a.rows = [dict(account=dict(name=name, type=kind, color='#10a37f'), data={
    '5h': dict(used_pct=36, resets_at=now+7200, source='exacto'),
    'week': dict(used_pct=62, resets_at=now+3*86400, source='exacto')})
    for name, kind in [('Codex · Personal','codex'),('Codex · Business','codex'),
                       ('Claude','claude'),('Antigravity · Gemini','antigravity'),
                       ('Antigravity · Claude/GPT','antigravity')]]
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
def closed(name):
    check(name, not a.panel_open and not a.panel.visible and a.uit.hook is None)
    check(name+' / animación', len(set(alphas)) >= 3 and alphas[-1]==0,
          alphas=list(alphas))
    alphas.clear()
def send(msg, name='close', outside=False):
    x1,y1,x2,y2=a.panel_hits[name]
    x,y=(int((x1+x2)/2),int((y1+y2)/2)) if not outside else (-10,-10)
    ui.user32.PostMessageW(a.panel.hwnd,msg,1 if msg==0x201 else 0,((y&65535)<<16)|(x&65535))
def outside():
    a.uit.outside_at(-30000,-30000)
def scenarios():
    a.open_panel(); yield 1000
    check('Hook instalado', bool(a.uit.hook))
    # Hover sin TrackMouseEvent: el leave se entrega DESPUÉS de hide, como al salir de la superficie.
    b=a.panel_hits['close']; a.panel_event('move',int((b[0]+b[2])/2),int((b[1]+b[3])/2))
    send(0x201); yield 100
    check('Presión visible', a.press_amount>.65 and a.press_btn=='close')
    send(0x202); yield 350
    ui.user32.PostMessageW(a.panel.hwnd,0x2a3,0,0); yield 150
    a.render_panel(); a.keep_top(); a.tick(); yield 100
    closed('X + leave tardío + render/tick/keep_top')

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

steps=scenarios()
def advance():
    try:
        delay=next(steps)
    except StopIteration:
        a.quit()
        check('UIThread terminado', not a.uit._thread.is_alive())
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
