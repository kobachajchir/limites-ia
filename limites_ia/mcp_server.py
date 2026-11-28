"""Servidor MCP (stdio) de Límites IA. Sin dependencias.

Herramientas:
  limites            límites de 5 h y semanales de todas las cuentas (texto compacto o JSON)
  recomendar_cuenta  qué cuenta/agente tiene más margen (sirve al coordinador para elegir ejecutor)
  abrir_widget       abre el widget flotante

Al conectarse un agente (Claude Code, Codex o Antigravity lanzan este proceso al arrancar),
abre el widget si `autostart_from_mcp` está activo: así el widget aparece al abrir cualquiera.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from limites_ia import __version__, core  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROTOCOL = "2025-06-18"

TOOLS = [
    {"name": "limites",
     "description": ("Límites de uso de las cuentas de IA (Codex personal/business, Claude, Antigravity): "
                     "% libre de la ventana de 5 h y de la semanal, y cuánto falta para el reinicio."),
     "inputSchema": {"type": "object", "properties": {
         "cuenta": {"type": "string", "description": "filtro por nombre (opcional), p. ej. 'codex'"},
         "formato": {"type": "string", "enum": ["texto", "json"], "description": "texto (default) o json"}},
         "additionalProperties": False}},
    {"name": "recomendar_cuenta",
     "description": ("Devuelve la cuenta con más margen para una tarea, considerando 5 h y semana. "
                     "Útil para elegir qué agente ejecuta (p. ej. Codex vs Claude)."),
     "inputSchema": {"type": "object", "properties": {
         "tipo": {"type": "string", "description": "filtro: codex | claude | antigravity (opcional)"},
         "ventana": {"type": "string", "enum": ["5h", "semana", "ambas"], "description": "default ambas"}},
         "additionalProperties": False}},
    {"name": "abrir_widget", "description": "Abre (o trae) el widget flotante de Límites IA.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}},
]


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def open_widget():
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    exe = pyw if os.path.isfile(pyw) else sys.executable
    base = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED | NEW_GROUP
    # BREAKAWAY_FROM_JOB: si el agente corre los MCP dentro de un "job" que mata a los hijos al cerrar,
    # el widget se separa y sigue abierto. Si el job no lo permite, se reintenta sin ese flag.
    for flags in ((base | 0x01000000, base) if os.name == "nt" else (0,)):
        try:
            subprocess.Popen([exe, os.path.join(ROOT, "LimitesIA.pyw")], cwd=ROOT, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                             close_fds=True)
            return
        except OSError:
            continue
    # el widget tiene un mutex: si ya está abierto, la segunda instancia sale sola


def kind(a):
    t = a.get("type", "")
    return "codex" if t.startswith("codex") else "claude" if t.startswith("claude") else t


def rows(filtro=None):
    cfg = core.load_config()
    out = core.collect(cfg)
    if filtro:
        f = filtro.lower()
        out = [r for r in out if f in r["account"]["name"].lower() or f == kind(r["account"])]
    return out


def free(d):
    return None if d.get("used_pct") is None else round(100 - d["used_pct"])


def tool_limites(args):
    now = time.time()
    rs = rows(args.get("cuenta"))
    if args.get("formato") == "json":
        return json.dumps([{"cuenta": r["account"]["name"], "tipo": kind(r["account"]),
                            **{w: {"libre_pct": free(r["data"][w]),
                                   "reinicia_en_min": (int((r["data"][w]["resets_at"] - now) / 60)
                                                       if r["data"][w].get("resets_at") else None),
                                   "fuente": r["data"][w].get("source")} for w in ("5h", "week")}}
                           for r in rs], ensure_ascii=False)
    lines = []
    for r in rs:
        parts = []
        for w, lab in (("5h", "5h"), ("week", "sem")):
            d = r["data"][w]
            if free(d) is None:
                parts.append("%s —" % lab)
            else:
                left = core.fmt_left(d["resets_at"] - now) if d.get("resets_at") else "-"
                parts.append("%s %d%% (%s)" % (lab, free(d), left))
        src = r["data"]["5h"].get("source", "")
        lines.append("%s: %s [%s]" % (r["account"]["name"], " · ".join(parts), src))
    return "\n".join(lines) or "sin cuentas"


def tool_recomendar(args):
    ventana = args.get("ventana") or "ambas"
    best = None
    for r in rows(args.get("tipo")):
        f5, fw = free(r["data"]["5h"]), free(r["data"]["week"])
        if f5 is None and fw is None:
            continue
        vals = {"5h": [f5], "semana": [fw], "ambas": [f5, fw]}[ventana]
        vals = [v for v in vals if v is not None]
        if not vals:
            continue
        score = min(vals)
        if best is None or score > best[0]:
            best = (score, r, f5, fw)
    if not best:
        return "no hay datos de ninguna cuenta"
    score, r, f5, fw = best
    return "%s (%s): %s%% libre en 5 h, %s%% en la semana" % (
        r["account"]["name"], kind(r["account"]), "—" if f5 is None else f5, "—" if fw is None else fw)


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        ver = (msg.get("params") or {}).get("protocolVersion") or PROTOCOL
        try:
            if core.load_config().get("autostart_from_mcp", True):
                open_widget()
        except Exception as e:
            log("no pude abrir el widget:", e)
        return {"protocolVersion": ver, "capabilities": {"tools": {}},
                "serverInfo": {"name": "limites-ia", "version": __version__},
                "instructions": "Usá 'limites' para ver cuánto queda en cada cuenta de IA y "
                                "'recomendar_cuenta' para elegir quién ejecuta una tarea."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        p = msg.get("params") or {}
        name, args = p.get("name"), p.get("arguments") or {}
        try:
            if name == "limites":
                text = tool_limites(args)
            elif name == "recomendar_cuenta":
                text = tool_recomendar(args)
            elif name == "abrir_widget":
                open_widget()
                text = "widget abierto"
            else:
                return {"content": [{"type": "text", "text": "herramienta desconocida: %s" % name}],
                        "isError": True}
            return {"content": [{"type": "text", "text": text}]}
        except Exception as e:
            return {"content": [{"type": "text", "text": "error: %s" % e}], "isError": True}
    if mid is not None:
        raise LookupError(method)
    return None  # notificaciones


def main():
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        mid = msg.get("id")
        try:
            result = handle(msg)
            if mid is None:
                continue
            resp = {"jsonrpc": "2.0", "id": mid, "result": result}
        except LookupError as e:
            resp = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "método no soportado: %s" % e}}
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}
        sys.stdout.buffer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    main()
