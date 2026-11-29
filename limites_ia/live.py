"""Lectores EXACTOS y automáticos.

- Codex:       `codex app-server` -> account/rateLimits/read (oficial; el propio Codex usa su login,
               este programa nunca toca tokens). Un CODEX_HOME por cuenta/workspace.
- Antigravity: servidor local de la app (language_server.exe) -> RetrieveUserQuotaSummary
               (5 h y semanal por grupo de modelos). Endpoint interno, no documentado.
- Claude:      la barra de estado oficial de Claude Code recibe rate_limits.five_hour/seven_day;
               claude_statusline.py los guarda en CLAUDE_SNAPSHOT y acá se leen.

Los datos exactos se guardan en STATE_FILE para mostrar el último valor conocido cuando la
app está cerrada (y considerar los reinicios que ya pasaron).
"""
import datetime as _dt
import glob
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import core

STATE_FILE = os.path.join(core.CONFIG_DIR, "state.json")
CLAUDE_SNAPSHOT = os.path.join(core.CONFIG_DIR, "claude_rate_limits.json")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
_lock = threading.Lock()


# ------------------------------------------------------------------ estado
def _load_state():
    return core._read_json(STATE_FILE, {}) or {}


def _save_state(key, value):
    with _lock:
        st = _load_state()
        st[key] = value
        os.makedirs(core.CONFIG_DIR, exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, STATE_FILE)


def _iso(s):
    if s in (None, ""):
        return None
    if isinstance(s, (int, float)):
        return float(s)
    try:
        return _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _window(used, reset, ts, span, source="exacto", detail="", now=None):
    """Arma una ventana; si el reinicio ya pasó, la muestra como 0% usado."""
    now = now or time.time()
    if used is None:
        return core._empty(source if source != "exacto" else "sin datos", detail)
    if reset and reset <= now:
        used, detail = 0.0, "reiniciado"
        while reset <= now:
            reset += span
    return {"used_pct": max(0.0, min(100.0, float(used))), "resets_at": reset, "source": source,
            "updated_at": ts, "detail": detail}


# ------------------------------------------------------------------ Codex en vivo
def codex_exe():
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "OpenAI", "Codex", "bin", "*", "codex.exe")
    hits = sorted(glob.glob(base), key=os.path.getmtime, reverse=True)
    return hits[0] if hits else shutil.which("codex")


def codex_rate_limits(codex_home, timeout=20, with_account=False):
    """Consulta oficial a `codex app-server`. Devuelve (dict|None, error|None);
    con with_account=True devuelve (dict|None, account|None, error|None)."""
    exe = codex_exe()
    if not exe:
        return None, "no encuentro codex"
    home = os.path.expanduser(codex_home or "~/.codex")
    if not os.path.isfile(os.path.join(home, "auth.json")):
        msg = "sin sesión en %s" % os.path.basename(home)
        return (None, None, msg) if with_account else (None, msg)
    env = dict(os.environ, CODEX_HOME=home)
    try:
        p = subprocess.Popen([exe, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=env, creationflags=NO_WINDOW)
    except OSError as e:
        return (None, None, str(e)[:60]) if with_account else (None, str(e)[:60])
    result, err, account = [None], [None], [None]
    done = threading.Event()

    def reader():
        for raw in p.stdout:
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if msg.get("id") == 3:
                account[0] = (msg.get("result") or {}).get("account")
            if msg.get("id") == 2:
                if "result" in msg:
                    result[0] = msg["result"]
                else:
                    err[0] = (msg.get("error") or {}).get("message", "error")[:80]
            if result[0] is not None or err[0]:
                if not with_account or account[0] is not None or msg.get("id") == 3:
                    done.set()
                    return

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    try:
        for m in ({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"clientInfo": {"name": "limites-ia", "version": "2.0"}}},
                  {"jsonrpc": "2.0", "method": "initialized"},
                  {"jsonrpc": "2.0", "id": 3, "method": "account/read", "params": {}},
                  {"jsonrpc": "2.0", "id": 2, "method": "account/rateLimits/read",
                   "params": {"excludeResetCreditDetails": False}}):
            p.stdin.write((json.dumps(m) + "\n").encode())
            p.stdin.flush()
        done.wait(timeout)
    except OSError as e:
        err[0] = str(e)[:60]
    finally:
        try:
            p.kill()
        except OSError:
            pass
    if result[0] is None and not err[0]:
        err[0] = "Codex no respondió"
    if with_account:
        return result[0], account[0], err[0]
    return result[0], err[0]


def _banked_resets(response):
    """Separar los otorgamientos canjeables de los créditos y ventanas regulares."""
    summary = (response or {}).get("rateLimitResetCredits")
    if not isinstance(summary, dict):
        return None
    count = summary.get("availableCount")
    if type(count) is not int or count < 0:
        return None
    details = summary.get("credits")
    entries, seen = [], set()
    for item in details if isinstance(details, list) else ():
        if not isinstance(item, dict) or item.get("status") != "available":
            continue
        credit_id = item.get("id")
        if not isinstance(credit_id, str) or not credit_id or credit_id in seen:
            continue
        seen.add(credit_id)
        expires = item.get("expiresAt")
        title = item.get("title")
        label = " ".join(title.split())[:80] if isinstance(title, str) else ""
        expiration_known = "expiresAt" in item and (
            expires is None or type(expires) is int and 0 < expires < 253402214400)
        entries.append({
            "type": label or ("Reset de límites de Codex" if item.get("resetType") == "codexRateLimits"
                              else "Tipo no informado"),
            "expires_at": expires if expiration_known else None,
            "expiration_known": expiration_known,
        })
    account = response.get("accountId")
    return {"count": count, "entries": entries[:count],
            "account_key": account if isinstance(account, str) else None}


def codex_live_usage(account, now=None):
    now = now or time.time()
    home = account.get("codex_home") or "~/.codex"
    key = "codex:" + os.path.normcase(os.path.expanduser(home))
    res, err = codex_rate_limits(home)
    if res:
        rl = (res.get("rateLimitsByLimitId") or {}).get("codex") or res.get("rateLimits") or {}
        snap = {"ts": now, "plan": rl.get("planType"), "rl": rl,
                "reached": rl.get("rateLimitReachedType")}
        _save_state(key, snap)
    else:
        snap = _load_state().get(key)
        if not snap:
            msg = err or "sin datos"
            if "sin sesión" in msg:
                msg += " · ver manual (codex login)"
            return {"5h": core._empty(detail=msg), "week": core._empty(detail=msg)}
    rl, ts = snap["rl"], snap["ts"]
    stale = "" if res else "último dato · %s" % (err or "sin conexión")
    out = {}
    for name, k, span in (("5h", "primary", core.H5), ("week", "secondary", core.WEEK)):
        w = rl.get(k) or {}
        if not w:
            out[name] = core._empty(detail="este plan no tiene límite " + ("de 5 h" if name == "5h" else "semanal"))
            continue
        out[name] = _window(w.get("usedPercent"), w.get("resetsAt"), ts,
                            (w.get("windowDurationMins") or span // 60) * 60, detail=stale, now=now)
    out["plan"] = snap.get("plan")
    if res:
        out["banked_resets"] = _banked_resets(res)
    return out


# ------------------------------------------------------------------ Antigravity
_agy_cache = {"pid": None, "port": None, "scheme": None}


def _ps(cmd):
    return subprocess.check_output(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                                   text=True, encoding="utf-8", errors="replace", timeout=20,
                                   creationflags=NO_WINDOW)


def _agy_process():
    """(pid, csrf) del language_server de la app de Antigravity, o (None, None)."""
    if os.name != "nt":
        return None, None
    out = _ps("Get-CimInstance Win32_Process -Filter \"Name='language_server.exe'\" | "
              "ForEach-Object { $_.ProcessId.ToString() + '|' + $_.CommandLine }")
    for line in out.splitlines():
        if "|" not in line or "antigravity" not in line.lower():
            continue
        pid, cl = line.split("|", 1)
        m = re.search(r"--csrf_token[= ]+(\S+)", cl)
        if m:
            return int(pid), m.group(1)
    return None, None


def _listening_ports(pid):
    out = subprocess.check_output(["netstat", "-ano", "-p", "tcp"], text=True, errors="replace",
                                  timeout=15, creationflags=NO_WINDOW)
    ports = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3].upper() in ("LISTENING", "ESCUCHANDO") and parts[4] == str(pid):
            m = re.search(r":(\d+)$", parts[1])
            if m and parts[1].startswith(("127.0.0.1", "[::1]", "0.0.0.0")):
                ports.append(int(m.group(1)))
    return ports


def _agy_post(scheme, port, method, csrf, timeout=6):
    import ssl
    url = "%s://127.0.0.1:%d/exa.language_server_pb.LanguageServerService/%s" % (scheme, port, method)
    body = json.dumps({"metadata": {"ideName": "antigravity", "extensionName": "antigravity",
                                    "locale": "es", "ideVersion": "unknown"}}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "Connect-Protocol-Version": "1", "X-Codeium-Csrf-Token": csrf})
    ctx = None
    if scheme == "https":
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # certificado propio, sólo 127.0.0.1
    with urllib.request.urlopen(req, context=ctx, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def antigravity_snapshot(now=None):
    """Consulta la app abierta; guarda y devuelve {ts, groups:{gemini|3p:{5h,week}}}. None si está cerrada."""
    now = now or time.time()
    pid, csrf = _agy_process()
    if not pid:
        return None
    tries = []
    if _agy_cache["pid"] == pid and _agy_cache["port"]:
        tries.append((_agy_cache["scheme"], _agy_cache["port"]))
    for port in _listening_ports(pid):
        tries += [("http", port), ("https", port)]
    data = None
    for scheme, port in tries:
        try:
            data = _agy_post(scheme, port, "RetrieveUserQuotaSummary", csrf)
            _agy_cache.update(pid=pid, port=port, scheme=scheme)
            break
        except (urllib.error.URLError, OSError, ValueError):
            continue
    if not data:
        return None
    groups = {}
    for g in (data.get("response") or {}).get("groups") or []:
        name = (g.get("displayName") or "").lower()
        gid = "gemini" if "gemini" in name else "3p"
        entry = groups.setdefault(gid, {"label": g.get("displayName")})
        for b in g.get("buckets") or []:
            win = "week" if (b.get("window") == "weekly" or "weekly" in (b.get("bucketId") or "")) else "5h"
            frac = b.get("remainingFraction")
            entry[win] = {"used": None if frac is None else (1 - float(frac)) * 100,
                          "reset": _iso(b.get("resetTime"))}
    snap = {"ts": now, "groups": groups}
    _save_state("antigravity", snap)
    return snap


def antigravity_usage(account, now=None):
    now = now or time.time()
    try:
        snap = antigravity_snapshot(now)
        live = snap is not None
    except Exception:
        snap, live = None, False
    if not snap:
        snap = _load_state().get("antigravity")
    if not snap:
        msg = "abrí Antigravity una vez"
        return {"5h": core._empty(detail=msg), "week": core._empty(detail=msg)}
    g = (snap.get("groups") or {}).get(account.get("group") or "gemini") or {}
    detail = "" if live else "Antigravity cerrado · último dato"
    out = {}
    for win, span in (("5h", core.H5), ("week", core.WEEK)):
        w = g.get(win)
        if not w:
            out[win] = core._empty(detail="sin este límite")
            continue
        # sin resetTime y 100% libre = ventana sin usar todavía
        out[win] = _window(w["used"], w["reset"], snap["ts"], span, detail=detail, now=now)
    return out


# ------------------------------------------------------------------ Claude exacto
def claude_usage(account, now=None):
    """Exacto: 1) endpoint de uso (si está activado y hay login del CLI), 2) barra de estado de
    Claude Code, 3) el más reciente guardado. Si no hay nada, estimado por tokens."""
    now = now or time.time()
    est = core.claude_usage(account, now)
    cands = []
    api_err = None
    if account.get("use_api", True):
        snap_api, api_err = claude_api_snapshot(account, now)
        cands.append(snap_api or _load_state().get("claude_api"))
    cands.append(core._read_json(CLAUDE_SNAPSHOT))
    cands = [c for c in cands if c and c.get("ts")]
    snap = max(cands, key=lambda c: c["ts"]) if cands else None
    if not snap or account.get("exact") is False:
        # Sin dato exacto: una estimación SIN calibrar sólo confunde (puede marcar 0% libre).
        for win, w in est.items():
            if not account.get("calibrated_" + win):
                est[win] = core._empty("sin datos", api_err or "iniciá sesión en el Claude CLI")
            elif api_err:
                w["detail"] = api_err
        for w in est.values():
            w["detail"] = (w.get("detail") or "") or "conectá Claude (manual)"
        return est
    out = {}
    for win, key, span in (("5h", "five_hour", core.H5), ("week", "seven_day", core.WEEK)):
        w = snap.get(key)
        if not w or w.get("used_percentage") is None:
            out[win] = est[win]
            continue
        stale = "último dato" + (" · " + api_err if api_err else "") if now - snap["ts"] > 900 else ""
        out[win] = _window(w["used_percentage"], _iso(w.get("resets_at")), snap.get("ts"), span,
                           detail=stale, now=now)
        # autocalibrar la estimación para cuando no haya barra de estado activa
        units = est[win].get("units") or 0
        pct = float(w["used_percentage"])
        if pct >= 5 and units > 0 and out[win]["detail"] != "reiniciado":
            account["limit_5h" if win == "5h" else "limit_week"] = int(units * 100 / pct)
            account["calibrated_" + win] = now
    return out


# ------------------------------------------------------------------ Codex: todos los workspaces
BUSINESS_PLANS = ("team", "business", "enterprise", "edu", "education", "k12")


def _norm_rl(rl):
    """Normaliza límites de app-server (camelCase) o de sesiones (snake_case)."""
    out = {}
    for win, k, span in (("5h", "primary", core.H5), ("week", "secondary", core.WEEK)):
        w = rl.get(k) or {}
        if not w:
            continue
        used = w.get("usedPercent", w.get("used_percent"))
        reset = w.get("resetsAt", w.get("resets_at"))
        mins = w.get("windowDurationMins", w.get("window_minutes"))
        out[win] = {"used": used, "reset": reset, "span": (mins * 60) if mins else span}
    return out


def _ws_default_name(plan, wsname):
    if (plan or "").lower() in BUSINESS_PLANS:
        return "Business"
    return "Personal"


def codex_workspaces_rows(account, now=None):
    """Una fila por workspace de Codex conocido. El activo (en cada CODEX_HOME) va en vivo;
    los demás muestran su último dato, guardado cuando estuvieron activos."""
    now = now or time.time()
    st = _load_state().get("codex_ws") or {}
    homes = account.get("codex_homes") or list(core.CODEX_HOMES)
    active, errors, banked = set(), [], {}
    for home in homes:
        if not os.path.isfile(os.path.join(os.path.expanduser(home), "auth.json")):
            continue
        res, acc, err = codex_rate_limits(home, with_account=True)
        if not res:
            errors.append(err)
            continue
        rl = (res.get("rateLimitsByLimitId") or {}).get("codex") or res.get("rateLimits") or {}
        plan = rl.get("planType") or (acc or {}).get("planType")
        key = res.get("accountId") or "%s:%s" % (plan, (acc or {}).get("workspaceName"))
        st[key] = {"plan": plan, "live_plan": plan, "ws": (acc or {}).get("workspaceName"), "ts": now,
                   "win": _norm_rl(rl), "home": home, "live": True}
        active.add(key)
        banked[key] = _banked_resets(res)
    # Sembrar con las sesiones guardadas (registran el id de cuenta de cada sesión)
    try:
        home0 = os.path.expanduser(homes[0])
        files = glob.glob(os.path.join(home0, "sessions", "**", "*.jsonl"), recursive=True)
        for f in [f for f in files if os.path.getmtime(f) > now - 9 * 86400]:
            for ts, acc_id, rl in core._scan_codex_file(f):
                if not acc_id or rl.get("limit_id") not in (None, "codex"):
                    continue
                # Una sesión creada con una cuenta puede seguir en OTRO workspace si la app cambió de
                # workspace en el medio: el plan de los límites es el real. Se asignan a la cuenta que se
                # vio EN VIVO con ese plan, no a la que creó la sesión (si no, aparece "team" dos veces).
                plan = rl.get("plan_type")
                key = acc_id
                own = st.get(acc_id, {}).get("live_plan")
                if plan and own != plan:
                    owner = next((k for k, v in st.items() if v.get("live_plan") == plan), None)
                    if owner is not None:
                        key = owner
                    elif own:
                        continue  # plan que no corresponde a ninguna cuenta conocida: no inventar filas
                cur = st.get(key)
                # Reparación: una cuenta sin plan confirmado en vivo que dice tener el plan que OTRA cuenta
                # tiene confirmado quedó contaminada por una versión anterior: se reemplaza aunque sea más nueva.
                tainted = bool(cur) and not cur.get("live_plan") and cur.get("plan") != plan and any(
                    v.get("live_plan") == cur.get("plan") for k2, v in st.items() if k2 != key)
                if cur is None or tainted or ts > cur.get("ts", 0):
                    live_plan = (cur or {}).get("live_plan")
                    st[key] = {"plan": live_plan or plan or (cur or {}).get("plan"), "live_plan": live_plan,
                               "ws": (cur or {}).get("ws"), "ts": ts, "win": _norm_rl(rl), "live": False}
    except Exception:
        pass
    _save_state("codex_ws", st)

    names = account.get("names") or {}
    hidden = set(account.get("hidden_ids") or [])
    rows = []
    for i, (key, s) in enumerate(sorted(st.items(), key=lambda kv: (kv[1].get("plan") or "", kv[0]))):
        if key in hidden or now - s.get("ts", 0) > 14 * 86400:
            continue
        name = names.get(key) or _ws_default_name(s.get("plan"), s.get("ws"))
        is_live = key in active
        detail = "" if is_live else "inactivo · último dato"
        data = {"banked_resets": banked[key]} if key in banked else {}
        for win, span in (("5h", core.H5), ("week", core.WEEK)):
            w = (s.get("win") or {}).get(win)
            if not w:
                data[win] = core._empty(detail="este plan no tiene este límite")
                continue
            data[win] = _window(w.get("used"), w.get("reset"), s["ts"], w.get("span") or span,
                                detail=detail, now=now)
        plan = s.get("plan") or "?"
        sub = {"name": "%s · %s (%s)" % (account.get("name", "Codex"), name, plan), "type": "codex_live",
               "color": core.PALETTE[(i * 3) % len(core.PALETTE)] if not names.get(key + ":color") else
               names[key + ":color"], "workspace_key": key, "parent": account.get("name")}
        rows.append((sub, data))
    if not rows:
        msg = (errors[0] if errors else "abrí Codex una vez")
        rows.append((dict(account), {"5h": core._empty(detail=msg), "week": core._empty(detail=msg)}))
    # el activo primero
    rows.sort(key=lambda r: 0 if r[1]["5h"].get("detail", "") == "" else 1)
    return rows

# ------------------------------------------------------------------ Claude: endpoint de uso (no oficial)
CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
_claude_api = {"ts": 0, "snap": None, "err": None}


def _claude_token(claude_dir):
    """Token OAuth del login del Claude CLI. Sólo se usa para pedir el uso a api.anthropic.com."""
    path = os.path.join(os.path.expanduser(claude_dir or "~/.claude"), ".credentials.json")
    data = core._read_json(path) or {}
    o = data.get("claudeAiOauth") or {}
    tok, exp = o.get("accessToken"), o.get("expiresAt")
    if not tok:
        return None, "iniciá sesión en el Claude CLI (claude → /login)"
    if exp and exp / 1000.0 < time.time() + 30:
        return None, "token vencido · abrí el Claude CLI para renovarlo"
    return tok, None


def claude_api_snapshot(account, now=None, min_interval=55):
    """Consulta GET /api/oauth/usage (lo usan herramientas de la comunidad; puede cambiar sin aviso)."""
    now = now or time.time()
    if now - _claude_api["ts"] < min_interval:
        return _claude_api["snap"], _claude_api["err"]
    _claude_api["ts"] = now
    tok, err = _claude_token(account.get("claude_dir"))
    if not tok:
        _claude_api.update(snap=None, err=err)
        return None, err
    req = urllib.request.Request(CLAUDE_USAGE_URL, headers={
        "Authorization": "Bearer " + tok, "anthropic-beta": "oauth-2025-04-20",
        "Accept": "application/json", "User-Agent": "limites-ia/2"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        msg = {401: "token rechazado · abrí el Claude CLI", 429: "límite de consultas, reintento luego"}.get(
            e.code, "HTTP %d" % e.code)
        _claude_api.update(snap=None, err=msg)
        return None, msg
    except (urllib.error.URLError, OSError, ValueError) as e:
        _claude_api.update(snap=None, err="sin conexión")
        return None, "sin conexión"
    snap = {"ts": now}
    for key in ("five_hour", "seven_day", "seven_day_opus", "seven_day_sonnet"):
        w = data.get(key)
        if isinstance(w, dict) and w.get("utilization") is not None:
            snap[key] = {"used_percentage": float(w["utilization"]), "resets_at": _iso(w.get("resets_at"))}
    _save_state("claude_api", snap)
    _claude_api.update(snap=snap, err=None)
    return snap, None
