"""Instala el aviso opcional de Límites IA en la skill Coordinador existente."""
import argparse
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "limites_ia" / "coord_signal.py"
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


def discover():
    home = Path.home()
    return [home / path / "coordinador" / "scripts" / "coord.py" for path in (
        ".codex/skills", ".claude/skills", ".gemini/config/skills", ".gemini/skills", ".agents/skills")]


def prepare(path):
    original = path.read_text(encoding="utf-8-sig")
    edited = original
    if HOOK not in edited:
        if edited.count(ANCHOR) != 1 or edited.count(OLD_QUEUE) != 1:
            raise ValueError("La versión de la skill en %s requiere revalidar el adaptador." % path)
        edited = edited.replace(ANCHOR, ANCHOR.removesuffix("    return m\n") + HOOK + "    return m\n")
        edited = edited.replace(OLD_QUEUE, NEW_QUEUE)
    compile(edited, str(path), "exec")
    return edited, edited != original


def install(paths):
    candidates = sorted({path.resolve() for path in paths if path.is_file()})
    if not candidates:
        raise FileNotFoundError("No se encontró coord.py de la skill Coordinador.")
    prepared = [(path, *prepare(path)) for path in candidates]
    for path, edited, changed in prepared:
        module = path.with_name("limites_ia_signal.py")
        temp_module = module.with_suffix(".tmp")
        shutil.copyfile(SOURCE, temp_module)
        os.replace(temp_module, module)
        if changed:
            backup = path.with_suffix(".py.limites-ia.bak")
            if not backup.exists():
                shutil.copyfile(path, backup)
            temp = path.with_suffix(".tmp")
            temp.write_text(edited, encoding="utf-8", newline="\n")
            os.replace(temp, path)
        print("Avisos instalados en", path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coord", action="append", type=Path, help="Ruta explícita a coord.py")
    args = parser.parse_args()
    install(args.coord or discover())
