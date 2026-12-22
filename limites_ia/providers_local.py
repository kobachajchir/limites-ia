"""Descubrimiento local y lecturas de Gemini CLI y GitHub Copilot."""
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path

from . import core


EXTRAS = (
    {'type': 'copilot', 'name': 'GitHub Copilot', 'color': '#9b7bef',
     'windows': (('monthly', 'Mes'), ('chat', 'Chat'))},
    {'type': 'gemini_cli', 'name': 'Gemini CLI', 'color': '#518eff',
     'windows': (('local_day', '24 h'), ('local_week', '7 días'))},
)


def _gemini_home():
    return Path(os.environ.get('GEMINI_CLI_HOME') or '~').expanduser() / '.gemini'


@lru_cache(maxsize=4)
def _copilot_shim_ready(exe, _interval):
    try:
        probe = subprocess.run([exe, '--version'], capture_output=True, timeout=3,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _copilot_exe():
    exe = shutil.which(os.environ.get('COPILOT_CLI_PATH') or 'copilot')
    if exe and 'copilot-shim' in Path(os.path.normcase(exe)).parts:
        if not _copilot_shim_ready(exe, int(time.monotonic() // 300)):
            return None
    return exe


def discover():
    flags = (bool(_copilot_exe()), bool(shutil.which('gemini')) or (_gemini_home() / 'tmp').is_dir())
    return [dict(account) for account, detected in zip(EXTRAS, flags) if detected]


@lru_cache(maxsize=512)
def _session_usage(path, _mtime, _size):
    totals = {}

    def read_message(message):
        if not isinstance(message, dict) or message.get('type') != 'gemini':
            return
        tokens = message.get('tokens')
        count = tokens.get('total') if isinstance(tokens, dict) else None
        ts = core._iso_ts(message.get('timestamp'))
        if type(count) is int and count >= 0 and ts:
            key = message.get('id') or (ts, count)
            totals[key] = ts, count

    try:
        if path.suffix == '.json':
            record = core._read_json(path) or {}
            for message in record.get('messages', []):
                read_message(message)
        else:
            with path.open(encoding='utf-8-sig') as stream:
                for line in stream:
                    try:
                        entry = json.loads(line)
                    except ValueError:
                        continue
                    read_message(entry)
                    checkpoint = entry.get('$set') if isinstance(entry, dict) else None
                    if isinstance(checkpoint, dict):
                        for message in checkpoint.get('messages') or []:
                            read_message(message)
    except OSError:
        return ()
    return tuple(totals.items())


def gemini_usage(_account, now):
    root = _gemini_home() / 'tmp'
    events = {}
    for path in root.glob('*/chats/**/session-*.json*'):
        if path.suffix not in ('.json', '.jsonl'):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime >= now-core.WEEK:
            events.update(_session_usage(path, stat.st_mtime_ns, stat.st_size))
    result = {}
    for key, span in (('local_day', 86400), ('local_week', core.WEEK)):
        local = [(ts, tokens) for ts, tokens in events.values() if now-span <= ts <= now]
        row = core._empty(detail='Sin actividad local en este período')
        if local:
            count = sum(tokens for _, tokens in local)
            row.update(source='local', updated_at=max(ts for ts, _ in local),
                       metric=f"{count:,}".replace(',', '.') + ' tokens locales', amounts={'tokens': count})
        result[key] = row
    return result


def _copilot_rpc(process, request_id, method, params):
    body = json.dumps({'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params}).encode()
    process.stdin.write(f'Content-Length: {len(body)}\r\n\r\n'.encode() + body)
    process.stdin.flush()
    while True:
        size = None
        for line in process.stdout:
            if not line.strip():
                break
            key, _, value = line.partition(b':')
            if key.lower() == b'content-length':
                size = int(value)
        if size is None or not 0 < size <= 4_000_000:
            raise OSError('No se pudo leer la respuesta de Copilot CLI.')
        message = bytearray()
        while len(message) < size:
            chunk = process.stdout.read(size-len(message))
            if not chunk:
                raise OSError('Copilot cerró la conexión antes de responder.')
            message.extend(chunk)
        reply = json.loads(message)
        if isinstance(reply, dict) and reply.get('id') == request_id:
            return reply


def _read_copilot(exe):
    result = queue.Queue(1)
    with subprocess.Popen([exe, '--headless', '--stdio', '--no-auto-update'], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as process:
        def read():
            try:
                _copilot_rpc(process, 1, 'connect', {'supportedTaskKinds': ['client']})
                reply = _copilot_rpc(process, 2, 'account.getQuota', {})
                fault = reply.get('error')
                if fault:
                    message = str(fault.get('message', '') if isinstance(fault, dict) else fault).lower()
                    missing = any(text in message for text in ('not logged in', 'not authenticated', 'sign in'))
                    result.put(({}, None if missing else 'Copilot CLI rechazó la consulta de cuota'))
                else:
                    result.put((reply.get('result') or {}, None))
            except (OSError, ValueError):
                result.put(({}, 'No se pudo leer la respuesta de Copilot CLI'))

        worker = threading.Thread(target=read, daemon=True)
        worker.start()
        try:
            return result.get(timeout=8)
        except queue.Empty:
            return {}, 'Copilot CLI no respondió'
        finally:
            if process.poll() is None:
                process.kill()
            worker.join(timeout=.2)


_copilot_cache = None
_copilot_lock = threading.Lock()


def copilot_usage(_account, now, *, force=False):
    global _copilot_cache
    exe = _copilot_exe()
    home = Path(os.environ.get('COPILOT_HOME') or '~/.copilot').expanduser()
    missing = 'Instalá GitHub Copilot CLI'
    quotas = {}
    problem = None
    ts = now
    if exe:
        with _copilot_lock:
            if force or _copilot_cache is None or (exe, home) != _copilot_cache[:2] or now-_copilot_cache[2] >= 300:
                try:
                    response, problem = _read_copilot(exe)
                    if isinstance(response, dict):
                        quotas = response.get('quotaSnapshots') or {}
                except OSError:
                    problem = 'No se pudo iniciar Copilot CLI'
                _copilot_cache = exe, home, now, quotas, problem
            _, _, ts, quotas, problem = _copilot_cache
        missing = 'Cuota no disponible en Copilot CLI'
    rows = {}
    for key, quota in (('monthly', 'premium_interactions'), ('chat', 'chat')):
        entry = quotas.get(quota) if isinstance(quotas, dict) else None
        d = core._empty('error' if problem else 'sin datos', problem or missing)
        if isinstance(entry, dict):
            remaining = entry.get('remainingPercentage')
            if entry.get('isUnlimitedEntitlement') or entry.get('entitlementRequests') == -1:
                d.update(source='reported', metric='Sin límite informado', updated_at=ts)
            elif type(remaining) in (int, float) and 0 <= remaining <= 100:
                reset = core._iso_ts(entry.get('resetDate'))
                d.update(source='reported', used_pct=100-remaining, updated_at=ts,
                         resets_at=reset if reset and reset > now else None, detail='')
        rows[key] = d
    return rows
