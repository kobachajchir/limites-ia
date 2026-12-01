"""Sincroniza el bloque global del Coordinador sin editar otras instrucciones."""
import json
import os
import re
import tempfile
from pathlib import Path

START = "<!-- coordinador:start -->"
END = "<!-- coordinador:end -->"
RULES = {
    "off": (
        "## Coordinador apagado\n"
        "Resolvé las tareas en este agente. No actives la skill `coordinador`, "
        "consultes a otro agente ni delegues por este flujo mientras el modo esté apagado."
    ),
    "auto": (
        "## Coordinador a pedido\n"
        "Usá la skill global `coordinador` sólo cuando el usuario pida coordinar o delegar "
        "entre agentes. Leé su SKILL.md y seguí sus preguntas previas antes de iniciar el flujo. "
        "En las demás tareas trabajá en este agente."
    ),
    "on": (
        "## Coordinador activo\n"
        "Para tareas de varios pasos, leé la skill global `coordinador` al empezar. "
        "Consultá el modo y los roles actuales y seguí sus preguntas previas antes de delegar. "
        "Resolvé las tareas simples directamente en este agente."
    ),
}
BLOCK = re.compile(r"(?m)^" + re.escape(START) + r"[^\r\n]*\r?\n.*?^" +
                   re.escape(END) + r"[^\r\n]*", re.S)


def _read(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def has_mode(path, mode):
    original = _read(path)
    if not original:
        return False
    block = BLOCK.search(original.decode('utf-8-sig'))
    return bool(block and block.group().splitlines() == [START, *RULES[mode].splitlines(), END])


def _rule_bytes(original, mode, frontmatter):
    text = (original or b"").decode("utf-8-sig")
    eol = "\r\n" if "\r\n" in text else "\n"
    block = eol.join((START, RULES[mode].replace("\n", eol), END))
    if BLOCK.search(text):
        replacements = iter((block,))
        new = BLOCK.sub(lambda _match: next(replacements, ""), text)
    else:
        separated = text or (frontmatter or "").replace("\n", eol)
        if separated and not separated.endswith(eol*2):
            separated += eol if separated.endswith(eol) else eol*2
        new = separated + block + eol
    encoding = "utf-8-sig" if original and original.startswith(b"\xef\xbb\xbf") else "utf-8"
    return new.encode(encoding)


def _write(path, data):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".coordinador-", delete=False) as stream:
        temp = Path(stream.name)
        stream.write(data)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def apply_mode(mode, agents, get_spec, expand, config_file):
    changes = {}
    for agent in agents:
        spec = get_spec(agent)
        rules = spec.get("rules_file")
        if not rules:
            continue
        skill_file = Path(expand(spec["global_dir"])) / "coordinador" / "SKILL.md"
        if not skill_file.is_file():
            continue
        path = Path(expand(rules))
        before = _read(path)
        changes[path] = before, _rule_bytes(before, mode, spec.get("rules_frontmatter"))
    cfg_path = Path(config_file)
    previous = _read(cfg_path)
    settings = json.loads(previous.decode("utf-8-sig")) if previous else {}
    settings["mode"] = mode
    changes[cfg_path] = previous, (json.dumps(settings, indent=2, ensure_ascii=False)+"\n").encode("utf-8")

    applied = []
    try:
        for path, (before, after) in changes.items():
            if before == after:
                continue
            if _read(path) != before:
                raise OSError("El archivo cambió mientras se sincronizaban las reglas: %s" % path)
            _write(path, after)
            applied.append((path, before, after))
    except OSError:
        for path, before, after in reversed(applied):
            if _read(path) == after:
                _write(path, before)
        raise
    return [path for path, _, _ in applied if path != cfg_path]
