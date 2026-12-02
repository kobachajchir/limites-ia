"""Núcleo de Límites IA: configuración y lectores de uso por proveedor.

Cada cuenta produce dos ventanas ("5h" y "week") con:
    used_pct    0..100 (o None si no hay datos)
    resets_at   epoch en segundos (o None)
    source      "exacto" | "estimado" | "manual" | "sin datos"
    updated_at  epoch del dato
    detail      texto corto opcional

No se leen ni se muestran credenciales: de ~/.codex-switcher/accounts.json sólo se
toman el nombre, el plan y el account_id para atribuir las sesiones a cada cuenta.
"""
import datetime as _dt
import glob
import json
import os
import re
import time

APP_NAME = "LimitesIA"


def _data_dir():
    """Carpeta de datos: 1) LIMITES_IA_DATA, 2) 'datos' junto al programa (instalación portable, p. ej. en D:),
    3) %APPDATA%\\LimitesIA. La portable evita el AppData aislado de las apps de la Tienda (MSIX)."""
    env = os.environ.get("LIMITES_IA_DATA")
    if env:
        return env
    portable = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "datos")
    if os.path.isdir(portable):
        return portable
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~/.config"), APP_NAME)


CONFIG_DIR = _data_dir()
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
H5 = 5 * 3600
WEEK = 7 * 24 * 3600

PALETTE = ["#10a37f", "#d97757", "#4f8cff", "#b06ef5", "#e8b931", "#e5534b", "#2fb7c4", "#8bc34a"]

# ~/.codex = el workspace activo en la app; las otras dos, logins fijos por workspace (codex-login.ps1)
CODEX_HOMES = ["~/.codex", "~/.codex-personal", "~/.codex-business"]

DEFAULT_CLAUDE = {
    "limit_5h": 3_000_000,       # unidades ponderadas (ver weights); calibrable
    "limit_week": 40_000_000,
    "week_anchor": None,         # "2026-12-04T10:00" = un reinicio semanal conocido; None = ventana móvil
    "weights": {"input": 1.0, "output": 1.0, "cache_creation": 1.0, "cache_read": 0.1},
    "claude_dir": "~/.claude",
}


# ============================================================ configuración
def _read_json(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as fh:  # -sig: tolera archivos guardados con BOM (Bloc de notas)
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save_config(cfg):
    _account_ids(cfg)
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_FILE)


def _account_ids(cfg):
    from uuid import uuid4
    changed = False
    seen = set()
    for account in cfg.get('accounts', []):
        key = account.get('id')
        if not isinstance(key, str) or not key or key in seen:
            key = account['id'] = uuid4().hex
            changed = True
        seen.add(key)
    return changed


def discover_codex_accounts(switcher="~/.codex-switcher/accounts.json"):
    """Devuelve [{name, plan, account_id}] del codex-switcher (sin tokens)."""
    data = _read_json(os.path.expanduser(switcher), {}) or {}
    out = []
    for i, a in enumerate(data.get("accounts") or []):
        aid = (a.get("auth_data") or {}).get("account_id")
        if not aid:
            continue
        out.append({"name": a.get("name") or "Codex %d" % (i + 1),
                    "plan": a.get("plan_type") or "", "account_id": aid})
    return out


def default_accounts():
    """v2: cuentas con lectura exacta y automática."""
    return [
        {"name": "Codex", "type": "codex_workspaces", "codex_homes": CODEX_HOMES,
         "names": {}, "color": PALETTE[0]},
        dict({"name": "Claude", "type": "claude_exact", "color": PALETTE[1]}, **DEFAULT_CLAUDE),
        {"name": "Antigravity · Gemini", "type": "antigravity", "group": "gemini", "color": PALETTE[2]},
        {"name": "Antigravity · Claude/GPT", "type": "antigravity", "group": "3p", "color": PALETTE[6]},
    ]


def default_config():
    return {"version": 3, "refresh_seconds": 60, "position": None, "expanded": False,
            "opacity": 0.96, "accounts": default_accounts(), "autostart_from_mcp": True}


def migrate(cfg):
    """v1 -> v3 / v2 -> v3."""
    if cfg.get("version", 1) == 2:
        # v2 -> v3: las dos filas fijas de Codex pasan a una entrada que detecta todos los workspaces
        accs = [a for a in cfg.get("accounts", []) if a.get("type") != "codex_live"]
        accs.insert(0, default_accounts()[0])
        cfg["accounts"], cfg["version"] = accs, 3
        return cfg, True
    if cfg.get("version", 1) >= 3:
        return cfg, False
    old_claude = next((a for a in cfg.get("accounts", []) if a.get("type") == "claude"), None)
    accounts = default_accounts()
    if old_claude:
        for k in ("limit_5h", "limit_week", "week_anchor", "calibrated_5h", "calibrated_week", "weights"):
            if old_claude.get(k) is not None:
                accounts[1][k] = old_claude[k]
    cfg["accounts"] = accounts
    cfg["version"] = 3
    cfg.setdefault("autostart_from_mcp", True)
    return cfg, True


def load_config():
    cfg = _read_json(CONFIG_FILE)
    if not cfg:
        cfg = default_config()
        save_config(cfg)
    cfg, changed = migrate(cfg)
    if _account_ids(cfg) or changed:
        save_config(cfg)
    cfg.setdefault("refresh_seconds", 60)
    cfg.setdefault("accounts", [])
    for i, a in enumerate(cfg["accounts"]):
        a.setdefault("color", PALETTE[i % len(PALETTE)])
        if a.get("type") in ("claude", "claude_exact"):
            for k, v in DEFAULT_CLAUDE.items():
                a.setdefault(k, v)
        if a.get("type") == "manual":
            a.setdefault("manual", {})
        if a.get("type") == "codex_workspaces":
            homes = a.setdefault("codex_homes", list(CODEX_HOMES))
            for h in CODEX_HOMES:
                if h not in homes:
                    homes.append(h)
    return cfg


# ============================================================ utilidades
def parse_duration(text):
    """'2h30m', '3d 4h', '90m', '1.5h' -> segundos. None si no se entiende."""
    if text is None:
        return None
    s = str(text).strip().lower().replace(",", ".")
    if not s:
        return None
    total, found = 0.0, False
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(d|h|m|min|s)?", s):
        found = True
        n = float(num)
        unit = unit or "h"
        total += n * {"d": 86400, "h": 3600, "m": 60, "min": 60, "s": 1}[unit]
    return int(total) if found else None


def fmt_left(seconds):
    if seconds is None:
        return "—"
    seconds = max(0, int(seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d:
        return "%dd %dh" % (d, h)
    if h:
        return "%dh %02dm" % (h, m)
    return "%dm" % max(m, 1)


def fmt_ago(ts, now=None):
    if not ts:
        return "nunca"
    s = int((now or time.time()) - ts)
    if s < 90:
        return "recién"
    if s < 3600:
        return "hace %d min" % (s // 60)
    if s < 86400:
        return "hace %d h" % (s // 3600)
    return "hace %d d" % (s // 86400)


def _iso_ts(s):
    if not s:
        return None
    try:
        return _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _empty(source="sin datos", detail=""):
    return {"used_pct": None, "resets_at": None, "source": source, "updated_at": None, "detail": detail}


# ============================================================ Codex
_codex_cache = {}  # ruta -> (mtime, size, [(ts, account_id, rate_limits)])


def _scan_codex_file(path):
    st = os.stat(path)
    key = (st.st_mtime, st.st_size)
    hit = _codex_cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    acc, rows = None, []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if i == 0 or '"session_meta"' in line[:200]:
                try:
                    e = json.loads(line)
                    if e.get("type") == "session_meta":
                        acc = (e.get("payload") or {}).get("creator_account_id") or acc
                except ValueError:
                    pass
            if '"rate_limits"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            p = e.get("payload") or {}
            rl = p.get("rate_limits")
            if isinstance(rl, dict) and (rl.get("primary") or rl.get("secondary")):
                rows.append((_iso_ts(e.get("timestamp")) or st.st_mtime, acc, rl))
    _codex_cache[path] = (key, rows)
    return rows


def codex_usage(account, now=None):
    now = now or time.time()
    home = os.path.expanduser(account.get("codex_home") or "~/.codex")
    files = glob.glob(os.path.join(home, "sessions", "**", "*.jsonl"), recursive=True)
    files = [f for f in files if os.path.getmtime(f) > now - 9 * 86400]
    want = account.get("account_id")
    best = None
    for f in files:
        for ts, acc, rl in _scan_codex_file(f):
            if want and acc != want:
                continue
            if rl.get("limit_id") not in (None, "codex"):
                continue
            if best is None or ts > best[0]:
                best = (ts, rl)
    if not best:
        return {"5h": _empty(detail="usá esta cuenta en Codex una vez"),
                "week": _empty(detail="usá esta cuenta en Codex una vez")}
    ts, rl = best
    out = {}
    for name, key in (("5h", "primary"), ("week", "secondary")):
        w = rl.get(key) or {}
        if not w:
            out[name] = _empty()
            continue
        reset = w.get("resets_at")
        if reset is None and w.get("resets_in_seconds") is not None:
            reset = ts + w["resets_in_seconds"]
        used = float(w.get("used_percent") or 0)
        detail = ""
        if reset and reset <= now:  # la ventana ya se reinició desde el último dato
            used, detail = 0.0, "reiniciado"
            span = (w.get("window_minutes") or (300 if name == "5h" else 10080)) * 60
            while reset <= now:
                reset += span
        out[name] = {"used_pct": used, "resets_at": reset, "source": "exacto", "updated_at": ts,
                     "detail": detail}
    return out


# ============================================================ Claude (estimado)
_claude_cache = {}  # ruta -> (mtime, size, [(ts, units, msgid)])


def _claude_units(u, w):
    return (u.get("input_tokens", 0) * w.get("input", 1) + u.get("output_tokens", 0) * w.get("output", 1)
            + u.get("cache_creation_input_tokens", 0) * w.get("cache_creation", 1)
            + u.get("cache_read_input_tokens", 0) * w.get("cache_read", 0.1))


def _scan_claude_file(path, weights):
    st = os.stat(path)
    key = (st.st_mtime, st.st_size, json.dumps(weights, sort_keys=True))
    hit = _claude_cache.get(path)
    if hit and hit[0] == key:
        return hit[1]
    rows = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if '"usage"' not in line or '"assistant"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            msg = e.get("message") or {}
            u = msg.get("usage")
            ts = _iso_ts(e.get("timestamp"))
            if not isinstance(u, dict) or not ts:
                continue
            mid = "%s:%s" % (msg.get("id"), e.get("requestId"))
            rows.append((ts, _claude_units(u, weights), mid))
    _claude_cache[path] = (key, rows)
    return rows


def claude_events(account, now=None, horizon=8 * 86400):
    now = now or time.time()
    base = os.path.expanduser(account.get("claude_dir") or "~/.claude")
    files = glob.glob(os.path.join(base, "projects", "**", "*.jsonl"), recursive=True)
    seen, events = set(), []
    for f in files:
        if os.path.getmtime(f) < now - horizon:
            continue
        for ts, units, mid in _scan_claude_file(f, account.get("weights") or DEFAULT_CLAUDE["weights"]):
            if mid in seen:  # el streaming repite el mismo mensaje
                continue
            seen.add(mid)
            events.append((ts, units))
    events.sort()
    return events


def claude_block(events, now):
    """Bloques de 5 h como los de Claude: empiezan con el primer mensaje (redondeado a la hora)."""
    start, used = None, 0.0
    for ts, units in events:
        if start is None or ts >= start + H5:
            start = ts - (ts % 3600)
            used = 0.0
        used += units
    if start is None or now >= start + H5:
        return 0.0, None
    return used, start + H5


def claude_week(events, now, anchor):
    if anchor:
        a = _iso_ts(anchor)
        if a:
            # próximo reinicio semanal después de 'now'
            k = (now - a) // WEEK + 1
            reset = a + k * WEEK
            start = reset - WEEK
            return sum(u for t, u in events if t >= start), reset, True
    start = now - WEEK
    return sum(u for t, u in events if t >= start), None, False


def claude_usage(account, now=None):
    now = now or time.time()
    events = claude_events(account, now)
    used5, reset5 = claude_block(events, now)
    usedw, resetw, anchored = claude_week(events, now, account.get("week_anchor"))
    lim5 = float(account.get("limit_5h") or DEFAULT_CLAUDE["limit_5h"])
    limw = float(account.get("limit_week") or DEFAULT_CLAUDE["limit_week"])
    last = events[-1][0] if events else None
    cal5 = " · calibrado" if account.get("calibrated_5h") else ""
    calw = " · calibrado" if account.get("calibrated_week") else ""
    return {
        "5h": {"used_pct": min(100.0, used5 * 100 / lim5), "resets_at": reset5, "source": "estimado",
               "updated_at": last, "detail": ("sin uso en esta ventana" if not reset5 else "") + cal5,
               "units": used5},
        "week": {"used_pct": min(100.0, usedw * 100 / limw), "resets_at": resetw, "source": "estimado",
                 "updated_at": last, "detail": ("" if anchored else "ventana móvil de 7 días") + calw,
                 "units": usedw},
    }


def calibrate_claude(account, window, shown_pct, now=None):
    """El usuario mira el % que muestra Claude y el límite se ajusta para que coincida."""
    shown_pct = float(shown_pct)
    if not 0 < shown_pct <= 100:
        raise ValueError("El porcentaje tiene que estar entre 0 y 100 (y no ser 0).")
    data = claude_usage(account, now)[window]
    units = data.get("units") or 0
    if units <= 0:
        raise ValueError("No hay uso registrado en esa ventana para calibrar.")
    key = "limit_5h" if window == "5h" else "limit_week"
    account[key] = int(units * 100 / shown_pct)
    account["calibrated_" + window] = time.time()
    return account[key]


# ============================================================ manual (Antigravity u otras)
def manual_usage(account, now=None):
    now = now or time.time()
    out = {}
    for name in ("5h", "week"):
        m = (account.get("manual") or {}).get(name)
        if not m or m.get("used_pct") is None:
            out[name] = _empty("manual", "clic derecho → Cargar % manual")
            continue
        used, reset, detail = float(m["used_pct"]), m.get("resets_at"), ""
        if reset and reset <= now:
            used, detail = 0.0, "reiniciado"
            span = H5 if name == "5h" else WEEK
            while reset <= now:
                reset += span
        out[name] = {"used_pct": used, "resets_at": reset, "source": "manual", "updated_at": m.get("set_at"),
                     "detail": detail}
    return out


def set_manual(account, window, used_pct, reset_in_seconds, now=None):
    now = now or time.time()
    account.setdefault("manual", {})[window] = {
        "used_pct": max(0.0, min(100.0, float(used_pct))),
        "resets_at": now + reset_in_seconds if reset_in_seconds else None,
        "set_at": now,
    }


# ============================================================ API común
TYPE_LABEL = {"codex_workspaces": "Codex (todos los workspaces)", "codex_live": "Codex en vivo", "codex": "Codex (sesiones)", "claude_exact": "Claude",
              "claude": "Claude estimado", "antigravity": "Antigravity", "manual": "Manual"}


def providers():
    from . import live  # import tardío: live importa core
    return {"codex_workspaces": live.codex_workspaces_rows, "codex_live": live.codex_live_usage, "codex": codex_usage, "claude_exact": live.claude_usage,
            "claude": claude_usage, "antigravity": live.antigravity_usage, "manual": manual_usage}


PROVIDERS = TYPE_LABEL  # compatibilidad: las claves válidas


BAR_PROVIDERS = {'codex': 'Codex', 'claude': 'Claude', 'antigravity': 'Antigravity',
                 'copilot': 'GitHub Copilot', 'gemini_cli': 'Gemini CLI', 'deepseek': 'DeepSeek',
                 'grok': 'Grok', 'openrouter': 'OpenRouter', 'manual': 'Cuentas manuales'}


def provider_id(account):
    kind = account.get('type', '')
    if kind.startswith('codex'):
        return 'codex'
    if kind.startswith('claude'):
        return 'claude'
    return kind if kind in BAR_PROVIDERS else 'manual'


def row_key(account):
    parent = account.get('id') or 'auto:' + account.get('type', 'manual')
    workspace = account.get('workspace_key')
    return f'{parent}/{workspace}' if workspace else parent


def collect(cfg, now=None, *, autodetect=False, target=None, force=True):
    """Consulta todas las cuentas en paralelo (Codex en vivo tarda unos segundos por cuenta)."""
    import concurrent.futures as cf
    from . import providers_api, providers_local
    now = now or time.time()
    prov = providers()
    prov.update(copilot=providers_local.copilot_usage, gemini_cli=providers_local.gemini_usage,
                deepseek=providers_api.deepseek_usage, grok=providers_api.grok_usage,
                openrouter=providers_api.openrouter_usage)
    configured = cfg.get('accounts', [])
    known = {a.get('type') for a in configured}
    accounts = [a for a in configured if not a.get('hidden')]
    if autodetect:
        accounts.extend(a for a in providers_local.discover()+providers_api.discover() if a['type'] not in known)
    if target is not None:
        parent, workspace = target.get('id'), target.get('workspace_key')
        accounts = [a for a in accounts if a.get('id') == parent and
                    (parent or a.get('type') == target.get('type'))]

    def one(a):
        kind = a.get('type')
        fn = prov.get(kind, manual_usage)
        try:
            if target is not None:
                if kind == 'codex_workspaces' and workspace:
                    return fn(a, now, workspace=workspace, only_home=target.get('codex_home'))
                if kind in ('deepseek', 'grok', 'openrouter', 'copilot'):
                    return fn(a, now, force=force)
            return fn(a, now)
        except Exception:  # un proveedor roto no debe tirar el widget
            return {key: _empty('error', 'No se pudo leer el uso del proveedor')
                    for key, _ in a.get('windows', (('5h', '5 h'), ('week', 'Semana')))}

    with cf.ThreadPoolExecutor(max_workers=max(1, min(8, len(accounts)))) as ex:
        results = list(ex.map(one, accounts))
    out = []
    for a, d in zip(accounts, results):
        if isinstance(d, list):  # un proveedor que devuelve varias filas (p. ej. workspaces de Codex)
            out.extend({"account": dict(sub, id=a.get('id')), "data": data} for sub, data in d)
        else:
            out.append({"account": target if target is not None and target.get('workspace_key') else a, "data": d})
    return out


def main_print():
    cfg = load_config()
    now = time.time()
    for row in collect(cfg, now):
        a = row["account"]
        print("%s  [%s]" % (a["name"], TYPE_LABEL.get(a["type"], a["type"])))
        for w, label in (("5h", "5 h   "), ("week", "Semana")):
            d = row["data"][w]
            pct = d["used_pct"]
            free = "—" if pct is None else "%3.0f%% libre" % (100 - pct)
            left = fmt_left(d["resets_at"] - now) if d["resets_at"] else "—"
            print("   %s %-11s reinicia en %-8s %-9s %s %s" % (label, free, left, d["source"],
                                                              fmt_ago(d["updated_at"], now), d["detail"]))


if __name__ == "__main__":
    main_print()
