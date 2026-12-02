"""Instalación local del paquete Coordinador incluido con Límites IA."""
import glob
import hashlib
import json
import os
import re
import shutil
import sys
import tkinter as tk
from pathlib import Path
from tempfile import TemporaryDirectory
from tkinter import ttk

from PIL import Image, ImageTk

from . import coord_rules, coordinator

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / 'skill' / 'coordinador'
PREVIEW = ROOT / 'docs' / 'coordinador-demo.png'
PRE_ARCHIVE_CLI_SHA256 = 'b45568ec08f39467deb9c88b607a5eed2e1949d053e948b5cb2eb55e86bef610'


def _expand(value):
    value = re.sub(r'\$\{(\w+)(?::-([^}]*))?\}',
                   lambda match: os.environ.get(match[1]) or match[2] or '', value)
    return os.path.expanduser(value)


def _has_skill(agent):
    folder = coordinator.skill_dir(agent)
    return (folder / 'SKILL.md').is_file() and (folder / 'scripts' / 'coord.py').is_file()


def _detected(spec):
    for candidate in spec.get('detect', ()):
        executable = _expand(candidate)
        if '*' in executable:
            if any(Path(path).is_file() for path in glob.iglob(executable)):
                return True
        elif shutil.which(executable):
            return True
    return False


def _targets():
    registry = json.loads((BUNDLE / 'config' / 'agents.json').read_text(encoding='utf-8-sig'))
    return {agent: spec for agent, spec in registry.items() if agent in coordinator.AGENTS
            and spec.get('rules_file') and (_has_skill(agent) or _detected(spec))}


def rules_status(mode):
    try:
        targets = _targets()
        applied = tuple(agent for agent, spec in targets.items() if _has_skill(agent)
                        and coord_rules.has_mode(Path(_expand(spec['rules_file'])), mode))
        return tuple(targets), applied
    except (OSError, ValueError):
        return None


def apply_rules(mode):
    targets = _targets()
    if not targets:
        raise ValueError('No se encontraron agentes compatibles.')
    install(targets)
    coord_rules.apply_mode(mode, targets, targets.__getitem__, _expand, coordinator.config_file())


def enable_archive_support():
    """Actualiza sólo las copias reconocidas de la skill incluida."""
    bundled = BUNDLE / 'scripts'
    current = (bundled / 'coord.py').read_bytes().replace(b'\r\n', b'\n')
    paths = [coordinator.skill_dir(agent) / 'scripts' / 'coord.py' for agent in coordinator.AGENTS]
    primary = coordinator.find_script()
    if primary is not None:
        paths.append(primary)
    for script in dict.fromkeys(paths):
        if not script.is_file():
            continue
        original = script.read_bytes()
        normalized = original.replace(b'\r\n', b'\n')
        if normalized != current and hashlib.sha256(normalized).hexdigest() != PRE_ARCHIVE_CLI_SHA256:
            if (script.parent / 'limites_ia_archive.py').is_file() and b'import project_metadata' in normalized:
                continue
            raise ValueError(f'La copia personalizada de Coordinador necesita incorporar el archivo de comunicación.\n{script}')
        module = script.with_name('limites_ia_archive.py')
        if normalized == current and module.is_file():
            continue
        with TemporaryDirectory(prefix='.coord-archive-', dir=script.parent) as staging:
            draft_module = Path(staging) / module.name
            draft_script = Path(staging) / script.name
            shutil.copyfile(bundled / module.name, draft_module)
            draft_script.write_bytes(current)
            if script.read_bytes() != original:
                raise OSError(f'La skill cambió mientras se actualizaba.\n{script}')
            os.replace(draft_module, module)
            if normalized != current:
                os.replace(draft_script, script)


def configured_copy(folder, agent):
    path = folder / 'config' / 'agent.json'
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    executable = Path(sys.executable)
    if executable.name.lower() == 'pythonw.exe':
        executable = executable.with_name('python.exe')
    config.update(host_agent=agent, python=str(executable))
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def install(agents):
    """Copia la distribución completa y conserva las instalaciones existentes."""
    if not (BUNDLE / 'SKILL.md').is_file() or not (BUNDLE / 'scripts' / 'coord.py').is_file():
        raise FileNotFoundError('Faltan los archivos de la skill incluidos con Límites IA.')
    for agent in agents:
        target = coordinator.skill_dir(agent)
        if target.exists():
            if (target / 'SKILL.md').is_file() and (target / 'scripts' / 'coord.py').is_file():
                continue
            raise FileExistsError(f'La carpeta de {coordinator.AGENTS[agent]} ya existe y está incompleta:\n{target}')
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='.coordinador-', dir=target.parent) as staging:
            draft = Path(staging) / 'coordinador'
            shutil.copytree(BUNDLE, draft)
            configured_copy(draft, agent)
            draft.rename(target)


class InstallDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.root)
        self.withdraw()
        self.title('Instalar skill Coordinador')
        self.resizable(False, False)
        self.attributes('-topmost', True)
        self.protocol('WM_DELETE_WINDOW', self.dismiss)
        self.bind('<Escape>', lambda _event: self.dismiss())
        self.app = app

        def color(key):
            return '#%02x%02x%02x' % app.t[key][:3]

        style = ttk.Style(self)
        style.configure('CoordInstall.TFrame', background=color('panel_bg'))
        style.configure('CoordInstall.TLabel', background=color('panel_bg'), foreground=color('text'))
        style.configure('CoordInstall.TCheckbutton', background=color('panel_bg'), foreground=color('text'))
        style.map('CoordInstall.TCheckbutton', background=[('active', color('panel_bg'))],
                  foreground=[('disabled', color('sub'))])

        def label(parent, **kwargs):
            return ttk.Label(parent, style='CoordInstall.TLabel', **kwargs)

        body = ttk.Frame(self, padding=20, style='CoordInstall.TFrame')
        body.pack(fill='both', expand=True)
        width = 390
        label(body, text='Instalar skill Coordinador', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        label(body, text='Un agente planifica o revisa la tarea y otro la ejecuta. '
              'Elegí los roles desde Límites IA y seguí el estado y el historial de cada encargo.',
              wraplength=width, justify='left').pack(anchor='w', pady=(6, 12))
        if PREVIEW.is_file():
            with Image.open(PREVIEW) as image:
                preview = image.crop((0, 0, image.width, round(image.height * .48)))
                preview.thumbnail((width, 224), Image.Resampling.LANCZOS)
                self.preview = ImageTk.PhotoImage(preview, master=self)
            label(body, image=self.preview).pack(anchor='center')
            label(body, text='Vista de ejemplo del panel del Coordinador.').pack(anchor='w', pady=(4, 12))

        label(body, text='Elegí en qué agentes usarla', font=('Segoe UI', 10, 'bold')).pack(anchor='w')
        targets = ttk.Frame(body, style='CoordInstall.TFrame')
        targets.pack(fill='x', pady=(4, 8))
        self.selected = {}
        for index, (agent, agent_label) in enumerate(coordinator.AGENTS.items()):
            exists = _has_skill(agent)
            value = self.selected[agent] = tk.BooleanVar(self, not exists and agent in app.coord_state.pair)
            title = f'{agent_label} · instalada' if exists else agent_label
            checkbox = ttk.Checkbutton(targets, text=title, variable=value,
                                       style='CoordInstall.TCheckbutton')
            checkbox.grid(row=index // 2, column=index % 2, sticky='w', padx=(0, 14), pady=3)
            if exists:
                checkbox.state(['disabled'])

        self.status = tk.StringVar(self)
        ttk.Label(body, textvariable=self.status, wraplength=width, justify='left',
                  style='CoordInstall.TLabel').pack(anchor='w', fill='x')
        actions = ttk.Frame(body, style='CoordInstall.TFrame')
        actions.pack(fill='x', pady=(10, 0))
        self.cancel = ttk.Button(actions, text='Cancelar', command=self.dismiss)
        self.cancel.pack(side='left')
        self.confirm = ttk.Button(actions, text='Instalar skill', command=self.install_selected)
        self.confirm.pack(side='right')

        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        sw, sh = app.screen()
        x = max(0, min(sw - w, app.panel.x + (app.panel.w - w) // 2))
        y = max(0, min(sh - h, app.panel.y + (app.panel.h - h) // 2))
        self.geometry(f'+{x}+{y}')
        self.deiconify()
        self.lift()
        self.confirm.focus_set()

    def dismiss(self):
        self.app.coord_dialog = None
        self.destroy()

    def install_selected(self):
        agents = [agent for agent, value in self.selected.items() if value.get()]
        if not agents:
            self.status.set('Elegí al menos un agente para continuar.')
            return
        try:
            install(agents)
        except (OSError, ValueError) as error:
            self.status.set(str(error))
            return
        names = ', '.join(coordinator.AGENTS[agent] for agent in agents)
        self.status.set(f'Skill instalada en {names}. Iniciá un chat nuevo en cada agente para usarla.')
        self.cancel.state(['disabled'])
        self.confirm.configure(text='Listo', command=self.dismiss)
