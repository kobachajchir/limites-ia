"""Conecta avisos y reglas de modo a la skill Coordinador existente."""
import argparse
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULES = {"limites_ia_signal.py": "coord_signal.py", "limites_ia_modes.py": "coord_rules.py",
           "limites_ia_chat.py": "coord_chat.py", "limites_ia_models.py": "coord_models.py",
           "limites_ia_expression.py": "coord_expression.py"}
HOOK = """    # Límites IA: aviso opcional de ciclo de vida. El CLI sigue aunque el widget no esté.
    if "status" in kw:
        try:
            from limites_ia_signal import notify
            result = None
            if m["status"] == "done":
                result = (load_json(os.path.join(run, "report.json"), {}) or {}).get("status")
            notify(m, result)
        except Exception:
            pass
"""
ANCHOR = '    save_json(os.path.join(run, "meta.json"), m)\n    return m\n'
OLD_QUEUE = '''        subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker", run], cwd=m["cwd"],
                         stdin=subprocess.DEVNULL, stdout=err, stderr=err, close_fds=True, **kw)
        set_meta(run, status="queued")
'''
NEW_QUEUE = '''        set_meta(run, status="queued")
        try:
            subprocess.Popen([sys.executable, os.path.abspath(__file__), "_worker", run], cwd=m["cwd"],
                             stdin=subprocess.DEVNULL, stdout=err, stderr=err, close_fds=True, **kw)
        except OSError as exc:
            set_meta(run, status="failed", ended=now(), error=str(exc))
            raise
        finally:
            err.close()
'''
MODE_ANCHOR = "def cmd_modo(a):\n"
EXCHANGE_HOOK = '''    # Límites IA: aviso opcional de ciclo de vida. El CLI sigue aunque el widget no esté.
    if "status" in kw:
        try:
            from limites_ia_signal import notify
            report = (load_json(os.path.join(run, "report.json"), {}) or {}) if m["status"] in ("done", "failed") else None
            notify(m, report.get("status") if report else None, report)
        except Exception:
            pass
'''
CHAT_EXCHANGE_HOOK = EXCHANGE_HOOK.replace('if "status" in kw:', 'if "status" in kw or "session_id" in kw:')
SENDER_ANCHOR = '        "prompt_words": len(prompt.split()),\n'
SENDER_FIELD = '        "sender": whoami(),\n'
MODE_HOOK = '''    if a.estado:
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
'''
CHAT_IMPORT = 'from limites_ia_chat import origin_id, rename_codex, session_id, topic_title\n'
SKILL_CHAT = '''<!-- limites-ia-chat:start -->
### Chats de una tarea coordinada

Con el adaptador de Límites IA, elegí un tema breve para `C consult --tema "<tema>"`
y `C delegate --tema "<tema>"`. También podés heredar el tema de una consulta con
`C delegate --desde <id-de-corrida>`; `C continue` conserva el tema de la sesión.
Si el IDE te da el ID del chat de origen y el CLI no lo recibe automáticamente,
pasalo con `--chat-origen`. `C chat <id>` muestra proyecto y chats registrados.

Para un traspaso manual a Antigravity, titulá la conversación `Coordinador: <tema>`
y vinculala con `C chat <id-de-corrida> --sesion <id-del-chat>` cuando el IDE te dé su ID.
<!-- limites-ia-chat:end -->
'''
CHAT_COMMAND = '''def cmd_chat(a):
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


'''
CHAT_EDITS = (
    ('import argparse\n', 'import argparse\n' + CHAT_IMPORT),
    (EXCHANGE_HOOK, CHAT_EXCHANGE_HOOK),
    ('def prepare(agent, role, prompt, cwd, cfg, dry, resume_sid=None, parent=None, sandbox=None):',
     'def prepare(agent, role, prompt, cwd, cfg, dry, resume_sid=None, parent=None, sandbox=None,\n'
     '            title=None, origin_chat=None):'),
    ('    cmd, via, last = build_cmd(agent, role, cfg, run, resume_sid)\n',
     '    cmd, via, last = build_cmd(agent, role, cfg, run, resume_sid)\n'
     '    title = topic_title(title, cwd=cwd)\n'
     '    if agent_spec(agent).get("driver") == "claude":\n'
     '        cmd.extend(["--name", title])\n'),
    (SENDER_FIELD, SENDER_FIELD + '        "title": title, "origin_chat": origin_id(origin_chat, whoami()),\n'),
    ('    run = prepare(agent, "execute", brief, cwd, cfg, a.dry_run, sandbox=a.sandbox)\n',
     '    prior = meta_of(find_run(a.from_run, cwd)) if a.from_run else {}\n'
     '    title = topic_title(a.topic or prior.get("title"), plan=a.plan, fallback=brief, cwd=cwd)\n'
     '    run = prepare(agent, "execute", brief, cwd, cfg, a.dry_run, sandbox=a.sandbox,\n'
     '                  title=title, origin_chat=a.origin_chat, parent=prior.get("id"))\n'),
    ('    run = prepare(agent, "consult", prompt, cwd, cfg, a.dry_run, sandbox=a.sandbox)\n',
     '    title = topic_title(a.topic, fallback=q, cwd=cwd)\n'
     '    run = prepare(agent, "consult", prompt, cwd, cfg, a.dry_run, sandbox=a.sandbox,\n'
     '                  title=title, origin_chat=a.origin_chat)\n'),
    ('                  sandbox=a.sandbox)\n',
     '                  sandbox=a.sandbox, title=a.topic or pm.get("title"),\n'
     '                  origin_chat=a.origin_chat)\n'),
    ('    copied = clipboard(short)\n',
     '    short = (m.get("title") or topic_title(cwd=m["cwd"])) + "\\n\\n" + short\n'
     '    copied = clipboard(short)\n'),
    ('                parse_codex_event(json.loads(line), state, progress)\n',
     '                previous = state.get("session_id")\n'
     '                parse_codex_event(json.loads(line), state, progress)\n'
     '                if state.get("session_id") != previous:\n'
     '                    set_meta(run, session_id=state["session_id"])\n'),
    ('    progress("fin rc=%s (%ds)" % (p.returncode, time.time() - t0))\n',
     '    if driver == "codex" and p.returncode == 0 and m.get("title"):\n'
     '        rename_codex(cmd[0], m["cwd"], state.get("session_id"), m["title"])\n'
     '    progress("fin rc=%s (%ds)" % (p.returncode, time.time() - t0))\n'),
    ('    def run_opts(sp):\n', '    def run_opts(sp):\n'
     '        sp.add_argument("--tema", "--topic", dest="topic", help="tema compartido de los chats")\n'
     '        sp.add_argument("--chat-origen", "--origin-chat", dest="origin_chat",\n'
     '                        type=session_id_argument, help="ID del chat desde el que se coordina")\n'),
    ('    sp = sub.add_parser("delegate", help="pasar una tarea al ejecutor")\n',
     '    sp = sub.add_parser("delegate", help="pasar una tarea al ejecutor")\n'
     '    sp.add_argument("--desde", "--from-run", dest="from_run", help="heredar el tema de otra corrida")\n'),
    ('def cmd_wait(a):\n', 'def session_id_argument(value):\n'
     '    if not session_id(value):\n'
     '        raise argparse.ArgumentTypeError("ID de sesión inválido")\n'
     '    return value\n\n\n' + CHAT_COMMAND + 'def cmd_wait(a):\n'),
    ('    sp = sub.add_parser("wait", help="esperar una corrida")\n',
     '    sp = sub.add_parser("chat", help="ver el proyecto y los IDs de chat de una corrida")\n'
     '    sp.add_argument("id")\n'
     '    sp.add_argument("--sesion", "--session", dest="session", type=session_id_argument,\n'
     '                    help="asociar el ID de la conversación de Antigravity")\n'
     '    sp.add_argument("--cwd")\n'
     '    sp.set_defaults(func=cmd_chat)\n\n'
     '    sp = sub.add_parser("wait", help="esperar una corrida")\n'),
)

MODEL_IMPORT = 'from limites_ia_models import effort_args, preference, valid_effort\n'
MODEL_EDITS = (
    (CHAT_IMPORT, CHAT_IMPORT + MODEL_IMPORT),
    ('    model = opts.get("model")\n',
     '    model = opts.get("model")\n'
     '    effort = effort_args(driver, opts.get("reasoning_effort"))\n'),
    ('        return cmd + extra + ["-"], "stdin", last\n',
     '        return cmd + extra + effort + ["-"], "stdin", last\n'),
    ('        return cmd + extra, "stdin", None\n',
     '        return cmd + extra + effort, "stdin", None\n'),
    ('    print("Después: coord wait %s" % rid)\n',
     '    profile = preference(m["agent"], agent_opts(load_config(), m["agent"]))\n'
     '    if profile.model or profile.effort:\n'
     '        print("Elegí en el selector del IDE: modelo %s · razonamiento %s" %\n'
     '              (profile.model or "predeterminado", profile.effort or "predeterminado"))\n'
     '    print("Después: coord wait %s" % rid)\n'),
    ('    if changed:\n        save_json(CONFIG_FILE, user)\n    cfg = load_config()\n',
     '    for kv in a.effort or []:\n'
     '        ag, sep, effort = kv.partition("=")\n'
     '        agent_spec(ag)\n'
     '        if not sep or not valid_effort(ag, effort):\n'
     '            die("Nivel de razonamiento inválido para %s" % ag)\n'
     '        user.setdefault("agents", {}).setdefault(ag, {})["reasoning_effort"] = effort or None\n'
     '        changed = True\n'
     '    if changed:\n        save_json(CONFIG_FILE, user)\n    cfg = load_config()\n'),
    ('    sp.add_argument("--model", action="append", metavar="AGENTE=MODELO")\n',
     '    sp.add_argument("--model", action="append", metavar="AGENTE=MODELO")\n'
     '    sp.add_argument("--effort", action="append", metavar="AGENTE=NIVEL")\n'),
)

TASK_ANCHOR = '        "title": title, "origin_chat": origin_id(origin_chat, whoami()),\n'
TASK_FIELD = '        "task_id": task_id or (rid if not parent else None),\n'
TASK_EDITS = (
    ('            title=None, origin_chat=None):\n',
     '            title=None, origin_chat=None, task_id=None):\n'),
    (TASK_ANCHOR, TASK_ANCHOR + TASK_FIELD),
    ('                  title=title, origin_chat=a.origin_chat, parent=prior.get("id"))\n',
     '                  title=title, origin_chat=a.origin_chat, parent=prior.get("id"), task_id=prior.get("task_id"))\n'),
    ('                  origin_chat=a.origin_chat)\n    if run is None:\n        return 0\n    set_meta',
     '                  origin_chat=a.origin_chat, task_id=pm.get("task_id"))\n'
     '    if run is None:\n        return 0\n    set_meta'),
)


def discover():
    home = Path.home()
    return [home / path / "coordinador" / "scripts" / "coord.py" for path in (
        ".codex/skills", ".claude/skills", ".gemini/config/skills", ".gemini/skills", ".agents/skills")]


def prepare(path):
    original = path.read_text(encoding="utf-8-sig")
    edited = original
    if not any(hook in edited for hook in (HOOK, EXCHANGE_HOOK, CHAT_EXCHANGE_HOOK)):
        if edited.count(ANCHOR) != 1 or edited.count(OLD_QUEUE) != 1:
            raise ValueError("La versión de la skill en %s requiere revalidar el adaptador." % path)
        edited = edited.replace(ANCHOR, ANCHOR.removesuffix("    return m\n") + HOOK + "    return m\n")
        edited = edited.replace(OLD_QUEUE, NEW_QUEUE)
    if HOOK in edited:
        edited = edited.replace(HOOK, EXCHANGE_HOOK)
    if SENDER_FIELD not in edited:
        if edited.count(SENDER_ANCHOR) != 1:
            raise ValueError("No se encontró el origen de las corridas en %s." % path)
        edited = edited.replace(SENDER_ANCHOR, SENDER_ANCHOR + SENDER_FIELD)
    if MODE_HOOK not in edited:
        if edited.count(MODE_ANCHOR) != 1:
            raise ValueError("No se encontró un punto estable para sincronizar los modos en %s." % path)
        edited = edited.replace(MODE_ANCHOR, MODE_ANCHOR + MODE_HOOK)
        edited = edited.replace('"activa" if rule_active(ag)', '"presente" if rule_active(ag)')
    for marker, edits in ((CHAT_IMPORT, CHAT_EDITS), (MODEL_IMPORT, MODEL_EDITS), (TASK_FIELD, TASK_EDITS)):
        if marker not in edited:
            for before, after in edits:
                if edited.count(before) != 1:
                    raise ValueError("No se pudo conectar el adaptador en %s (%s)." %
                                     (path, before.strip().splitlines()[0]))
                edited = edited.replace(before, after)
    compile(edited, str(path), "exec")
    return edited, edited != original


def install(paths):
    candidates = sorted({path.resolve() for path in paths if path.is_file()})
    if not candidates:
        raise FileNotFoundError("No se encontró coord.py de la skill Coordinador.")
    prepared = [(path, *prepare(path)) for path in candidates]
    for path, edited, changed in prepared:
        for filename, source in MODULES.items():
            module = path.with_name(filename)
            temp_module = module.with_suffix(".tmp")
            shutil.copyfile(ROOT / "limites_ia" / source, temp_module)
            os.replace(temp_module, module)
        if changed:
            backup = path.with_suffix(".py.limites-ia.bak")
            if not backup.exists():
                shutil.copyfile(path, backup)
            temp = path.with_suffix(".tmp")
            temp.write_text(edited, encoding="utf-8", newline="\n")
            os.replace(temp, path)
        skill = path.parent.parent / "SKILL.md"
        if skill.is_file():
            content = skill.read_text(encoding="utf-8-sig")
            if "<!-- limites-ia-chat:start -->" not in content:
                backup = skill.with_suffix(".md.limites-ia.bak")
                if not backup.exists():
                    shutil.copyfile(skill, backup)
                temp = skill.with_suffix(".md.tmp")
                temp.write_text(content.rstrip() + "\n\n" + SKILL_CHAT, encoding="utf-8", newline="\n")
                os.replace(temp, skill)
        print("Integración del Coordinador instalada en", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coord", action="append", type=Path, help="Ruta explícita a coord.py")
    args = parser.parse_args()
    install(args.coord or discover())
