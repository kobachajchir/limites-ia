"""Preferencias por agente y modelos que puede mostrar el selector local."""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

EFFORT_LABELS = {
    'none': 'Sin razonamiento', 'minimal': 'Mínimo', 'low': 'Bajo', 'medium': 'Medio',
    'high': 'Alto', 'xhigh': 'Muy alto', 'max': 'Máximo', 'ultra': 'Ultra',
    'ultracode': 'Ultracode',
}
BASIC = ('low', 'medium', 'high')
CLAUDE_EFFORTS = (*BASIC, 'xhigh', 'max')
PROVIDER_EFFORTS = {
    'codex': tuple(name for name in EFFORT_LABELS if name != 'ultracode'),
    'claude': (*CLAUDE_EFFORTS, 'ultracode'),
    'antigravity': CLAUDE_EFFORTS,
}
CLAUDE_MODELS = ('sonnet', 'opus', 'haiku', 'fable')
ANTIGRAVITY_MODELS = {
    'Gemini 4 Hydrogen': (*BASIC, 'xhigh'), 'Gemini 4 Neon': (*BASIC, 'xhigh'),
    'Gemini 4 Carbon': BASIC, 'Claude Sonnet 5.5': (*BASIC, 'max'),
    'Claude Opus 5.5': (*BASIC, 'max'), 'Orchestrator': (),
}
MODEL_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._:\[\]() /+@-]{0,159}\Z')


@dataclass(frozen=True)
class Profile:
    model: str = ''
    effort: str = ''


def default_profile(agent):
    """Modelo y razonamiento que el agente usa por defecto (su propia configuración), sin credenciales."""
    try:
        if agent == 'codex':
            home = Path(os.environ.get('CODEX_HOME') or '~/.codex').expanduser()
            text = (home / 'config.toml').read_text(encoding='utf-8-sig')
            # sólo claves de primer nivel (antes de la primera [sección])
            top = text.split('\n[', 1)[0]
            model = re.search(r'(?m)^model\s*=\s*"([^"]+)"', top)
            effort = re.search(r'(?m)^model_reasoning_effort\s*=\s*"([^"]+)"', top)
            return Profile(model.group(1) if model else '', effort.group(1) if effort else '')
        if agent == 'claude':
            data = json.loads((Path.home() / '.claude' / 'settings.json').read_text(encoding='utf-8-sig'))
            model = data.get('model') if isinstance(data.get('model'), str) else ''
            effort = data.get('effortLevel') if isinstance(data.get('effortLevel'), str) else ''
            return Profile(model, effort if effort in EFFORT_LABELS else '')
    except (OSError, ValueError, AttributeError):
        pass
    return Profile()


def describe(profile, default=False):
    """'opus · Alto' para mostrar debajo del nombre del agente."""
    model = profile.model or ('Modelo predeterminado' if not profile.effort else 'Predeterminado')
    effort = EFFORT_LABELS.get(profile.effort, profile.effort)
    return ' · '.join(part for part in (model, effort) if part)


def valid_model(value):
    return isinstance(value, str) and (value == '' or MODEL_ID.fullmatch(value) is not None)


def valid_effort(agent, value):
    return isinstance(value, str) and (not value or value in PROVIDER_EFFORTS.get(agent, ()))


def preference(agent, options):
    if not isinstance(options, dict):
        return Profile()
    model, effort = options.get('model'), options.get('reasoning_effort')
    return Profile(model if valid_model(model) else '', effort if valid_effort(agent, effort) else '')


def codex_catalog(home=None):
    """Leer el catálogo que mantiene el CLI para la cuenta activa, sin iniciar sesión."""
    cache = Path(home or os.environ.get('CODEX_HOME') or '~/.codex').expanduser() / 'models_cache.json'
    try:
        data = json.loads(cache.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}
    models = data.get('models') if isinstance(data, dict) else None
    if not isinstance(models, list):
        return {}
    catalog = {}
    for model in models:
        if not isinstance(model, dict) or model.get('visibility') != 'list':
            continue
        slug = model.get('slug')
        if not slug or not valid_model(slug):
            continue
        levels = model.get('supported_reasoning_levels')
        catalog[slug] = tuple(dict.fromkeys(
            level['effort'] for level in (levels if isinstance(levels, list) else ())
            if isinstance(level, dict) and level.get('effort') and valid_effort('codex', level['effort'])))
    return catalog


def catalog_for(agent):
    if agent == 'codex':
        return codex_catalog()
    if agent == 'claude':
        return dict.fromkeys(CLAUDE_MODELS, CLAUDE_EFFORTS)
    if agent == 'antigravity':
        return ANTIGRAVITY_MODELS
    return dict.fromkeys(('auto', 'pro', 'flash', 'flash-lite'), ())


def levels_for(agent, model, catalog):
    if model in catalog:
        return catalog[model]
    if agent == 'claude':
        if re.match(r'claude-(?:sonnet|opus)-4-6(?:\D|$)', model):
            return (*BASIC, 'max')
        if re.match(r'claude-(?:opus-4-[78]|(?:haiku|sonnet|opus|fable)-5)(?:\D|$)', model):
            return CLAUDE_EFFORTS
        if re.match(r'claude-(?:haiku|sonnet|opus)-[1-4](?:\D|$)', model):
            return ()
    if agent == 'codex' and not model and catalog:
        return tuple(value for value in EFFORT_LABELS if all(value in levels for levels in catalog.values()))
    return BASIC if agent in ('codex', 'claude', 'antigravity') else ()


def effort_args(driver, effort):
    if not effort or not valid_effort(driver, effort):
        return []
    if driver == 'codex':
        return ['-c', 'model_reasoning_effort=' + json.dumps(effort)]
    if driver == 'claude':
        return ['--effort', effort]
    return []
