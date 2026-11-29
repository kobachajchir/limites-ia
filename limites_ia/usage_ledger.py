"""Historial del % de uso de cada cuenta, para estimar cuánto consumió cada corrida del Coordinador.

Ningún proveedor informa el % del límite que gastó UNA tarea. Lo que sí hay es el % de cada cuenta en cada
momento. Entonces: consumo de una corrida ≈ % de la cuenta al terminar − % al empezar.
Límites: resolución de 1 % (Codex informa enteros), incluye cualquier otro uso en paralelo de la misma cuenta,
y si la ventana se reinició en el medio no se puede calcular (se marca como reinicio).
"""
import json
import os
import threading
import time

from . import core

FILE = os.path.join(core.CONFIG_DIR, "uso_historial.jsonl")
KEEP = 4 * 86400
TOLERANCE = 15 * 60          # una foto sirve si está a menos de 15 min del inicio/fin
_lock = threading.Lock()


def account_key(account):
    t = account.get("type", "")
    if t.startswith("codex"):
        return "codex:" + str(account.get("workspace_key") or account.get("name") or "?")
    if t.startswith("claude"):
        return "claude"
    if t == "antigravity":
        return "antigravity:" + str(account.get("group") or "gemini")
    return "otro:" + str(account.get("name") or "?")


def agent_of(key):
    return key.split(":", 1)[0]


def snapshot(rows, now=None):
    """Foto compacta: {ts, acc: {clave: {n, 5h, w, r5, rw, live}}} con el % USADO de cada ventana."""
    now = now or time.time()
    acc = {}
    for row in rows:
        a, d = row.get("account") or {}, row.get("data") or {}
        d5, dw = d.get("5h") or {}, d.get("week") or {}
        if d5.get("used_pct") is None and dw.get("used_pct") is None:
            continue
        acc[account_key(a)] = {
            "n": a.get("name", "?"),
            "5h": d5.get("used_pct"), "w": dw.get("used_pct"),
            "r5": d5.get("resets_at"), "rw": dw.get("resets_at"),
            "live": d5.get("source") == "exacto" and not (d5.get("detail") or ""),
            "t5": d5.get("updated_at"),
        }
    return {"ts": now, "acc": acc}


class Ledger:
    def __init__(self, path=FILE):
        self.path = path
        self.snaps = []
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        s = json.loads(line)
                        if isinstance(s, dict) and isinstance(s.get("acc"), dict):
                            self.snaps.append(s)
                    except ValueError:
                        continue
        except OSError:
            pass
        self._prune(rewrite=True)

    def _prune(self, rewrite=False):
        limit = time.time() - KEEP
        before = len(self.snaps)
        self.snaps = sorted((s for s in self.snaps if s.get("ts", 0) >= limit), key=lambda s: s["ts"])
        if rewrite and before != len(self.snaps):
            self._write_all()

    def _write_all(self):
        with _lock:
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                tmp = self.path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    for s in self.snaps:
                        fh.write(json.dumps(s, ensure_ascii=False) + "\n")
                os.replace(tmp, self.path)
            except OSError:
                pass

    def add(self, rows, now=None):
        snap = snapshot(rows, now)
        if not snap["acc"]:
            return None
        self.snaps.append(snap)
        with _lock:
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(snap, ensure_ascii=False) + "\n")
            except OSError:
                pass
        if len(self.snaps) % 200 == 0:
            self._prune(rewrite=True)
        return snap

    def near(self, ts, side):
        """Foto más cercana ANTES (side='before') o DESPUÉS ('after') de ts, dentro de la tolerancia."""
        if side == "before":
            cands = [s for s in self.snaps if s["ts"] <= ts and ts - s["ts"] <= TOLERANCE]
            return cands[-1] if cands else None
        cands = [s for s in self.snaps if s["ts"] >= ts and s["ts"] - ts <= TOLERANCE]
        return cands[0] if cands else None

    def keys_for(self, agent, snap):
        """Cuentas de un agente en una foto. Codex: el workspace que estaba activo (en vivo) en ese momento."""
        keys = [k for k in snap["acc"] if agent_of(k) == agent]
        if agent == "codex":
            live = [k for k in keys if snap["acc"][k].get("live")]
            return live or keys[:1]
        return keys

    def consumption(self, agent, start, end=None):
        """[{clave, nombre, 5h, w, nota}] con los puntos porcentuales consumidos, o [] si faltan fotos.
        nota: '' | 'reinició' | 'en curso'."""
        if not start:
            return []
        running = end is None
        end = end or time.time()
        a = self.near(start, "before") or self.near(start, "after")
        b = self.near(end, "after") or (self.snaps[-1] if running and self.snaps else self.near(end, "before"))
        if not a or not b or b["ts"] <= a["ts"]:
            return []
        out = []
        for key in self.keys_for(agent, a):
            x, y = a["acc"].get(key), b["acc"].get(key)
            if not x or not y:
                continue
            item = {"clave": key, "nombre": x.get("n", key), "5h": None, "w": None,
                    "nota": "en curso" if running else ""}
            for win, rk in (("5h", "r5"), ("w", "rw")):
                if x.get(win) is None or y.get(win) is None:
                    continue
                reset = x.get(rk)
                if reset and a["ts"] < reset <= b["ts"]:          # la ventana se reinició en el medio
                    item["nota"] = "reinició"
                    continue
                delta = y[win] - x[win]
                if delta < -0.5:                                     # bajó sin reinicio informado: no fiable
                    item["nota"] = "reinició"
                    continue
                item[win] = max(0.0, delta)
            out.append(item)
        return out


def fmt(delta):
    if delta is None:
        return "—"
    return "+%d%%" % round(delta) if delta >= 0.5 else "+0%"


def summary(items, window="5h"):
    """Texto corto: '+3%' (suma de las cuentas del agente) o '—'."""
    vals = [i[window] for i in items if i.get(window) is not None]
    if not vals:
        return "—" if not items else ("reinició" if any(i["nota"] == "reinició" for i in items) else "—")
    return fmt(sum(vals))
