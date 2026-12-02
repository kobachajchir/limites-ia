"""Fuentes locales y recuperación de la conexión de Claude Code."""
import json
import math
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import core


def config_dir(path=None):
    if not path or path == '~/.claude':
        path = os.environ.get('CLAUDE_CONFIG_DIR') or '~/.claude'
    return Path(path).expanduser().resolve()


def cli_exe():
    path = shutil.which('claude.exe') or shutil.which('claude')
    if path:
        return path
    native = Path.home() / '.local' / 'bin' / 'claude.exe'
    if native.is_file():
        return str(native)
    local = os.environ.get('LOCALAPPDATA')
    if local:
        candidates = (Path(local) / 'Claude-Data').glob('claude*/claude-code/*/*/claude.exe')
        versions = []
        for candidate in candidates:
            try:
                versions.append((candidate.stat().st_mtime, candidate))
            except OSError:
                continue
        if versions:
            return str(max(versions)[1])
    return None


def cli_env(home):
    return dict(os.environ, CLAUDE_CONFIG_DIR=str(home))


def auth_status(home):
    """Usa el diagnóstico oficial del CLI; conserva sólo el estado de inicio de sesión."""
    exe = cli_exe()
    if not exe:
        return 'missing'
    try:
        result = subprocess.run([exe, 'auth', 'status'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env=cli_env(home), cwd=Path.home(), timeout=6,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        data = json.loads(result.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return 'unknown'
    if isinstance(data, dict) and result.returncode in (0, 1):
        if data.get('loggedIn') is True:
            if data.get('authMethod') in ('api_key', 'api_key_helper', 'third_party'):
                return 'api'
            return 'ready'
        if data.get('loggedIn') is False:
            return 'login'
    return 'unknown'


def statusline_kind(home):
    path = home / 'settings.json'
    return _statusline_kind(core._read_json(path, {} if not path.exists() else None))


def _statusline_kind(settings):
    if not isinstance(settings, dict):
        return 'custom'
    line = settings.get('statusLine')
    if not line:
        return 'missing'
    try:
        args = shlex.split(str(line.get('command', ''))) if isinstance(line, dict) else []
    except ValueError:
        return 'custom'
    if (len(args) in (2, 3) and Path(args[0]).stem.lower() in ('py', 'python', 'pythonw')
            and Path(args[1]).name.lower() == 'claude_statusline.py'):
        return 'ours'
    return 'custom'


def set_statusline(home, python, script, target, *, enabled=True):
    """Actualiza la integración propia y deja intacta cualquier barra ajena."""
    path = home / 'settings.json'
    settings = core._read_json(path, {} if not path.exists() else None)
    kind = _statusline_kind(settings)
    if kind == 'custom' or (kind == 'missing' and not enabled):
        return kind
    if enabled:
        command = ' '.join(f'"{Path(part).as_posix()}"' for part in (python, script, target))
        line = dict(settings.get('statusLine') or {}, type='command', command=command)
        line.setdefault('refreshInterval', 60)
        if settings.get('statusLine') == line:
            return 'unchanged'
        settings['statusLine'] = line
    else:
        settings.pop('statusLine', None)
    home.mkdir(parents=True, exist_ok=True)
    backup = path.with_suffix('.json.limites-ia.bak')
    if path.is_file() and not backup.exists():
        shutil.copy2(path, backup)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=home, encoding='utf-8', delete=False) as stream:
            temp = Path(stream.name)
            json.dump(settings, stream, indent=2, ensure_ascii=False)
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return 'changed'


def desktop_usage(now):
    """Lee únicamente muestras agregadas del historial local de Claude Desktop en Windows."""
    local, roaming = os.environ.get('LOCALAPPDATA'), os.environ.get('APPDATA')
    roots = list((Path(local) / 'Claude-Data').glob('claude*')) if local else []
    if roaming:
        roots.append(Path(roaming) / 'Claude')
    paths = [root / 'plan-usage-history.json' for root in roots]
    detected = any(path.is_file() or (path.parent / 'claude-code').is_dir() for path in paths)
    newest = None
    for path in paths:
        history = core._read_json(path)
        if not isinstance(history, dict) or history.get('version') != 2:
            continue
        samples = history.get('samples')
        for sample in samples if isinstance(samples, list) else ():
            if not isinstance(sample, dict) or type(sample.get('t')) not in (int, float):
                continue
            stamp = sample['t'] / 1000
            if not math.isfinite(stamp) or stamp <= 0 or stamp > now + 60:
                continue
            if newest is None or stamp > newest[0]:
                newest = stamp, sample.get('u')
    data = {}
    if newest and isinstance(newest[1], dict):
        stamp, usage = newest
        for key, field, span in (('5h', 'fh', core.H5), ('week', 'sd', core.WEEK)):
            pct = usage.get(field)
            if type(pct) in (int, float) and 0 <= pct <= 100 and now - stamp <= span:
                data[key] = dict(core._empty('exacto', 'último dato de Claude Desktop'),
                                 used_pct=pct, updated_at=stamp, observation='Claude Desktop')
    return detected, data
