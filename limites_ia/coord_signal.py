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
EVENTS = frozenset(('queued', 'running', 'waiting_handoff', 'done', 'partial', 'failed', 'unknown'))


class CopyData(ctypes.Structure):
    _fields_ = [('kind', ctypes.c_size_t), ('size', W.DWORD), ('data', ctypes.c_void_p)]


def notify(meta, result=None):
    """Funciona también como módulo independiente junto a coord.py."""
    if os.name != 'nt' or meta.get('status') not in EVENTS:
        return False
    status = meta['status']
    if status == 'done' and result in ('partial', 'failed', 'unknown'):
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
