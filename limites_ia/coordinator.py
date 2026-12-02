"""Adaptador local para la skill coordinador. No lanza tareas ni lee sus prompts."""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cached_property
from pathlib import Path

from skill.coordinador.scripts import limites_ia_archive as coord_archive
from . import coord_chat, coord_expression, coord_models, coord_signal

AGENTS = {'claude': 'Claude Code', 'codex': 'Codex', 'antigravity': 'Antigravity',
          'gemini-cli': 'Gemini CLI'}
MODES = {'auto': 'A pedido', 'on': 'Activado', 'off': 'Desactivado'}
STATES = {'running': 'En curso', 'queued': 'En cola', 'created': 'Preparando',
          'waiting_handoff': 'Espera entrega', 'done': 'Terminó', 'partial': 'Parcial',
          'failed': 'Falló', 'blocked': 'Bloqueada', 'interrupted': 'Interrumpida', 'unknown': 'Sin confirmar'}


@dataclass(frozen=True)
class Exchange:
    sender: str | None = None
    sent: int | None = None
    reply: int | None = None
    tokens: int | None = None


def _exchange(data):
    if not isinstance(data, dict):
        return Exchange()
    sender = data.get('sender')
    return Exchange(sender if isinstance(sender, str) and sender in AGENTS else None,
                    *(value if type(value) is int and 0 <= value < 10**10 else None
                      for value in (data.get('sent'), data.get('reply'), data.get('tokens'))))


@dataclass(frozen=True)
class Run:
    id: str
    agent: str
    role: str
    status: str
    project: str
    exchange: Exchange = Exchange()
    chat: coord_chat.Chat = coord_chat.Chat()
    parent: str | None = None
    task_id: str | None = None
    created: float | None = None
    started: float | None = None
    ended: float | None = None


def _stamp(value):
    try:
        return datetime.fromisoformat(value).timestamp() if isinstance(value, str) else None
    except (OSError, ValueError, OverflowError):
        return None


@dataclass(frozen=True)
class Notice:
    run: Run
    pid: int | None
    time: float


@dataclass(frozen=True)
class Task:
    id: str
    attempts: tuple[Run, ...]

    @property
    def title(self):
        root = next((run.chat.title for run in self.attempts if run.id == self.id), None)
        if root:
            return root
        return next((run.chat.title for run in self.attempts if run.chat.title), None)

    @property
    def status(self):
        if any(run.status == 'running' for run in self.attempts):
            return 'running'
        return next((run.status for run in self.attempts if run.role == 'execute'), self.attempts[0].status)


def _tasks(ordered):
    runs = {run.id: run for run in ordered}
    rank = {key: index for index, key in enumerate(runs)}
    groups = {}
    for run in runs.values():
        current = run
        seen = {run.id}
        while not current.task_id and current.parent in runs and current.parent not in seen:
            seen.add(current.parent)
            current = runs[current.parent]
        key = current.task_id or current.parent or current.id
        groups.setdefault(key, []).append(run)

    # Las corridas antiguas pueden tener un título compartido sin un enlace de parentesco.
    candidates = {}
    for key, members in groups.items():
        roles = {run.role for run in members}
        first = min(members, key=lambda run: run.created or float('inf'))
        chat = first.chat
        if len(roles) != 1 or not chat.cwd or not chat.title or not first.created:
            continue
        if chat.title == coord_chat.topic_title(cwd=chat.cwd):
            continue
        label = (os.path.normcase(os.path.normpath(chat.cwd)), chat.title.casefold())
        candidates.setdefault(label, {}).setdefault(first.role, []).append((key, first.created))
    for roles in candidates.values():
        consult, execute = roles.get('consult', ()), roles.get('execute', ())
        pairs = [(source, target) for source, started in consult for target, dispatched in execute
                 if 0 <= dispatched - started <= 3600]
        matches = Counter(key for pair in pairs for key in pair)
        for source, target in pairs:
            if matches[source] == matches[target] == 1:
                groups[source].extend(groups.pop(target))

    tasks = [Task(key, tuple(sorted(members, key=lambda run: (-(run.created or 0), rank[run.id]))))
             for key, members in groups.items()]
    return tuple(sorted(tasks, key=lambda task: min(rank[run.id] for run in task.attempts)))


@dataclass(frozen=True)
class State:
    installed: bool = False
    mode: str = 'auto'
    thinker: str = 'claude'
    executor: str = 'codex'
    folders: int = 0
    runs: tuple[Run, ...] = ()
    active: int = 0
    error: bool = False
    running_ids: frozenset[str] = frozenset()
    observed: tuple[Run, ...] = ()
    profiles: tuple[tuple[str, coord_models.Profile], ...] = ()
    expressiveness: int = coord_expression.DEFAULT_LEVEL
    brief_profile: str = coord_expression.DEFAULT_PROFILE
    brief_profiles: tuple[tuple[str, str], ...] = ()      # (id, etiqueta)

    def profile(self, agent):
        return dict(self.profiles).get(agent, coord_models.Profile())

    def effective_profile(self, agent):
        """Preferencia del Coordinador o, si no hay, lo que el agente usa por defecto."""
        mine = self.profile(agent)
        base = coord_models.default_profile(agent)
        return coord_models.Profile(mine.model or base.model, mine.effort or base.effort), not (mine.model or mine.effort)

    @property
    def brief_label(self):
        return dict(self.brief_profiles).get(self.brief_profile, self.brief_profile)

    @cached_property
    def tasks(self):
        return _tasks(self.observed or self.runs)

    @property
    def pair(self):
        current = next((run for run in self.runs if run.status == 'running'), None)
        if current:
            if current.role == 'consult':
                return current.agent, self.executor
            return self.thinker, current.agent
        return self.thinker, self.executor


def skill_dir(agent):
    home = Path.home()
    base = {
        'codex': os.environ.get('CODEX_HOME') or home / '.codex',
        'claude': os.environ.get('CLAUDE_CONFIG_DIR') or home / '.claude',
        'antigravity': home / '.gemini' / 'config',
        'gemini-cli': home / '.gemini',
    }[agent]
    return Path(base).expanduser() / 'skills' / 'coordinador'


def find_script():
    override = os.environ.get('LIMITES_IA_COORD_SCRIPT')
    candidates = [Path(override).expanduser()] if override else []
    candidates += [folder / 'scripts' / 'coord.py' for folder in (
        *(skill_dir(agent) for agent in ('codex', 'claude', 'antigravity', 'gemini-cli')),
        Path.home() / '.agents' / 'skills' / 'coordinador')]
    return next((path for path in candidates if path.is_file()), None)


def _read(path):
    try:
        payload = json.loads(path.read_text(encoding='utf-8-sig'))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def _process_alive(pid):
    if type(pid) is not int or not 0 < pid < 2**32:
        return None
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            return None
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
    kernel.WaitForSingleObject.restype = w.DWORD
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.CloseHandle.restype = w.BOOL
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        return False if ctypes.get_last_error() == 87 else None
    try:
        result = kernel.WaitForSingleObject(handle, 0)
        return {0: False, 258: True}.get(result)
    finally:
        kernel.CloseHandle(handle)


def decode_notice(payload):
    try:
        event = json.loads(payload)
        if not isinstance(event, dict):
            return None
        key, agent, role, status, project = (event.get(name) for name in
                                             ('id', 'agent', 'role', 'status', 'project'))
        if not all(isinstance(value, str) for value in (key, agent, role, status, project)):
            return None
        if (not key or len(key) > 64 or not all(c.isascii() and (c.isalnum() or c == '-') for c in key)
                or agent not in AGENTS or role not in ('consult', 'execute')
                or status not in coord_signal.EVENTS or len(project) > 120):
            return None
        stamp = float(event.get('time'))
        if not -5 <= time.time()-stamp <= 300:
            return None
        pid = event.get('pid')
        if status == 'running' and (type(pid) is not int or not 0 < pid < 2**32):
            return None
        chat = event.get('chat')
        chat = coord_chat.from_metadata(chat) if isinstance(chat, dict) else coord_chat.Chat()
        run = Run(key, agent, role, status, project, _exchange(event.get('exchange')), chat, *_relation(event))
        return Notice(run, pid, stamp)
    except (ValueError, TypeError, OverflowError):
        return None


def check_notice(notice, process_alive=_process_alive):
    if notice.run.status == 'running' and process_alive(notice.pid) is not True:
        return replace(notice, run=replace(notice.run, status='interrupted'))
    return notice


def _relation(meta):
    created = meta.get('created')
    try:
        created = datetime.fromisoformat(created).timestamp() if isinstance(created, str) else None
    except (OSError, ValueError, OverflowError):
        created = None
    return coord_chat.session_id(meta.get('parent')), coord_chat.session_id(meta.get('task_id')), created


def merge_notices(state, notices):
    if not notices:
        return state
    running = set(state.running_ids)
    recent = {run.id: run for run in state.observed or state.runs}
    since = {}
    for event in notices:
        run = event.run
        logged = recent.get(run.id)
        if logged and logged.status in ('done', 'partial', 'failed', 'blocked', 'interrupted') and run.status in ('running', 'queued'):
            continue
        if logged:
            measured = run.exchange
            known = logged.exchange
            run = replace(run, exchange=Exchange(
                measured.sender or known.sender,
                measured.sent if measured.sent is not None else known.sent,
                measured.reply if measured.reply is not None else known.reply,
                measured.tokens if measured.tokens is not None else known.tokens),
                chat=coord_chat.Chat(*(getattr(run.chat, key) or getattr(logged.chat, key)
                                       for key in ('cwd', 'title', 'session', 'origin', 'origin_agent'))),
                parent=run.parent or logged.parent, task_id=run.task_id or logged.task_id,
                created=run.created or logged.created)
        if run.status == 'running':
            running.add(run.id)
        else:
            running.discard(run.id)
        recent[run.id] = run
        since[run.id] = event.time
    ordered = sorted(recent.values(), key=lambda run: (run.status == 'running', since.get(run.id, 0)),
                     reverse=True)
    return replace(state, runs=tuple(ordered[:3]), active=len(running), running_ids=frozenset(running),
                   observed=tuple(ordered))


def communication(state):
    """Atribuir palabras a quien escribe y tokens a quien ejecuta cada corrida."""
    agents = {}
    messages = 0
    total = 0
    for run in {item.id: item for item in state.observed or state.runs}.values():
        counts = run.exchange
        for agent, words in ((counts.sender, counts.sent), (run.agent, counts.reply)):
            if words is not None and words > 0:
                record = agents.setdefault(agent, [0, None])
                record[0] += words
                messages += 1
                total += words
        if counts.tokens is not None:
            record = agents.setdefault(run.agent, [0, None])
            record[1] = (record[1] or 0) + counts.tokens
    return messages, total, sorted(
        ((AGENTS.get(agent, 'Origen sin identificar'), stats[0], stats[1]) for agent, stats in agents.items()),
        key=lambda row: (-row[1], row[0]))


def config_file():
    home = Path(os.environ.get('AGENT_COORD_HOME') or '~/.agent-coordinator').expanduser()
    return home / 'config.json'


def archive_directory():
    return coord_archive.location(_read(config_file()))


def save_archive(folder):
    coord_archive.set_location(config_file(), folder)


def read_state(script, folders, config_path=None, process_alive=_process_alive):
    config_path = config_path or config_file()
    config = _read(config_path)
    config_error = config_path.is_file() and not config
    mode, thinker, executor = (config.get(key, default) for key, default in
                               (('mode', 'auto'), ('thinker', 'claude'), ('executor', 'codex')))
    agent_config = config.get('agents')
    profiles = tuple((agent, coord_models.preference(agent, agent_config.get(agent))) for agent in AGENTS
                     if isinstance(agent_config, dict) and agent in agent_config)
    runs = []
    archives = coord_archive.archives(config)
    roots = [Path(folder) / '.coord' for folder in folders]
    for archive in archives:
        try:
            roots.extend(path for path in archive.iterdir() if path.is_dir())
        except OSError:
            continue
    for root in dict.fromkeys(roots):
        try:
            metadata = []
            for path in root.glob('*/meta.json'):
                try:
                    metadata.append((path.stat().st_mtime, path))
                except OSError:
                    continue
            for changed, path in sorted(metadata, reverse=True)[:24]:
                meta = _read(path)
                agent, role = meta.get('agent'), meta.get('role')
                if not isinstance(agent, str) or agent not in AGENTS or role not in ('consult', 'execute'):
                    continue
                status = meta.get('status', 'unknown')
                submitted_status = status
                if status == 'running':
                    alive = process_alive(meta.get('pid'))
                    status = {True: 'running', False: 'interrupted', None: 'unknown'}[alive]
                elif status == 'waiting_handoff' and (path.parent / 'plan.txt').is_file() and role == 'consult':
                    status = 'done'
                report = None
                if status in ('done', 'waiting_handoff', 'failed'):
                    report = _read(path.parent / 'report.json')
                    result = report.get('status')
                    if status != 'failed' and isinstance(result, str):
                        status = {'ok': 'done', 'partial': 'partial', 'failed': 'failed', 'blocked': 'blocked',
                                  'unknown': 'unknown'}.get(result, status)
                if status in ('created', 'queued') and time.time() - changed > 300:
                    status = 'unknown'
                if not isinstance(status, str) or status not in STATES:
                    status = 'unknown'
                if submitted_status == 'waiting_handoff' and status != 'waiting_handoff':
                    submitted_status = status
                counts = _exchange(coord_signal.exchange_counts(dict(meta, status=submitted_status), report))
                chat = coord_chat.from_metadata(meta)
                project = Path(chat.cwd).name if chat.cwd else (root.parent.name if root.name == '.coord' else root.name)
                run = Run(path.parent.name, agent, role, status, project, counts, chat, *_relation(meta))
                runs.append((changed, replace(run, started=_stamp(meta.get('started')),
                                              ended=_stamp(meta.get('ended')))))
        except OSError:
            continue
    ordered = [run for _, run in sorted(runs, key=lambda item: (item[1].status == 'running', item[0]),
                                       reverse=True)]
    def known(value, choices, default):
        return value if isinstance(value, str) and value in choices else default

    return State(bool(script), known(mode, MODES, 'auto'),
                 known(thinker, AGENTS, 'claude'), known(executor, AGENTS, 'codex'),
                 len(folders)+len(archives), tuple(ordered[:3]), sum(run.status == 'running' for run in ordered),
                 config_error, frozenset(run.id for run in ordered if run.status == 'running'), tuple(ordered), profiles,
                 coord_expression.level_of(config), coord_expression.profile_of(config),
                 tuple(coord_expression.choices(config)))


def change(script, mode=None, roles=None, profile=None, expression=None, new_profile=None):
    """Pasa exclusivamente opciones validadas al CLI instalado de la skill.
    expression = (nivel 1-5 | None, id de perfil | None); new_profile = (id, etiqueta, instrucciones)."""
    if not script or sum(item is not None for item in (mode, roles, profile, expression, new_profile)) != 1:
        raise ValueError('Se requiere la skill y un cambio de configuración.')
    if new_profile is not None:
        key, label, text = new_profile
        if not (isinstance(key, str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,23}', key)) or not text.strip():
            raise ValueError('Perfil inválido: usá un id corto (a-z, 0-9, - _) e instrucciones.')
        args = ['perfil', 'add', key, '--label', label or key, '--instrucciones', text.strip()]
    elif expression is not None:
        level, brief = expression
        args = ['config']
        if level is not None:
            if type(level) is not int or not 1 <= level <= 5:
                raise ValueError('La expresividad va de 1 a 5.')
            args += ['--expresividad', str(level)]
        if brief is not None:
            if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,23}', brief):
                raise ValueError('Perfil inválido.')
            args += ['--perfil', brief]
        if len(args) == 1:
            raise ValueError('Nada para cambiar.')
    elif mode is not None:
        if mode not in MODES:
            raise ValueError('Modo de coordinación inválido.')
        args = ['modo', mode]
    elif roles is not None:
        thinker, executor = roles
        if thinker not in AGENTS or executor not in AGENTS or thinker == executor:
            raise ValueError('Elegí dos agentes distintos.')
        args = ['config', '--thinker', thinker, '--executor', executor]
    else:
        agent, model, effort = profile
        if agent not in AGENTS or not coord_models.valid_model(model) or not coord_models.valid_effort(agent, effort):
            raise ValueError('Modelo o nivel de razonamiento inválido.')
        args = ['config', '--model', f'{agent}={model}', '--effort', f'{agent}={effort}']
    python = Path(sys.executable)
    if python.name.lower() == 'pythonw.exe':
        python = python.with_name('python.exe')
    result = subprocess.run([str(python), str(script), *args], capture_output=True, timeout=15,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise RuntimeError('El CLI del Coordinador no pudo guardar el cambio.')
