"""Avisos opcionales del Coordinador por WM_COPYDATA, sin archivos ni red."""
import ctypes
import json
import os
import time
from ctypes import wintypes as W
from pathlib import Path

WINDOW_CLASS = 'LimitesIALayered'
WINDOW_TITLE = 'LimitesIA.Coordinador.v1'
WM_COPYDATA = 0x004A
PROTOCOL = 0x4C494131
MAX_BYTES = 2048
EVENTS = frozenset(('queued', 'running', 'waiting_handoff', 'done', 'partial', 'failed', 'blocked', 'unknown'))


class CopyData(ctypes.Structure):
    _fields_ = [('kind', ctypes.c_size_t), ('size', W.DWORD), ('data', ctypes.c_void_p)]


def exchange_counts(meta, report=None):
    """Sólo cantidades; el aviso nunca incluye el texto intercambiado."""
    data = {}
    if isinstance(meta.get('sender'), str):
        data['sender'] = meta['sender']
    words = meta.get('prompt_words')
    if type(words) is int and words > 0 and meta.get('status') not in ('created', 'queued', 'waiting_handoff'):
        data['sent'] = words
    if isinstance(report, dict):
        body = report.get('plan') if meta.get('role') == 'consult' else report
        if body:
            data['reply'] = len((body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).split())
    usage = meta.get('usage')
    if isinstance(usage, dict):
        fields = ('input_tokens', 'output_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens')
        numbers = [usage[k] for k in fields if type(usage.get(k)) is int and usage[k] >= 0]
        if numbers:
            data['tokens'] = sum(numbers)
        elif type(usage.get('total_tokens')) is int and usage['total_tokens'] >= 0:
            data['tokens'] = usage['total_tokens']
    return data


def notify(meta, result=None, report=None):
    """Funciona también como módulo independiente junto a coord.py."""
    if os.name != 'nt' or meta.get('status') not in EVENTS:
        return False
    status = meta['status']
    if status == 'done' and result in ('partial', 'failed', 'blocked', 'unknown'):
        status = result
    try:
        user = ctypes.WinDLL('user32')
        user.FindWindowW.argtypes = [W.LPCWSTR, W.LPCWSTR]
        user.FindWindowW.restype = W.HWND
        hwnd = user.FindWindowW(WINDOW_CLASS, WINDOW_TITLE)
        if not hwnd:
            return False
        payload = json.dumps({
            'id': meta.get('id'), 'agent': meta.get('agent'), 'role': meta.get('role'),
            'status': status, 'pid': meta.get('pid'), 'time': time.time(),
            'project': Path(meta.get('cwd') or '').name[:120],
            **{key: meta[key] for key in ('parent', 'task_id', 'created')
               if isinstance(meta.get(key), str) and len(meta[key]) <= 100},
            'chat': {key: meta[key] for key in ('cwd', 'title', 'session_id', 'origin_chat', 'sender')
                     if isinstance(meta.get(key), str) and len(meta[key]) <= 1024},
            'exchange': exchange_counts(meta, report),
        }, ensure_ascii=False).encode('utf-8')
        if len(payload) > MAX_BYTES:
            return False
        data = ctypes.create_string_buffer(payload)
        packet = CopyData(PROTOCOL, len(payload), ctypes.cast(data, ctypes.c_void_p))
        reply = ctypes.c_size_t()
        user.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT,
                                             ctypes.POINTER(ctypes.c_size_t)]
        user.SendMessageTimeoutW.restype = ctypes.c_ssize_t
        delivered = user.SendMessageTimeoutW(hwnd, WM_COPYDATA, 0, ctypes.addressof(packet),
                                              0x0002 | 0x0020, 40, ctypes.byref(reply))
        return bool(delivered and reply.value)
    except (OSError, ValueError, TypeError):
        return False


def receive(address):
    """Copiar el mensaje dentro del wndproc. Se valida el JSON fuera del hilo Win32."""
    if address:
        packet = ctypes.cast(address, ctypes.POINTER(CopyData)).contents
        if packet.kind == PROTOCOL and 0 < packet.size <= MAX_BYTES and packet.data:
            return ctypes.string_at(packet.data, packet.size)
    return None
