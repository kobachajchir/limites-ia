"""Conecta avisos y reglas de modo a la skill Coordinador existente."""
import argparse
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULES = {"limites_ia_signal.py": "coord_signal.py", "limites_ia_modes.py": "coord_rules.py"}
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


def discover():
    home = Path.home()
    return [home / path / "coordinador" / "scripts" / "coord.py" for path in (
        ".codex/skills", ".claude/skills", ".gemini/config/skills", ".gemini/skills", ".agents/skills")]


def prepare(path):
    original = path.read_text(encoding="utf-8-sig")
    edited = original
    if HOOK not in edited and EXCHANGE_HOOK not in edited:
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
        print("Avisos y reglas instalados en", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coord", action="append", type=Path, help="Ruta explícita a coord.py")
    args = parser.parse_args()
    install(args.coord or discover())
