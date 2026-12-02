"""Barra de estado de Claude Code para Límites IA.

Claude Code le pasa por stdin un JSON con rate_limits.five_hour / seven_day (oficial).
Este script guarda esos valores en %APPDATA%\\LimitesIA\\claude_rate_limits.json y
muestra una línea corta. Se configura en ~/.claude/settings.json -> statusLine.
"""
import json
import os
import sys
import tempfile
import time

def _data_dir():  # misma regla que core._data_dir (este script corre suelto, sin importar el paquete)
    env = os.environ.get("LIMITES_IA_DATA")
    if env:
        return env
    portable = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "datos")
    if os.path.isdir(portable):
        return portable
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), "LimitesIA")


DIR = sys.argv[1] if len(sys.argv) == 2 else _data_dir()
OUT = os.path.join(DIR, "claude_rate_limits.json")


def main():
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        data = {}
    rl = data.get("rate_limits") or {}
    parts = []
    if rl.get("five_hour") or rl.get("seven_day"):
        home = os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude"
        snap = {"ts": time.time(), "claude_dir": os.path.abspath(os.path.expanduser(home))}
        for k in ("five_hour", "seven_day", "spend_limit"):
            if isinstance(rl.get(k), dict):
                snap[k] = rl[k]
        tmp = None
        try:
            os.makedirs(DIR, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", dir=DIR, encoding="utf-8", delete=False) as fh:
                tmp = fh.name
                json.dump(snap, fh)
            os.replace(tmp, OUT)
        except OSError:
            pass
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        for k, label in (("five_hour", "5h"), ("seven_day", "sem")):
            w = rl.get(k)
            if isinstance(w, dict) and w.get("used_percentage") is not None:
                parts.append("%s %d%% libre" % (label, round(100 - float(w["used_percentage"]))))
    model = (data.get("model") or {}).get("display_name")
    line = " · ".join(([model] if model else []) + parts) or "Límites IA"
    sys.stdout.buffer.write(line.encode("utf-8"))


if __name__ == "__main__":
    main()
