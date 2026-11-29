"""Preferencia de velocidad de la instalación local de Codex."""
import json
import os
import subprocess
import tomllib
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

from . import __version__
from .live import NO_WINDOW, codex_exe


def _home():
    return Path(os.environ.get('CODEX_HOME') or '~/.codex').expanduser()


def fast_enabled():
    try:
        with (_home() / 'config.toml').open('rb') as config:
            return tomllib.load(config).get('service_tier') in ('fast', 'priority')
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return None


def set_fast(enabled):
    exe = codex_exe()
    if not exe:
        raise RuntimeError('No se encontró el ejecutable de Codex.')
    messages = (
        {'id': 1, 'method': 'initialize', 'params': {'clientInfo': {'name': 'limites-ia', 'version': __version__}}},
        {'method': 'initialized'},
        {'id': 2, 'method': 'config/value/write', 'params': {
            'keyPath': 'service_tier', 'value': 'fast' if enabled else 'default', 'mergeStrategy': 'replace'}},
    )
    reply = Queue()
    env = dict(os.environ, CODEX_HOME=str(_home()))
    with subprocess.Popen([exe, 'app-server'], env=env, creationflags=NO_WINDOW,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        def receive():
            for line in process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and (message.get('id') == 2 or
                                                  (message.get('id') == 1 and 'error' in message)):
                    reply.put(message)
                    return
            reply.put({})

        reader = Thread(target=receive, daemon=True)
        reader.start()
        try:
            for message in messages:
                process.stdin.write((json.dumps(dict(message, jsonrpc='2.0')) + '\n').encode())
            process.stdin.flush()
            response = reply.get(timeout=10)
        except Empty as error:
            raise RuntimeError('Codex no respondió al cambiar Fast Mode.') from error
        finally:
            if process.poll() is None:
                process.kill()
            reader.join()
    if 'result' not in response:
        error = response.get('error') or {}
        raise RuntimeError(error.get('message') or 'Codex no pudo guardar Fast Mode.')
