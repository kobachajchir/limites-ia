"""Conecta Límites IA con Claude Code, Codex y Antigravity.

  py -3 conectar.py            registra el servidor MCP en los 3 agentes + barra de estado de Claude
  py -3 conectar.py --quitar   deshace todo
  py -3 conectar.py --solo claude codex antigravity statusline   (elegir partes)

Antes de tocar un archivo de configuración guarda una copia <archivo>.limites-ia.bak.
El MCP abre el widget cuando el agente lo arranca (autostart_from_mcp en config.json).
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "limites-ia"
PY = sys.executable if not sys.executable.lower().endswith("pythonw.exe") else sys.executable[:-5] + ".exe"
MCP_SCRIPT = os.path.join(HERE, "limites_ia", "mcp_server.py")
STATUS_SCRIPT = os.path.join(HERE, "limites_ia", "claude_statusline.py")
HOME = os.path.expanduser("~")


def backup(path):
    if os.path.isfile(path) and not os.path.isfile(path + ".limites-ia.bak"):
        shutil.copy2(path, path + ".limites-ia.bak")


def newest(pattern):
    hits = sorted(glob.glob(os.path.expandvars(pattern)), key=os.path.getmtime, reverse=True)
    return hits[0] if hits else None


def claude_exe():
    return (shutil.which("claude") or newest(r"%LOCALAPPDATA%\Claude-Data\*\claude-code\*\*\claude.exe")
            or newest(os.path.join(HOME, ".local", "bin", "claude.exe")))


def codex_exe():
    return newest(r"%LOCALAPPDATA%\OpenAI\Codex\bin\*\codex.exe") or shutil.which("codex")


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, (r.stdout + r.stderr).strip()


# --------------------------------------------------------------------- Claude
def claude_mcp(on):
    exe = claude_exe()
    if not exe:
        return "Claude: no encuentro claude.exe"
    backup(os.path.join(HOME, ".claude.json"))
    run([exe, "mcp", "remove", "--scope", "user", NAME])  # idempotente
    if not on:
        return "Claude: MCP quitado"
    rc, out = run([exe, "mcp", "add", "--scope", "user", NAME, "--", PY, MCP_SCRIPT])
    return "Claude: MCP registrado (scope user)" if rc == 0 else "Claude: falló mcp add: " + out[-200:]


def claude_statusline(on):
    path = os.path.join(HOME, ".claude", "settings.json")
    data = {}
    if os.path.isfile(path):
        backup(path)
        with open(path, encoding="utf-8-sig") as fh:
            data = json.load(fh)
    cur = data.get("statusLine")
    ours = cur and "claude_statusline.py" in str(cur.get("command", ""))
    if on:
        if cur and not ours:
            return "Claude: ya tenés otra barra de estado; no la piso (statusLine en %s)" % path
        cmd = '"%s" "%s"' % (PY.replace("\\", "/"), STATUS_SCRIPT.replace("\\", "/"))
        data["statusLine"] = {"type": "command", "command": cmd, "refreshInterval": 60}
    elif ours:
        data.pop("statusLine", None)
    else:
        return "Claude: barra de estado sin cambios"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    return "Claude: barra de estado %s (%s)" % ("configurada" if on else "quitada", path)


# --------------------------------------------------------------------- Codex
def codex_mcp(on):
    exe = codex_exe()
    if not exe:
        return "Codex: no encuentro codex"
    backup(os.path.join(HOME, ".codex", "config.toml"))
    run([exe, "mcp", "remove", NAME])
    if not on:
        return "Codex: MCP quitado"
    rc, out = run([exe, "mcp", "add", NAME, "--", PY, MCP_SCRIPT])
    return "Codex: MCP registrado (~/.codex/config.toml)" if rc == 0 else "Codex: falló mcp add: " + out[-200:]


# --------------------------------------------------------------------- Antigravity
def antigravity_mcp(on):
    path = os.path.join(HOME, ".gemini", "config", "mcp_config.json")
    data = {}
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        backup(path)
        try:
            with open(path, encoding="utf-8-sig") as fh:
                data = json.load(fh)
        except ValueError:
            return "Antigravity: %s no es JSON válido; no lo toco" % path
    servers = data.setdefault("mcpServers", {})
    if on:
        servers[NAME] = {"command": PY, "args": [MCP_SCRIPT]}
    elif NAME in servers:
        del servers[NAME]
    else:
        return "Antigravity: sin cambios"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    return "Antigravity: MCP %s (%s)" % ("registrado" if on else "quitado", path)


PARTS = {"claude": claude_mcp, "statusline": claude_statusline, "codex": codex_mcp, "antigravity": antigravity_mcp}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quitar", action="store_true")
    ap.add_argument("--solo", nargs="+", choices=list(PARTS))
    a = ap.parse_args()
    for name in a.solo or list(PARTS):
        try:
            print(PARTS[name](not a.quitar))
        except Exception as e:
            print("%s: error %s" % (name, e))
    print("Reiniciá los agentes para que tomen el cambio.")


if __name__ == "__main__":
    main()
