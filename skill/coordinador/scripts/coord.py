#!/usr/bin/env python3
"""coord - coordinador PENSADOR / EJECUTOR entre agentes de IA.

Un agente piensa (planifica, revisa) y otro ejecuta (edita, corre comandos, usa apps).
Lo que viaja entre ellos se reduce al mínimo: un brief corto de ida y un reporte JSON
compacto de vuelta. El log completo queda en disco (.coord/<id>/) y sólo se lee si hace falta.

  modo       on | auto | off: encender o apagar el modo coordinador
  config     ver / cambiar roles (thinker, executor), preguntar cada vez, modelos
  plan       crear un plan por secciones (T1, T2...) o ver su avance
  delegate   el pensador le pasa una tarea (o una sección del plan) al ejecutor -> reporte compacto
  section    imprimir sólo algunas secciones de un plan (lo usa el ejecutor)
  consult    el ejecutor le pide un plan al pensador              -> plan compacto
  continue   seguir una corrida reanudando la sesión del otro agente (no re-explica)
  wait       esperar una corrida en segundo plano / traspaso a Antigravity
  tail       ver el progreso (una línea por comando/archivo) de una corrida
  list       corridas recientes en este directorio
  skills     skills instaladas en un agente
  doctor     verificar agentes y entorno
"""
from __future__ import print_function

import argparse
from limites_ia_chat import origin_id, rename_codex, session_id, topic_title
from limites_ia_models import effort_args, preference, valid_effort
import limites_ia_expression as expression
import datetime
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_FILE = os.path.join(SKILL_DIR, "config", "agents.json")
SCHEMA_FILE = os.path.join(SKILL_DIR, "config", "report.schema.json")
COORD_HOME = os.path.expanduser(os.environ.get("AGENT_COORD_HOME") or "~/.agent-coordinator")
CONFIG_FILE = os.path.join(COORD_HOME, "config.json")
RUNS_DIRNAME = ".coord"

DEFAULT_CONFIG = {
    "thinker": "claude",
    "executor": "codex",
    # auto = sólo cuando el usuario lo pide | on = coordinar tareas grandes sin pedirlo | off = nunca delegar
    "mode": "auto",
    "ask_each_time": True,
    # Qué hacer si la tarea necesita algo que el sandbox no permite (apps, red, fuera de cwd):
    # preguntar | pensador-corre | preparar | sin-sandbox | sin-delegar
    "gui_mode": "preguntar",
    "watch": False,
    "summary_words": 80,
    "timeout_min": 60,
    "agents": {
        # windows_sandbox: el modo "elevated" de la app de Codex falla fuera de la app
        # (SetNamedSecurityInfoW error 5); "unelevated" sigue aislado. null = usar el de config.toml.
        "codex": {"model": None, "extra_args": [], "windows_sandbox": "unelevated" if os.name == "nt" else None},
        "claude": {"model": None, "extra_args": [], "permission_mode": "acceptEdits"},
        "antigravity": {},
        "gemini-cli": {"model": None, "extra_args": []},
    },
}


# ============================================================================ util
def die(msg, code=2):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(code)


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (IOError, OSError, ValueError):
        return default


def save_json(path, data):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    os.replace(tmp, path)


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def read_text(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except (IOError, OSError):
        return default


def now():
    return datetime.datetime.now().replace(microsecond=0).isoformat()


def expand(value):
    def repl(m):
        v = os.environ.get(m.group(1))
        return v if v else (m.group(3) or "")
    value = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:-([^}]*))?\}", repl, value)
    return os.path.expanduser(value)


def registry():
    reg = load_json(AGENTS_FILE)
    if not reg:
        die("No pude leer " + AGENTS_FILE)
    return {k: v for k, v in reg.items() if not k.startswith("_")}


def agent_spec(name):
    reg = registry()
    if name not in reg:
        die("Agente desconocido '%s'. Opciones: %s" % (name, ", ".join(reg)))
    return reg[name]


def detect(name):
    for cand in agent_spec(name).get("detect", []):
        c = expand(cand)
        if "*" in c:
            hits = sorted(glob.glob(c), key=os.path.getmtime, reverse=True)
            if hits:
                return hits[0]
        elif os.path.isabs(c):
            if os.path.isfile(c):
                return c
        else:
            w = shutil.which(c)
            if w:
                return w
    return None


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    user = load_json(CONFIG_FILE, {}) or {}
    for k, v in user.items():
        if k == "agents" and isinstance(v, dict):
            for ag, opts in v.items():
                cfg["agents"].setdefault(ag, {}).update(opts or {})
        else:
            cfg[k] = v
    return cfg


def agent_opts(cfg, name):
    return cfg.get("agents", {}).get(name, {}) or {}


def whoami():
    """Agente host de esta copia de la skill (lo escribe el instalador)."""
    host = (load_json(os.path.join(SKILL_DIR, "config", "agent.json"), {}) or {}).get("host_agent")
    return host if isinstance(host, str) else None


def skill_installed(agent, skill, cwd):
    spec = agent_spec(agent)
    for base in (os.path.join(cwd, spec.get("workspace_dir", "")), expand(spec.get("global_dir", ""))):
        if os.path.isfile(os.path.join(base, skill, "SKILL.md")):
            return True
    return False


def words(text, n):
    w = (text or "").split()
    return " ".join(w[:n]) + (" …" if len(w) > n else "")


# ======================================================================== runs dir
def runs_root(cwd):
    root = os.path.join(cwd, RUNS_DIRNAME)
    if not os.path.isdir(root):
        os.makedirs(root)
        write_text(os.path.join(root, ".gitignore"), "*\n")
    return root


def new_run(cwd):
    from limites_ia_archive import location, prepare_destination
    config = load_config()
    root = prepare_destination(cwd, config) if location(config) else runs_root(cwd)
    rid = datetime.datetime.now().strftime("%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
    path = os.path.join(root, rid)
    os.makedirs(path)
    return rid, path


def find_run(rid, cwd):
    from limites_ia_archive import project_metadata
    if os.path.isdir(rid) and os.path.isfile(os.path.join(rid, "meta.json")):
        return os.path.abspath(rid)
    metas = list(project_metadata(cwd, load_config()))
    if rid in ("last", "ultimo", "último"):
        if not metas:
            die("No hay actividad en " + cwd)
        return str(max(metas, key=os.path.getmtime).parent)
    exact = next((meta for meta in metas if meta.parent.name == rid), None)
    if exact:
        return str(exact.parent)
    hits = [meta for meta in metas if rid in meta.parent.name]
    if len(hits) == 1:
        return str(hits[0].parent)
    die("No encuentro la ejecución '%s' en %s" % (rid, cwd))


def meta_of(run):
    return load_json(os.path.join(run, "meta.json"), {}) or {}


def set_meta(run, **kw):
    m = meta_of(run)
    m.update(kw)
    save_json(os.path.join(run, "meta.json"), m)
    # Límites IA: aviso opcional de ciclo de vida. El CLI sigue aunque el widget no esté.
    if "status" in kw or "session_id" in kw:
        try:
            from limites_ia_signal import notify
            report = (load_json(os.path.join(run, "report.json"), {}) or {}) if m["status"] in ("done", "failed") else None
            notify(m, report.get("status") if report else None, report)
        except Exception:
            pass
    return m


# ========================================================================= prompts
def contract(cfg, report_path=None):
    n = cfg.get("summary_words", 80)
    dest = ("escribí ESE JSON (y nada más) en el archivo:\n  %s\ny respondé sólo \"listo\"." % report_path
            if report_path else "tu ÚLTIMO mensaje debe ser SÓLO ese JSON, sin texto alrededor.")
    return (
        "\n---\nCONTRATO DE COORDINACIÓN (sos el EJECUTOR; ahorrá tokens):\n"
        "- Trabajá de forma autónoma; no pidas confirmación ni expliques el proceso.\n"
        "- Si algo necesita red/permiso o una acción destructiva que no podés hacer, saltealo y anotalo en questions.\n"
        "- Corré vos los criterios de ACEPTACIÓN y reportá cada uno en checks.\n"
        "- Al terminar, " + dest + "\n"
        '{"status":"ok|partial|failed|blocked","summary":"<= %d palabras","files_changed":["rutas"],'
        '"checks":[{"cmd":"comando","ok":true,"note":"<= 12 palabras"}],"questions":["..."],"next":["..."]}\n' % n
    )


def consult_prompt(cfg, me, question):
    n = cfg.get("summary_words", 80) * 3
    return (
        "Sos el PENSADOR. El agente %s va a ejecutar lo que propongas. NO edites archivos ni "
        "ejecutes cambios; podés leer el código del directorio actual si hace falta.\n\n"
        "%s\n\n---\nRespondé SÓLO con este formato, máximo %d palabras en total:\n"
        "PLAN:\n1. paso accionable (rutas/comandos concretos)\n...\n"
        "RIESGOS: hasta 3, una línea cada uno\n"
        "ACEPTACIÓN: comandos para verificar que quedó bien\n" % (me or "ejecutor", question.strip(), n)
    )


# ========================================================================= drivers
def build_cmd(agent, role, cfg, run, resume_sid=None):
    """Devuelve (cmd, prompt_via, output_file|None)."""
    spec = agent_spec(agent)
    exe = detect(agent)
    driver = spec.get("driver", "generic")
    opts = agent_opts(cfg, agent)
    model = opts.get("model")
    effort = effort_args(driver, opts.get("reasoning_effort"))
    extra = list(opts.get("extra_args") or [])
    last = os.path.join(run, "last.txt")

    if driver == "handoff":
        return [exe or "<no encontrado>"], "handoff", None
    if not exe:
        die("No encuentro el ejecutable de %s. Instalalo o corregí 'detect' en %s" % (agent, AGENTS_FILE))

    if driver == "codex":
        # -c funciona igual en versiones viejas y nuevas de codex (--full-auto ya no existe en las nuevas).
        sandbox = opts.get("sandbox") or ("workspace-write" if role == "execute" else "read-only")
        cmd = [exe, "exec", "resume", resume_sid] if resume_sid else [exe, "exec"]
        cmd += ["-c", 'sandbox_mode="%s"' % sandbox, "-c", 'approval_policy="never"']
        if opts.get("windows_sandbox"):
            cmd += ["-c", 'windows.sandbox="%s"' % opts["windows_sandbox"]]
        if role == "execute" and not resume_sid:
            cmd += ["--output-schema", SCHEMA_FILE]
        cmd += ["--json", "--skip-git-repo-check", "-o", last]
        if model:
            cmd += ["-m", model]
        return cmd + extra + effort + ["-"], "stdin", last

    if driver == "claude":
        cmd = [exe, "-p", "--output-format", "json"]
        if role == "execute":
            cmd += ["--permission-mode", opts.get("permission_mode") or "acceptEdits"]
            if not resume_sid:
                cmd += ["--json-schema", read_text(SCHEMA_FILE).replace("\n", " ")]
        else:
            cmd += ["--permission-mode", "default", "--disallowedTools", "Edit", "Write", "NotebookEdit"]
        if resume_sid:
            cmd += ["--resume", resume_sid]
        if model:
            cmd += ["--model", model]
        return cmd + extra + effort, "stdin", None

    tmpl = spec.get("cmd_execute" if role == "execute" else "cmd_consult") or ["{exe}"]
    cmd = [exe if x == "{exe}" else x for x in tmpl]
    if model:
        cmd += ["-m", model]
    return cmd + extra, "stdin", None


def parse_codex_event(ev, state, progress):
    t = ev.get("type", "")
    if t in ("thread.started", "session.created", "session_configured"):
        state["session_id"] = ev.get("thread_id") or ev.get("session_id") or state.get("session_id")
    item = ev.get("item") or {}
    it = item.get("type") or item.get("item_type") or ""
    if t == "item.completed":
        if it == "command_execution":
            cmd = item.get("command", "")
            if isinstance(cmd, list):
                cmd = " ".join(cmd)
            progress("$ %s -> %s" % (words(cmd, 14), item.get("exit_code", item.get("status", "?"))))
        elif it == "file_change":
            for ch in item.get("changes", []) or []:
                progress("~ %s %s" % (ch.get("kind", ""), ch.get("path", "")))
        elif it in ("agent_message", "assistant_message"):
            state["text"] = item.get("text", state.get("text", ""))
        elif it == "error":
            progress("! " + words(item.get("message", ""), 20))
    elif t in ("turn.completed",):
        u = ev.get("usage") or {}
        tot = state.setdefault("usage", {})
        for k, v in u.items():
            if isinstance(v, (int, float)):
                tot[k] = tot.get(k, 0) + v
    elif t in ("error", "turn.failed"):
        msg = ev.get("message") or (ev.get("error") or {}).get("message", "")
        progress("! " + words(str(msg), 25))
        state["error"] = str(msg)


def run_worker(run, watch=False):
    """Ejecuta la corrida descripta en meta.json. Escribe report.json y meta.status."""
    m = meta_of(run)
    cmd, via, last = m["cmd"], m["prompt_via"], m.get("last_file")
    prompt = read_text(os.path.join(run, "prompt.txt"))
    cfg = load_config()
    plog = open(os.path.join(run, "progress.log"), "a", encoding="utf-8")

    def progress(line):
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        plog.write("%s %s\n" % (stamp, line))
        plog.flush()
        if watch:
            print("  [%s] %s" % (m["agent"], line), flush=True)

    set_meta(run, status="running", started=now(), pid=os.getpid())
    progress("inicio (%s, %s)" % (m["agent"], m["role"]))
    state = {"session_id": m.get("session_id")}
    t0 = time.time()
    timeout = float(cfg.get("timeout_min", 60)) * 60
    rawlog = open(os.path.join(run, "log.jsonl"), "ab")
    try:
        p = subprocess.Popen(cmd, cwd=m["cwd"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT)
    except OSError as e:
        set_meta(run, status="failed", ended=now(), error=str(e))
        save_json(os.path.join(run, "report.json"), {"status": "failed", "summary": "no se pudo lanzar: %s" % e})
        return
    p.stdin.write(prompt.encode("utf-8"))
    p.stdin.close()
    stdout_chunks = []
    driver = agent_spec(m["agent"]).get("driver")
    for raw in iter(p.stdout.readline, b""):
        rawlog.write(raw)
        rawlog.flush()
        line = raw.decode("utf-8", "replace").strip()
        if driver == "codex" and line.startswith("{"):
            try:
                previous = state.get("session_id")
                parse_codex_event(json.loads(line), state, progress)
                if state.get("session_id") != previous:
                    set_meta(run, session_id=state["session_id"])
                continue
            except ValueError:
                pass
        stdout_chunks.append(line)
        if time.time() - t0 > timeout:
            p.kill()
            progress("! timeout de %d min" % (timeout / 60))
            state["error"] = "timeout"
            break
    p.wait()
    rawlog.close()
    out = "\n".join(stdout_chunks)

    text, structured = state.get("text", ""), None
    if last and os.path.isfile(last):
        text = read_text(last) or text
    if driver == "claude":
        try:
            j = json.loads(out[out.index("{"):]) if "{" in out else {}
        except ValueError:
            j = extract_json(out) or {}
        state["session_id"] = j.get("session_id") or state.get("session_id")
        text = j.get("result") or text
        structured = j.get("structured_output") or None
        u = j.get("usage") or {}
        state["usage"] = {k: v for k, v in u.items() if isinstance(v, (int, float))}
        if j.get("total_cost_usd") is not None:
            state["usage"]["cost_usd"] = j["total_cost_usd"]
        if j.get("is_error"):
            state["error"] = text
    elif driver == "generic" and not text:
        text = out
    write_text(os.path.join(run, "last.txt"), text or "")

    if m["role"] == "execute":
        rep = structured if isinstance(structured, dict) else extract_json(text)
        if not isinstance(rep, dict) or "status" not in rep:
            rep = {"status": "failed" if (p.returncode or state.get("error")) else "unknown",
                   "summary": words(state.get("error") or text or out[-600:], cfg.get("summary_words", 80))}
    else:
        rep = {"status": "ok" if p.returncode == 0 and not state.get("error") else "failed",
               "plan": text.strip() or words(out[-800:], 150)}
    save_json(os.path.join(run, "report.json"), rep)
    if driver == "codex" and p.returncode == 0 and m.get("title"):
        rename_codex(cmd[0], m["cwd"], state.get("session_id"), m["title"])
    progress("fin rc=%s (%ds)" % (p.returncode, time.time() - t0))
    set_meta(run, status="done" if p.returncode == 0 else "failed", ended=now(),
             returncode=p.returncode, seconds=int(time.time() - t0),
             session_id=state.get("session_id"), usage=state.get("usage", {}))
    plog.close()


def extract_json(text):
    if not text:
        return None
    dec = json.JSONDecoder()
    t = text.strip()
    try:
        return json.loads(t)
    except ValueError:
        pass
    for m in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", t, re.S):
        try:
            return json.loads(m.group(1))
        except ValueError:
            pass
    idx = [i for i, ch in enumerate(t) if ch == "{"]
    for i in reversed(idx):
        try:
            obj, _ = dec.raw_decode(t, i)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            continue
    return None


# ========================================================================= output
def fmt_usage(u):
    if not u:
        return ""
    inp = u.get("input_tokens", 0) + u.get("cache_read_input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
    cached = u.get("cached_input_tokens", 0) or u.get("cache_read_input_tokens", 0)
    s = "tokens del otro agente: in=%s (cache %s) out=%s" % (kfmt(inp), kfmt(cached), kfmt(u.get("output_tokens", 0)))
    if u.get("cost_usd") is not None:
        s += " ~US$%.3f" % u["cost_usd"]
    return s


def kfmt(n):
    n = n or 0
    return "%.1fk" % (n / 1000.0) if n >= 1000 else str(int(n))


def print_report(run):
    m, rep = meta_of(run), load_json(os.path.join(run, "report.json"), {}) or {}
    rid = os.path.basename(run)
    head = "[%s %s] %s  status=%s" % (m.get("agent"), m.get("role"), rid, rep.get("status", m.get("status")))
    if m.get("seconds") is not None:
        head += "  %ds" % m["seconds"]
    print(head)
    if fmt_usage(m.get("usage")):
        print("  " + fmt_usage(m.get("usage")))
    if m.get("role") == "consult":
        print(rep.get("plan", "").strip())
    else:
        if rep.get("summary"):
            print("Resumen: " + rep["summary"])
        files = rep.get("files_changed") or []
        if files:
            print("Archivos: " + ", ".join(files[:8]) + (" (+%d)" % (len(files) - 8) if len(files) > 8 else ""))
        for c in (rep.get("checks") or [])[:8]:
            print("  %s %s%s" % ("OK  " if c.get("ok") else "FAIL", c.get("cmd", ""),
                                 (" - " + c["note"]) if c.get("note") else ""))
        for q in (rep.get("questions") or [])[:5]:
            print("Pregunta: " + q)
        for n in (rep.get("next") or [])[:3]:
            print("Siguiente: " + n)
    print("(seguir: coord continue %s --brief \"...\" | progreso: coord tail %s)" % (rid, rid))


# ========================================================================== plans
COMMON_IDS = ("COMUN", "COMÚN", "COMMON", "CONTEXTO")
PLAN_TEMPLATE = """# Plan: {title}

## COMUN
CONTEXTO: rutas, nombres y decisiones que valen para todas las tareas (no pegues código)
RESTRICCIONES: qué no tocar, estilo, versiones

## T1: <nombre corto>
OBJETIVO:
PASOS:
ACEPTACIÓN: comandos verificables

## T2: <nombre corto>
OBJETIVO:
PASOS:
ACEPTACIÓN:
"""


def parse_plan(path):
    """Devuelve [(id, título, texto)] de las secciones '## ID: título' del plan."""
    secs, cur = [], None
    for line in read_text(path).splitlines():
        m = re.match(r"^##\s+([^\s:]+)\s*:?\s*(.*)$", line)
        if m:
            cur = [m.group(1), m.group(2).strip(), [line]]
            secs.append(cur)
        elif cur is not None:
            cur[2].append(line)
    return [(s[0], s[1], "\n".join(s[2]).strip()) for s in secs]


def plan_sections(path, ids):
    secs = parse_plan(path)
    by_id = {s[0].upper(): s for s in secs}
    out, missing = [], []
    common = [s for s in secs if s[0].upper() in COMMON_IDS]
    for want in ids:
        s = by_id.get(want.upper())
        if s:
            out.append(s)
        else:
            missing.append(want)
    if missing:
        die("El plan %s no tiene la(s) sección(es): %s. Hay: %s" % (
            path, ", ".join(missing), ", ".join(s[0] for s in secs)))
    return common, out


READER_PY = r'''# Lector de secciones del coordinador: imprime COMUN + las secciones pedidas de un plan.
# Uso: python .coord/seccion.py T1 [T2] [--plan ruta]
import re, sys
a = sys.argv[1:]
plan = ".coord/plan.md"
if "--plan" in a:
    i = a.index("--plan"); plan = a[i + 1]; del a[i:i + 2]
want = {x.upper() for x in a} | {"COMUN", "COMÚN", "COMMON", "CONTEXTO"}
keep = False
for line in open(plan, encoding="utf-8"):
    m = re.match(r"^##\s+([^\s:]+)", line)
    if m:
        keep = m.group(1).upper() in want
    if keep:
        sys.stdout.buffer.write(line.encode("utf-8"))
'''


def py_short():
    if os.name == "nt" and shutil.which("py"):
        return "py -3"
    return "python3" if shutil.which("python3") else "python"


def section_brief(plan, ids, note=None, cwd=None):
    """Brief mínimo: sólo dice dónde está la tarea. El ejecutor lee esas secciones él mismo."""
    plan = os.path.abspath(plan)
    cwd = os.path.abspath(cwd or os.getcwd())
    common, _ = plan_sections(plan, ids)
    reader = os.path.join(runs_root(cwd), "seccion.py")
    if read_text(reader) != READER_PY:
        write_text(reader, READER_PY)
    try:
        rel = os.path.relpath(plan, cwd)
    except ValueError:  # otra unidad en Windows
        rel = plan
    rel = rel if not rel.startswith("..") else plan
    rel = rel.replace("\\", "/")
    plan_arg = "" if rel == ".coord/plan.md" else ' --plan "%s"' % rel
    lines = [
        "Tu tarea: sección %s de %s%s." % ("+".join(ids), rel, " (+COMUN)" if common else ""),
        "Leé sólo eso con: %s .coord/seccion.py %s%s" % (py_short(), " ".join(ids), plan_arg),
        "No leas el resto del plan ni hagas otras secciones.",
    ]
    if note:
        lines.append("Nota: " + note.strip())
    return "\n".join(lines)


def cmd_section(a):
    common, secs = plan_sections(a.plan, a.ids)
    for s in common + [x for x in secs if x not in common]:
        print(s[2])
        print()
    return 0


def cmd_plan(a):
    path = os.path.abspath(a.file or os.path.join(os.getcwd(), RUNS_DIRNAME, "plan.md"))
    if a.accion == "new":
        if os.path.exists(path) and not a.force:
            die("Ya existe %s (usá --force para pisarlo)" % path)
        if os.path.basename(os.path.dirname(path)) == RUNS_DIRNAME:
            runs_root(os.path.dirname(os.path.dirname(path)))  # crea .coord/ con su .gitignore
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        write_text(path, PLAN_TEMPLATE.format(title=a.title or "<título>"))
        print("Plan creado: %s\nCompletalo y delegá por sección: coord delegate --plan %s --section T1" % (path, path))
        return 0
    if not os.path.isfile(path):
        die("No existe el plan " + path)
    # status: última corrida de cada sección
    pdir = os.path.dirname(path)
    from limites_ia_archive import project_metadata
    project = os.path.dirname(pdir) if os.path.basename(pdir) == RUNS_DIRNAME else pdir
    last = {}
    for mp in sorted(project_metadata(project, load_config()), key=os.path.getmtime):
        m = load_json(mp, {}) or {}
        if m.get("plan") and os.path.normcase(os.path.abspath(m["plan"])) == os.path.normcase(path):
            r = load_json(os.path.join(os.path.dirname(mp), "report.json"), {}) or {}
            for sid in m.get("sections") or []:
                last[sid.upper()] = (m.get("id"), r.get("status", m.get("status")), m.get("agent"))
    print("Plan: " + path)
    for sid, title, _ in parse_plan(path):
        if sid.upper() in COMMON_IDS:
            continue
        run = last.get(sid.upper())
        print("  %-6s %-10s %-34s %s" % (sid, run[1] if run else "pendiente", words(title, 6),
                                       ("%s %s" % (run[2], run[0])) if run else ""))
    return 0


# ======================================================================= commands
def get_text(inline, path, label):
    if path:
        return read_text(path) if path != "-" else sys.stdin.read()
    if inline:
        return inline
    if not sys.stdin.isatty():
        return sys.stdin.read()
    die("Falta --%s o --%s-file" % (label, label))


def launch(run, background, watch):
    m = meta_of(run)
    if m["prompt_via"] == "handoff":
        return handoff(run)
    if background:
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        else:
            kw["start_new_session"] = True
        err = open(os.path.join(run, "worker.err"), "wb")
        set_meta(run, status="queued")
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker", run], cwd=m["cwd"],
                             stdin=subprocess.DEVNULL, stdout=err, stderr=err, close_fds=True, **kw)
        except OSError as exc:
            set_meta(run, status="failed", ended=now(), error=str(exc))
            raise
        finally:
            err.close()
        rid = os.path.basename(run)
        print("En segundo plano: %s  ->  coord wait %s   (progreso: coord tail %s)" % (rid, rid, rid))
        return 0
    run_worker(run, watch=watch)
    print_report(run)
    rep = load_json(os.path.join(run, "report.json"), {}) or {}
    return 0 if rep.get("status") in ("ok", "partial") else 1


def handoff(run):
    """Antigravity no tiene modo headless: brief en archivo + prompt corto al portapapeles."""
    m = meta_of(run)
    report = os.path.join(run, "report.json")
    brief = os.path.join(run, "prompt.txt")
    if m["role"] == "execute":
        short = ("Sos el EJECUTOR de una tarea coordinada. Leé y seguí al pie de la letra:\n%s\n"
                 "Al terminar escribí el reporte JSON pedido en:\n%s" % (brief, report))
    else:
        short = ("Sos el PENSADOR. Leé la consulta en:\n%s\nEscribí tu respuesta (sólo el formato pedido) en:\n%s"
                 % (brief, os.path.join(run, "plan.txt")))
    short = (m.get("title") or topic_title(cwd=m["cwd"])) + "\n\n" + short
    copied = clipboard(short)
    exe = m["cmd"][0]
    if exe and os.path.exists(exe):
        subprocess.Popen([exe, m["cwd"]], cwd=m["cwd"])
    set_meta(run, status="waiting_handoff", started=now())
    rid = os.path.basename(run)
    print("Traspaso a %s: %s" % (agent_spec(m["agent"])["label"], rid))
    print("Prompt %s; pegalo (Ctrl+V) en el panel del agente:" %
          ("copiado al portapapeles" if copied else "NO copiado (copialo de acá)"))
    print("  " + short.replace("\n", "\n  "))
    profile = preference(m["agent"], agent_opts(load_config(), m["agent"]))
    if profile.model or profile.effort:
        print("Elegí en el selector del IDE: modelo %s · razonamiento %s" %
              (profile.model or "predeterminado", profile.effort or "predeterminado"))
    print("Después: coord wait %s" % rid)
    return 0


def clipboard(text):
    try:
        if os.name == "nt":
            p = subprocess.Popen(["clip"], stdin=subprocess.PIPE)
            p.communicate(("\ufeff" + text).encode("utf-16-le"))
            return p.returncode == 0
        for c in (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"]):
            if shutil.which(c[0]):
                p = subprocess.Popen(c, stdin=subprocess.PIPE)
                p.communicate(text.encode("utf-8"))
                return p.returncode == 0
    except OSError:
        pass
    return False


def prepare(agent, role, prompt, cwd, cfg, dry, resume_sid=None, parent=None, sandbox=None,
            title=None, origin_chat=None, task_id=None):
    if sandbox:
        cfg.setdefault("agents", {}).setdefault(agent, {})["sandbox"] = sandbox
    rid, run = new_run(cwd)
    cmd, via, last = build_cmd(agent, role, cfg, run, resume_sid)
    title = topic_title(title, cwd=cwd)
    if agent_spec(agent).get("driver") == "claude":
        cmd.extend(["--name", title])
    write_text(os.path.join(run, "prompt.txt"), prompt)
    save_json(os.path.join(run, "meta.json"), {
        "id": rid, "agent": agent, "role": role, "cwd": cwd, "status": "created", "created": now(),
        "cmd": cmd, "prompt_via": via, "last_file": last, "session_id": resume_sid, "parent": parent,
        "prompt_words": len(prompt.split()),
        "sender": whoami(),
        "title": title, "origin_chat": origin_id(origin_chat, whoami()),
        "task_id": task_id or (rid if not parent else None),
    })
    if dry:
        shown = [c if len(c) < 120 else c[:60] + "…" for c in cmd]
        print("Agente : %s (%s)" % (agent_spec(agent)["label"], role))
        print("Comando: %s" % subprocess.list2cmdline(shown))
        print("Prompt (%d palabras) por %s:\n%s" % (len(prompt.split()), via, prompt))
        shutil.rmtree(run, ignore_errors=True)
        return None
    return run


def check_enabled(cfg, forced):
    if cfg.get("mode") == "off" and not forced:
        die("El modo coordinador está APAGADO. Encendelo con `coord modo auto` (o `on`), "
            "o forzá esta corrida con --force.", code=4)


def check_guide(cfg, given):
    """Verifica que el pensador escribió con las pautas vigentes (perfil + expresividad)."""
    valid = expression.valid_versions(cfg)
    if given and given not in valid:
        current = expression.version(cfg)
        print("Las pautas del pensador CAMBIARON (usaste %s). No se envió la tarea.\n"
              "Reescribí el brief/plan con estas reglas y volvé a delegar con la versión nueva en --pautas:\n" % given)
        print(expression.guide(cfg))
        sys.exit(5)
    if not given:
        lvl = expression.level_of(cfg)
        print("AVISO: delegate sin --pautas. Vigentes: perfil %s, expresividad %d/5; si no las leíste en este "
              "chat, corré `coord guide --tarea \"<pedido>\"`." % (expression.profile_of(cfg), lvl), file=sys.stderr)
        return expression.version(cfg)
    return given


def hint_profile(cfg, guide_version, brief):
    """Si el brief parece de otro tipo que el perfil usado, sugerirlo (no frena el envío)."""
    used = expression.valid_versions(cfg).get(guide_version) if guide_version else expression.effective(cfg)[0]
    key, label, hits = expression.suggest(brief, cfg)
    if used and key not in (used, "general"):
        print("SUGERENCIA: el brief parece de %s (%s) y se escribió con el perfil %s. Si conviene, "
              "reescribilo con `coord guide --perfil %s`." % (label, ", ".join(hits), used, key), file=sys.stderr)
    return used


def cmd_delegate(a):
    cfg = load_config()
    check_enabled(cfg, a.force)
    guide_version = check_guide(cfg, a.pautas)
    cwd = os.path.abspath(a.cwd or os.getcwd())
    agent = a.to or cfg["executor"]
    if a.plan:
        if not a.section:
            die("Con --plan indicá --section T1 [T2 ...]")
        brief = section_brief(a.plan, a.section, a.brief, cwd)
    else:
        brief = get_text(a.brief, a.brief_file, "brief").strip()
    me = whoami()
    used_profile = hint_profile(cfg, guide_version, brief)
    if me and agent == me:
        print("AVISO: te estás delegando a vos mismo (%s)." % me, file=sys.stderr)
    if a.skill:
        for s in a.skill:
            if not skill_installed(agent, s, cwd):
                print("AVISO: %s no tiene instalada la skill '%s'." % (agent, s), file=sys.stderr)
        refs = ", ".join(agent_spec(agent).get("skill_ref", "{name}").replace("{name}", s) for s in a.skill)
        brief = "Usá %s para esta tarea.\n\n%s" % (refs, brief)
    prior = meta_of(find_run(a.from_run, cwd)) if a.from_run else {}
    title = topic_title(a.topic or prior.get("title"), plan=a.plan, fallback=brief, cwd=cwd)
    run = prepare(agent, "execute", brief, cwd, cfg, a.dry_run, sandbox=a.sandbox,
                  title=title, origin_chat=a.origin_chat, parent=prior.get("id"), task_id=prior.get("task_id"))
    if run is None:
        print("\n(+ contrato fijo de %d palabras que pide el reporte JSON)" % len(contract(cfg).split()))
        return 0
    via = meta_of(run)["prompt_via"]
    full = brief + contract(cfg, os.path.join(run, "report.json") if via == "handoff" else None)
    write_text(os.path.join(run, "prompt.txt"), full)
    set_meta(run, guide_version=guide_version, brief_profile=used_profile,
             expressiveness=expression.level_of(cfg))
    set_meta(run, prompt_words=len(full.split()),
             plan=os.path.abspath(a.plan) if a.plan else None, sections=a.section or [])
    return launch(run, a.background, a.watch or cfg.get("watch"))


def cmd_consult(a):
    cfg = load_config()
    check_enabled(cfg, a.force)
    cwd = os.path.abspath(a.cwd or os.getcwd())
    agent = a.to or cfg["thinker"]
    q = get_text(a.question, a.question_file, "question")
    prompt = consult_prompt(cfg, whoami() or cfg["executor"], q)
    if agent_spec(agent).get("driver") == "handoff":
        prompt += "\n(Escribí la respuesta en el archivo indicado.)"
    title = topic_title(a.topic, fallback=q, cwd=cwd)
    run = prepare(agent, "consult", prompt, cwd, cfg, a.dry_run, sandbox=a.sandbox,
                  title=title, origin_chat=a.origin_chat)
    if run is None:
        return 0
    return launch(run, a.background, a.watch or cfg.get("watch"))


def cmd_continue(a):
    cfg = load_config()
    check_enabled(cfg, a.force)
    cwd = os.path.abspath(a.cwd or os.getcwd())
    prev = find_run(a.id, cwd)
    pm = meta_of(prev)
    agent, role = pm["agent"], pm["role"]
    if a.section:
        if not pm.get("plan"):
            die("La corrida %s no venía de un plan; usá --brief" % pm.get("id"))
        delta = section_brief(pm["plan"], a.section, a.brief, pm.get("cwd", cwd))
    else:
        delta = get_text(a.brief, a.brief_file, "brief").strip()
    sid = pm.get("session_id")
    driver = agent_spec(agent).get("driver")
    if sid and driver in ("codex", "claude"):
        # El otro agente ya tiene el contexto y el contrato: sólo mandamos la diferencia.
        prompt = delta + ("\n\nRespondé de nuevo SÓLO con el JSON de reporte." if role == "execute"
                          else "\n\nRespondé con el mismo formato (PLAN/RIESGOS/ACEPTACIÓN).")
    else:
        prev_rep = read_text(os.path.join(prev, "report.json"))
        base = "Continuación de una tarea previa. Reporte anterior:\n%s\n\nAhora:\n%s" % (prev_rep.strip(), delta)
        # Sin sesión reanudable: se reenvía el reporte previo; el contrato se agrega abajo.
        prompt = consult_prompt(cfg, whoami() or cfg["executor"], base) if role == "consult" else base
        sid = None
    run = prepare(agent, role, prompt, pm.get("cwd", cwd), cfg, a.dry_run, resume_sid=sid, parent=pm.get("id"),
                  sandbox=a.sandbox, title=a.topic or pm.get("title"),
                  origin_chat=a.origin_chat, task_id=pm.get("task_id"))
    if run is None:
        return 0
    set_meta(run, plan=pm.get("plan") if a.section else None, sections=a.section or [])
    if role == "execute" and not sid:
        via = meta_of(run)["prompt_via"]
        write_text(os.path.join(run, "prompt.txt"),
                   prompt + contract(cfg, os.path.join(run, "report.json") if via == "handoff" else None))
    return launch(run, a.background, a.watch or cfg.get("watch"))


def session_id_argument(value):
    if not session_id(value):
        raise argparse.ArgumentTypeError("ID de sesión inválido")
    return value


def cmd_chat(a):
    run = find_run(a.id, os.path.abspath(a.cwd or os.getcwd()))
    meta = meta_of(run)
    if a.session:
        if meta["agent"] != "antigravity" or not session_id(a.session):
            die("Indicá un ID válido de una conversación de Antigravity.")
        meta = set_meta(run, session_id=a.session)
    print("Proyecto:", meta["cwd"])
    print("Título:", meta.get("title") or topic_title(cwd=meta["cwd"]))
    print("Chat de origen:", meta.get("origin_chat") or "Sin ID informado")
    print("Chat de destino (%s):" % meta["agent"], meta.get("session_id") or "Sin ID informado")
    return 0


def cmd_wait(a):
    run = find_run(a.id, os.path.abspath(a.cwd or os.getcwd()))
    t0 = time.time()
    while True:
        m = meta_of(run)
        st = m.get("status")
        if st == "waiting_handoff":
            plan = os.path.join(run, "plan.txt")
            rep = os.path.join(run, "report.json")
            if m["role"] == "consult" and os.path.isfile(plan):
                save_json(rep, {"status": "ok", "plan": read_text(plan)})
                set_meta(run, status="done", ended=now())
                continue
            if m["role"] == "execute" and os.path.isfile(rep):
                r = extract_json(read_text(rep))
                if isinstance(r, dict):
                    save_json(rep, r)
                    set_meta(run, status="done", ended=now())
                    continue
        elif st in ("done", "failed"):
            print_report(run)
            r = load_json(os.path.join(run, "report.json"), {}) or {}
            return 0 if r.get("status") in ("ok", "partial") else 1
        if time.time() - t0 > a.timeout:
            last = read_text(os.path.join(run, "progress.log")).strip().splitlines()[-1:] or ["(sin progreso)"]
            print("Sigue en curso (%s). Último: %s\nVolvé a correr: coord wait %s" % (st, last[0], os.path.basename(run)))
            return 3
        time.sleep(3)


def cmd_tail(a):
    run = find_run(a.id, os.path.abspath(a.cwd or os.getcwd()))
    lines = read_text(os.path.join(run, "progress.log")).splitlines()
    m = meta_of(run)
    print("[%s] %s  status=%s" % (m.get("agent"), os.path.basename(run), m.get("status")))
    for ln in lines[-a.n:]:
        print("  " + ln)
    if a.raw:
        print("log completo: " + os.path.join(run, "log.jsonl"))


def cmd_list(a):
    from limites_ia_archive import project_metadata
    cwd = os.path.abspath(a.cwd or os.getcwd())
    metas = sorted(project_metadata(cwd, load_config()), key=os.path.getmtime)[-a.n:]
    if not metas:
        print("Sin actividad en " + cwd)
    for mp in metas:
        m = load_json(mp, {}) or {}
        r = load_json(os.path.join(os.path.dirname(mp), "report.json"), {}) or {}
        print("%-18s %-11s %-8s %-15s %s" % (m.get("id"), m.get("agent"), m.get("role"),
                                            r.get("status", m.get("status")), words(r.get("summary", ""), 12)))


def cmd_config(a):
    cfg = load_config()
    user = load_json(CONFIG_FILE, {}) or {}
    changed = False
    for key in ("thinker", "executor"):
        v = getattr(a, key)
        if v:
            agent_spec(v)
            user[key] = v
            changed = True
    if a.swap:
        user["thinker"], user["executor"] = cfg["executor"], cfg["thinker"]
        changed = True
    if a.ask is not None:
        user["ask_each_time"] = a.ask == "on"
        changed = True
    if a.watch is not None:
        user["watch"] = a.watch == "on"
        changed = True
    if a.gui:
        user["gui_mode"] = a.gui
        changed = True
    if a.summary_words:
        user["summary_words"] = a.summary_words
        changed = True
    if a.timeout_min:
        user["timeout_min"] = a.timeout_min
        changed = True
    for kv in a.model or []:
        ag, _, model = kv.partition("=")
        agent_spec(ag)
        user.setdefault("agents", {}).setdefault(ag, {})["model"] = model or None
        changed = True
    for kv in a.effort or []:
        ag, sep, effort = kv.partition("=")
        agent_spec(ag)
        if not sep or not valid_effort(ag, effort):
            die("Nivel de razonamiento inválido para %s" % ag)
        user.setdefault("agents", {}).setdefault(ag, {})["reasoning_effort"] = effort or None
        changed = True
    if a.expresividad is not None:
        if not 1 <= a.expresividad <= 5:
            die("La expresividad va de 1 a 5")
        user["expressiveness"] = a.expresividad
        changed = True
    if a.perfil is not None:
        if a.perfil != expression.AUTO and a.perfil not in expression.all_profiles(user):
            die("Perfil desconocido: %s (hay: %s)" % (a.perfil, ", ".join(expression.all_profiles(user))))
        user["brief_profile"] = a.perfil
        changed = True
    if changed:
        save_json(CONFIG_FILE, user)
    cfg = load_config()
    if a.json:
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0
    me = whoami()
    role = ("pensador" if me == cfg["thinker"] else "ejecutor" if me == cfg["executor"] else "ninguno") if me else "?"
    print("Pensador : %s\nEjecutor : %s\nPreguntar cada vez: %s   watch: %s   resumen: %d palabras   timeout: %d min"
          % (cfg["thinker"], cfg["executor"], "sí" if cfg["ask_each_time"] else "no",
             "sí" if cfg["watch"] else "no", cfg["summary_words"], cfg["timeout_min"]))
    print("Modo coordinador: %s   (on | auto | off)" % cfg.get("mode", "auto"))
    print("Modo apps: %s   (si la tarea necesita apps de escritorio, red o salir de --cwd)" % cfg.get("gui_mode"))
    models = ", ".join("%s=%s" % (k, v.get("model")) for k, v in cfg["agents"].items() if v.get("model"))
    if models:
        print("Modelos  : " + models)
    lvl = expression.level_of(cfg)
    print("Pensador escribe: perfil %s · expresividad %d/5 (%s)   (detalle: coord guide)" % (
        dict(expression.choices(cfg)).get(expression.profile_of(cfg), expression.profile_of(cfg)), lvl, expression.LEVELS[lvl][0]))
    print("Este agente: %s -> rol: %s" % (me or "(copia de origen)", role))
    if changed:
        print("Guardado en " + CONFIG_FILE)
    return 0


def cmd_guide(a):
    """Pautas que el pensador sigue al escribir el plan/brief (perfil + expresividad)."""
    cfg = load_config()
    if a.expresividad:
        cfg = dict(cfg, expressiveness=a.expresividad)
    if a.perfil and a.perfil != expression.AUTO and a.perfil not in expression.all_profiles(cfg):
        die("Perfil desconocido: %s" % a.perfil)
    override = a.perfil if a.perfil and a.perfil != expression.AUTO else None
    if a.check:
        valid = expression.valid_versions(cfg)
        if a.check in valid and (override is None or valid[a.check] == override):
            print("Pautas sin cambios (versión %s): seguí con las que ya leíste en este chat." % a.check)
            return 0
        print("Las pautas CAMBIARON (tenías %s). Reglas nuevas:\n" % a.check)
    print(expression.guide(cfg, task=a.tarea, override=override))
    fixed = expression.profile_of(cfg)
    if a.tarea and fixed != expression.AUTO and not override:
        key, label, hits = expression.suggest(a.tarea, cfg)
        if key not in (fixed, "general"):
            print("\nSUGERENCIA: la tarea parece de %s (%s). Perfil fijado: %s. Para usarlo en esta tarea: "
                  "coord guide --perfil %s" % (label, ", ".join(hits), fixed, key))
    return 0


def cmd_sugerir(a):
    """Perfil sugerido para una tarea, sin cambiar la configuración."""
    cfg = load_config()
    key, label, hits = expression.suggest(a.texto, cfg)
    fixed = expression.profile_of(cfg)
    print("Perfil sugerido: %s (%s)%s" % (key, label, (" · por: " + ", ".join(hits)) if hits else " · sin pistas claras"))
    if fixed == expression.AUTO:
        print("Perfil configurado: automático → se usa el sugerido. Pautas: coord guide --tarea \"...\"")
    elif fixed != key:
        print("Perfil configurado: %s. Para esta tarea: coord guide --perfil %s" % (fixed, key))
    return 0


def cmd_perfil(a):
    user = load_json(CONFIG_FILE, {}) or {}
    if a.accion == "list":
        cur = expression.profile_of(user)
        print("%s %-10s %s" % ("*" if cur == expression.AUTO else " ", expression.AUTO, expression.AUTO_LABEL))
        for key, (label, text) in expression.all_profiles(user).items():
            print("%s %-10s %s%s" % ("*" if key == cur else " ", key, label,
                                     "" if key in expression.PROFILES else "  (propio)"))
        return 0
    if not a.nombre:
        die("Indicá el nombre del perfil")
    if a.accion == "show":
        prof = expression.all_profiles(user).get(a.nombre)
        if not prof:
            die("Perfil desconocido: " + a.nombre)
        print("%s\n%s" % (prof[0], prof[1] or "(sin instrucciones extra)"))
        return 0
    if a.accion == "add":
        text = read_text(a.archivo) if a.archivo else (a.instrucciones or "")
        if not text.strip():
            die("Pasá --instrucciones \"...\" o --archivo ruta.md")
        user.setdefault("profiles", {})[a.nombre] = {"label": a.label or a.nombre, "instructions": text.strip()}
    elif a.accion == "remove":
        if a.nombre in expression.PROFILES:
            die("Los perfiles integrados no se borran")
        (user.get("profiles") or {}).pop(a.nombre, None)
        if user.get("brief_profile") == a.nombre:
            user["brief_profile"] = expression.DEFAULT_PROFILE
    save_json(CONFIG_FILE, user)
    print("Guardado.")
    return 0


RULE_START = "<!-- coordinador:start -->"
RULE_END = "<!-- coordinador:end -->"
RULE_TEXT = (
    "## Modo coordinador: ENCENDIDO\n"
    "Para tareas no triviales (más que unos pocos comandos o ediciones), activá la skill "
    "`coordinador` y seguí sus preguntas previas antes de delegar. Las tareas chicas hacelas vos. "
    "Se apaga con `coord modo auto` o `coord modo off`.\n"
)


def _rule_path(agent):
    rf = agent_spec(agent).get("rules_file")
    return expand(rf) if rf else None


def _strip_block(text):
    out = re.sub(r"\n*" + re.escape(RULE_START) + r".*?" + re.escape(RULE_END) + r"\n?", "\n", text, flags=re.S)
    out = out.rstrip()
    return out + "\n" if out else ""


def set_rule(agent, enabled):
    """Agrega o quita el bloque marcado en el archivo de reglas global del agente.
    Nunca toca el resto del archivo. Devuelve la ruta si cambió algo."""
    path = _rule_path(agent)
    if not path:
        return None
    block = RULE_START + "\n" + RULE_TEXT + RULE_END + "\n"
    front = agent_spec(agent).get("rules_frontmatter")
    if front:  # archivo dedicado (Antigravity): se crea o se borra entero
        if enabled:
            if not os.path.isdir(os.path.dirname(path)):
                os.makedirs(os.path.dirname(path))
            if read_text(path) == front + block:
                return None
            write_text(path, front + block)
            return path
        if os.path.isfile(path) and RULE_START in read_text(path):
            os.remove(path)
            return path
        return None
    old = read_text(path) if os.path.isfile(path) else ""
    base = _strip_block(old)
    new = (base.rstrip() + "\n\n" + block if base.strip() else block) if enabled else base
    if new == old:
        return None
    if new.strip():
        if not os.path.isdir(os.path.dirname(path)):
            os.makedirs(os.path.dirname(path))
        write_text(path, new)
    elif os.path.isfile(path):
        os.remove(path)  # el archivo sólo tenía nuestro bloque
    return path


def rule_active(agent):
    path = _rule_path(agent)
    return bool(path and os.path.isfile(path) and RULE_START in read_text(path))


def cmd_modo(a):
    if a.estado:
        try:
            from limites_ia_modes import apply_mode
        except ImportError:
            pass
        else:
            try:
                changed = apply_mode(a.estado, a.agent or list(registry()), agent_spec, expand, CONFIG_FILE)
            except (OSError, ValueError) as exc:
                die("No se pudo sincronizar el modo: %s" % exc)
            for path in changed:
                print("Regla global actualizada en", path)
            print("Modo coordinador:", a.estado)
            print("Abrí una sesión nueva en el agente para que tome el cambio.")
            return 0
    cfg = load_config()
    if not a.estado:
        print("Modo coordinador: %s" % cfg.get("mode", "auto"))
        for ag in registry():
            if _rule_path(ag):
                print("  %-12s regla global: %-7s %s" % (ag, "presente" if rule_active(ag) else "-", _rule_path(ag)))
        print("Cambiar: coord modo on | auto | off")
        return 0
    user = load_json(CONFIG_FILE, {}) or {}
    user["mode"] = a.estado
    save_json(CONFIG_FILE, user)
    agents = a.agent or list(registry())
    for ag in agents:
        agent_spec(ag)
        has_skill = os.path.isfile(os.path.join(expand(agent_spec(ag)["global_dir"]), "coordinador", "SKILL.md"))
        if a.estado == "on" and not has_skill:
            continue  # sin la skill instalada la regla no sirve
        touched = set_rule(ag, a.estado == "on")
        if touched:
            print("  %-12s %s la regla en %s" % (ag, "agregué" if a.estado == "on" else "quité", touched))
    desc = {"on": "ENCENDIDO: los agentes coordinan las tareas grandes sin que lo pidas.",
            "auto": "AUTO: se coordina sólo cuando lo pedís (\"coordiná\", \"que lo haga Codex\").",
            "off": "APAGADO: ningún agente delega, aunque se active la skill."}[a.estado]
    print("Modo coordinador " + desc)
    print("Reiniciá los agentes (o abrí una sesión nueva) para que tomen el cambio.")
    return 0


def cmd_skills(a):
    agent = a.agent
    base = expand(agent_spec(agent)["global_dir"])
    names = sorted(d for d in os.listdir(base) if os.path.isfile(os.path.join(base, d, "SKILL.md"))) \
        if os.path.isdir(base) else []
    print("%s (%s): %s" % (agent, base, ", ".join(names) or "ninguna"))


def cmd_doctor(a):
    cfg = load_config()
    print("Config: %s" % CONFIG_FILE)
    print("Roles : pensador=%s  ejecutor=%s" % (cfg["thinker"], cfg["executor"]))
    ok = True
    for ag, spec in registry().items():
        exe = detect(ag)
        mark = "ok" if exe else "--"
        role = " <- pensador" if ag == cfg["thinker"] else " <- ejecutor" if ag == cfg["executor"] else ""
        if role and not exe and spec.get("driver") != "handoff":
            mark, ok = "!!", False
        print("[%s] %-12s %-8s %s%s" % (mark, ag, spec.get("driver"), exe or "no encontrado", role))
    print("Python %s (%s)" % (".".join(map(str, sys.version_info[:3])), sys.executable))
    return 0 if ok else 1


# =========================================================================== main
def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass
    p = argparse.ArgumentParser(prog="coord", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")

    def run_opts(sp):
        sp.add_argument("--tema", "--topic", dest="topic", help="tema compartido de los chats")
        sp.add_argument("--chat-origen", "--origin-chat", dest="origin_chat",
                        type=session_id_argument, help="ID del chat desde el que se coordina")
        sp.add_argument("--cwd", help="directorio de trabajo (por defecto el actual)")
        sp.add_argument("--background", "-b", action="store_true", help="no bloquear; luego `coord wait <id>`")
        sp.add_argument("--watch", "-w", action="store_true", help="mostrar progreso en vivo (1 línea por paso)")
        sp.add_argument("--dry-run", action="store_true", help="mostrar comando y prompt sin ejecutar")
        sp.add_argument("--force", action="store_true", help="delegar aunque el modo esté apagado")
        sp.add_argument("--sandbox", choices=("read-only", "workspace-write", "danger-full-access"),
                        help="sólo esta corrida (Codex). danger-full-access = sin sandbox: necesario para manejar apps de escritorio")

    sp = sub.add_parser("delegate", help="pasar una tarea al ejecutor")
    sp.add_argument("--desde", "--from-run", dest="from_run", help="heredar el tema de otra corrida")
    sp.add_argument("--to", help="agente ejecutor (por defecto el configurado)")
    sp.add_argument("--brief", help="brief en línea")
    sp.add_argument("--brief-file", help="brief desde archivo (o - para stdin)")
    sp.add_argument("--skill", action="append", help="skill que el ejecutor debe usar (repetible)")
    sp.add_argument("--plan", help="archivo de plan con secciones '## T1: ...'")
    sp.add_argument("--section", nargs="+", help="sección(es) del plan a ejecutar (con --plan)")
    sp.add_argument("--pautas", metavar="VERSION", help="versión de `coord guide` con la que escribiste el brief")
    run_opts(sp)
    sp.set_defaults(func=cmd_delegate)

    sp = sub.add_parser("consult", help="pedir un plan al pensador")
    sp.add_argument("--to", help="agente pensador (por defecto el configurado)")
    sp.add_argument("--question")
    sp.add_argument("--question-file")
    run_opts(sp)
    sp.set_defaults(func=cmd_consult)

    sp = sub.add_parser("continue", help="seguir una corrida reanudando la sesión")
    sp.add_argument("id", help="id de corrida, parte del id, o 'last'")
    sp.add_argument("--section", nargs="+", help="pasar a otra(s) sección(es) del mismo plan")
    sp.add_argument("--brief")
    sp.add_argument("--brief-file")
    run_opts(sp)
    sp.set_defaults(func=cmd_continue)

    sp = sub.add_parser("chat", help="ver el proyecto y los IDs de chat de una corrida")
    sp.add_argument("id")
    sp.add_argument("--sesion", "--session", dest="session", type=session_id_argument,
                    help="asociar el ID de la conversación de Antigravity")
    sp.add_argument("--cwd")
    sp.set_defaults(func=cmd_chat)

    sp = sub.add_parser("wait", help="esperar una corrida")
    sp.add_argument("id")
    sp.add_argument("--timeout", type=float, default=540, help="segundos (por defecto 540)")
    sp.add_argument("--cwd")
    sp.set_defaults(func=cmd_wait)

    sp = sub.add_parser("tail", help="progreso de una corrida")
    sp.add_argument("id")
    sp.add_argument("-n", type=int, default=15)
    sp.add_argument("--raw", action="store_true", help="mostrar ruta del log completo")
    sp.add_argument("--cwd")
    sp.set_defaults(func=cmd_tail)

    sp = sub.add_parser("list", help="corridas recientes")
    sp.add_argument("-n", type=int, default=10)
    sp.add_argument("--cwd")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("config", help="ver/cambiar roles y opciones")
    sp.add_argument("--thinker", help="quién piensa")
    sp.add_argument("--executor", help="quién ejecuta")
    sp.add_argument("--swap", action="store_true", help="intercambiar roles")
    sp.add_argument("--ask", choices=("on", "off"), help="preguntar los roles al empezar")
    sp.add_argument("--watch", choices=("on", "off"), help="progreso en vivo por defecto")
    sp.add_argument("--gui", choices=("preguntar", "pensador-corre", "preparar", "sin-sandbox", "sin-delegar"),
                    help="qué hacer cuando el sandbox es incompatible con la tarea")
    sp.add_argument("--summary-words", type=int)
    sp.add_argument("--timeout-min", type=int)
    sp.add_argument("--model", action="append", metavar="AGENTE=MODELO")
    sp.add_argument("--effort", action="append", metavar="AGENTE=NIVEL")
    sp.add_argument("--expresividad", type=int, help="1 mínima … 5 exhaustiva: cuánto detalla el pensador")
    sp.add_argument("--perfil", help="pre-instrucciones del pensador: general, ui, backend, datos, docs, fix o propio")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(func=cmd_config)

    sp = sub.add_parser("guide", help="pautas del pensador para escribir el plan (perfil + expresividad)")
    sp.add_argument("--perfil")
    sp.add_argument("--expresividad", type=int)
    sp.add_argument("--check", metavar="VERSION", help="no repetir: sólo muestra las pautas si cambiaron")
    sp.add_argument("--tarea", help="descripción del pedido: con perfil automático elige el perfil según la tarea")
    sp.set_defaults(func=cmd_guide)

    sp = sub.add_parser("sugerir", help="perfil sugerido para una tarea")
    sp.add_argument("texto")
    sp.set_defaults(func=cmd_sugerir)

    sp = sub.add_parser("perfil", help="perfiles de pre-instrucciones del pensador")
    sp.add_argument("accion", choices=("list", "show", "add", "remove"))
    sp.add_argument("nombre", nargs="?")
    sp.add_argument("--label")
    sp.add_argument("--instrucciones")
    sp.add_argument("--archivo")
    sp.set_defaults(func=cmd_perfil)

    sp = sub.add_parser("plan", help="crear un plan por secciones o ver su avance")
    sp.add_argument("accion", choices=("new", "status"))
    sp.add_argument("--file", help="por defecto .coord/plan.md")
    sp.add_argument("--title")
    sp.add_argument("--force", action="store_true")
    sp.set_defaults(func=cmd_plan)

    sp = sub.add_parser("section", help="imprimir sólo algunas secciones de un plan (lo usa el ejecutor)")
    sp.add_argument("plan")
    sp.add_argument("ids", nargs="+")
    sp.set_defaults(func=cmd_section)

    sp = sub.add_parser("modo", help="encender / apagar el modo coordinador")
    sp.add_argument("estado", nargs="?", choices=("on", "auto", "off"))
    sp.add_argument("--agent", nargs="+", help="sólo estos agentes (por defecto todos los que tengan la skill)")
    sp.set_defaults(func=cmd_modo)

    sp = sub.add_parser("skills", help="skills instaladas en un agente")
    sp.add_argument("--agent", required=True)
    sp.set_defaults(func=cmd_skills)

    sp = sub.add_parser("doctor", help="verificar agentes")
    sp.set_defaults(func=cmd_doctor)

    sp = sub.add_parser("_worker")
    sp.add_argument("run")
    sp.set_defaults(func=lambda a: run_worker(a.run) or 0)

    a = p.parse_args(argv)
    if not getattr(a, "func", None):
        p.print_help()
        return 1
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main() or 0)
