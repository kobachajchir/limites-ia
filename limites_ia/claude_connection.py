"""Fuentes locales y recuperación de la conexión de Claude Code."""
import datetime as dt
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


def desktop_visible_usage(now):
    """Lee los indicadores de cuota publicados por la interfaz de Claude Desktop."""
    if os.name != 'nt':
        return {}
    script = Path(__file__).with_name('claude_desktop_usage.ps1')
    try:
        result = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script.read_text(encoding='utf-8')],
            capture_output=True, text=True, encoding='utf-8', timeout=6,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        readings = json.loads(result.stdout) if result.returncode == 0 else {}
    except (OSError, UnicodeError, subprocess.TimeoutExpired, ValueError):
        return {}
    if not isinstance(readings, dict):
        return {}
    data = {}
    for key in ('5h', 'week'):
        entry = readings.get(key)
        if not isinstance(entry, dict):
            continue
        pct, age = entry.get('pct'), entry.get('age')
        span = core.H5 if key == '5h' else core.WEEK
        if type(pct) in (int, float) and type(age) in (int, float) and 0 <= pct <= 100 and 0 <= age < span:
            stamp = now-age
            reset = _desktop_reset(entry.get('reset'), stamp, span)
            if reset and reset <= now:
                continue
            detail = 'último dato de Claude Desktop' if age > 180 else ''
            data[key] = dict(core._empty('reported', detail), used_pct=pct, updated_at=stamp, resets_at=reset,
                             observation='Claude Desktop', valid_until=reset or stamp+span)
    return data


def _desktop_reset(label, now, span):
    if not isinstance(label, str):
        return None
    local = dt.datetime.fromtimestamp(now)
    if label.startswith('at '):
        try:
            clock = dt.datetime.strptime(label[3:], '%I:%M %p').time()
        except ValueError:
            return None
        candidates = [dt.datetime.combine(local.date() + dt.timedelta(days=offset), clock) for offset in (0, 1)]
    else:
        try:
            candidates = [dt.datetime.strptime(f'{year} {label}', '%Y %b %d, %I:%M %p')
                          for year in (local.year, local.year+1)]
        except ValueError:
            return None
    return next((ts for candidate in candidates if now < (ts := candidate.timestamp()) <= now+span+60), None)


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
