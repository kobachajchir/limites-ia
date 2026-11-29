"""Expresividad y perfiles del PENSADOR: pre-instrucciones que definen cómo le escribe al ejecutor.

Lo comparten el widget (selector) y la skill coordinador (`coord.py guide`), copiado allá como
`limites_ia_expression.py`. Sin dependencias.
"""

LEVELS = {
    1: ("Mínima", 90,
        "Sólo OBJETIVO y ACEPTACIÓN. Nada de explicaciones: el ejecutor decide el cómo."),
    2: ("Concisa", 160,
        "OBJETIVO, rutas clave y ACEPTACIÓN. Una línea de contexto si hace falta."),
    3: ("Normal", 260,
        "OBJETIVO, CONTEXTO (rutas), RESTRICCIONES y ACEPTACIÓN. Pasos sólo si el orden importa."),
    4: ("Detallada", 480,
        "Además de lo normal: explicá el PORQUÉ de las decisiones, los casos borde y qué NO hacer. "
        "Pasos numerados y concretos."),
    5: ("Exhaustiva", 850,
        "Todo explícito: decisiones con su motivo, cada paso, casos borde, ejemplos de entrada/salida, "
        "criterios de aceptación medibles y qué revisar antes de entregar. No dejes nada a interpretar."),
}
DEFAULT_LEVEL = 3

# Descripción corta que el widget muestra debajo de la barra
LEVEL_DETAIL = {
    1: "≈90 palabras · sólo objetivo y aceptación",
    2: "≈160 palabras · objetivo, rutas y aceptación",
    3: "≈260 palabras · contexto, límites y aceptación",
    4: "≈480 palabras · + porqué y casos borde",
    5: "≈850 palabras · todo explícito, con ejemplos",
}

PROFILES = {
    "general": ("General", ""),
    "ui": ("UI / diseño",
           "Es una tarea de interfaz. Describí el layout de modo que no haya nada que adivinar:\n"
           "- Jerarquía: contenedor → secciones → componentes, en orden visual (incluí un esquema ASCII).\n"
           "- Para cada elemento: qué es, su texto exacto, posición y alineación, tamaño, márgenes y "
           "espaciados (px), tipografía (familia, tamaño, peso), colores (hex o tokens), bordes y radios.\n"
           "- Estados: normal, hover, foco, presionado, deshabilitado, vacío, cargando y error.\n"
           "- Comportamiento: qué pasa al hacer clic, animaciones (duración y easing), responsive (breakpoints).\n"
           "- Accesibilidad: roles, etiquetas, contraste y orden de foco.\n"
           "- Aceptación visual verificable: capturas o medidas que el ejecutor pueda comprobar."),
    "backend": ("Backend / lógica",
                "Especificá contratos (funciones, endpoints, firmas, tipos), formato de datos, manejo de errores "
                "y bordes, efectos secundarios, compatibilidad hacia atrás y los tests que lo prueban."),
    "datos": ("Datos / scripts",
              "Indicá origen y formato de entrada, transformación paso a paso, formato exacto de salida, "
              "tamaños esperados, idempotencia y un ejemplo pequeño de entrada → salida."),
    "docs": ("Documentación",
             "Definí el público, el tono, la estructura (títulos), qué ejemplos incluir y qué dejar afuera."),
    "fix": ("Corrección de bug",
            "Describí el síntoma, cómo reproducirlo, la causa si ya la sabés, la corrección esperada y la "
            "prueba que demuestra que no vuelve a pasar. No toques nada fuera de eso."),
}
DEFAULT_PROFILE = "auto"   # el perfil se sugiere según la tarea


def level_of(cfg):
    try:
        v = int(cfg.get("expressiveness", DEFAULT_LEVEL))
    except (TypeError, ValueError):
        v = DEFAULT_LEVEL
    return min(5, max(1, v))


# ---------------------------------------------------------------- perfil automático (sugerido por la tarea)
AUTO = "auto"
AUTO_LABEL = "Automático (según la tarea)"

# Palabras que delatan el tipo de tarea. Sin tildes y en minúscula; '*' = prefijo (ui* = ui, uis...).
KEYWORDS = {
    "fix": ("bug", "error*", "falla*", "fallo*", "no funciona", "no anda", "se rompe", "roto*", "arregl*",
            "corregi*", "corrige*", "crash*", "excepcion*", "traceback", "regresion*", "no carga", "no abre",
            "aparece dos veces", "duplicad*", "se cuelga"),
    "ui": ("ui", "ux", "interfaz", "layout", "pantalla*", "boton*", "diseno*", "css", "html", "estilo*",
           "componente*", "widget*", "panel*", "vista*", "frontend", "animacion*", "color*", "tipografia*",
           "icono*", "modal*", "formulario*", "responsive", "tema oscuro", "tema claro", "pixel*", "alinea*",
           "padding", "margen*", "hover", "tooltip*", "menu*", "barra*", "tarjeta*", "react", "tailwind"),
    "backend": ("api", "endpoint*", "servidor*", "backend", "base de datos", "sql", "query", "consulta*",
                "autentica*", "auth", "login", "token*", "servicio*", "microservicio*", "webhook*", "rest",
                "graphql", "cola*", "cache", "migracion*", "orm", "modelo de datos"),
    "datos": ("csv", "excel", "xlsx", "json", "dataset*", "datos", "etl", "pandas", "parse*", "parsear",
              "importa*", "exporta*", "transforma*", "limpia*", "estadistic*", "grafico*", "analisis",
              "script*", "automatiza*", "scrap*"),
    "docs": ("documenta*", "readme", "manual", "guia*", "tutorial*", "docs", "changelog", "explica*",
             "redact*", "articulo*", "informe*", "presentacion*"),
}
PRIORITY = ("fix", "ui", "backend", "datos", "docs")   # desempate: un bug de UI sigue siendo un bug


def _norm(text):
    import unicodedata
    text = unicodedata.normalize("NFD", str(text or "").lower())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _matches(words, text):
    import re
    hits = []
    for w in words:
        w = _norm(w)
        if w.endswith("*"):
            pat = r"\b" + re.escape(w[:-1]) + r"\w*"
        else:
            pat = r"\b" + re.escape(w) + r"\b"
        m = re.search(pat, text)
        if m:
            hits.append(m.group(0))
    return hits


def suggest(text, cfg=None):
    """Perfil sugerido para una tarea: (id, etiqueta, palabras que lo delataron). 'general' si nada encaja.
    Los perfiles propios pueden declarar "keywords": [...] en config.json."""
    cfg = cfg or {}
    norm = _norm(text)
    profiles = all_profiles(cfg)
    table = dict(KEYWORDS)
    custom = cfg.get("profiles") if isinstance(cfg.get("profiles"), dict) else {}
    for key, val in custom.items():
        if isinstance(val, dict) and isinstance(val.get("keywords"), list) and key in profiles:
            table[key] = tuple(str(k) for k in val["keywords"])
    scored = []
    for key, words in table.items():
        hits = _matches(words, norm)
        if hits:
            rank = PRIORITY.index(key) if key in PRIORITY else -1   # los propios ganan los empates
            scored.append((len(hits), -rank, key, hits))
    if not scored:
        return "general", profiles["general"][0], []
    scored.sort(reverse=True)
    _, _, key, hits = scored[0]
    return key, profiles[key][0], list(dict.fromkeys(hits))[:4]


def all_profiles(cfg):
    """Perfiles integrados + los del usuario (config.json → "profiles": {id: {label, instructions, keywords}})."""
    out = dict(PROFILES)
    custom = cfg.get("profiles")
    if isinstance(custom, dict):
        for key, val in custom.items():
            if isinstance(key, str) and key and key != AUTO and isinstance(val, dict) \
                    and isinstance(val.get("instructions"), str):
                out[key] = (str(val.get("label") or key), val["instructions"])
    return out


def choices(cfg):
    """Opciones para el selector: Automático primero y después los perfiles."""
    return [(AUTO, AUTO_LABEL)] + [(k, v[0]) for k, v in all_profiles(cfg).items()]


def profile_of(cfg):
    """Perfil configurado: 'auto' (predeterminado) o el id de un perfil existente."""
    name = cfg.get("brief_profile", AUTO)
    if name == AUTO:
        return AUTO
    return name if isinstance(name, str) and name in all_profiles(cfg) else AUTO


def effective(cfg, task=None, override=None):
    """(id del perfil a usar, motivo). override > perfil fijo > sugerido por la tarea > general."""
    if override and override in all_profiles(cfg):
        return override, "elegido para esta tarea"
    pid = profile_of(cfg)
    if pid != AUTO:
        return pid, "fijado por el usuario"
    if task:
        key, _, hits = suggest(task, cfg)
        return key, ("sugerido por: " + ", ".join(hits)) if hits else "sin pistas claras: general"
    return "general", "automático sin descripción de la tarea"


def version(cfg, profile=None):
    """Huella corta de las pautas: cambia sólo si cambian el nivel, el perfil o el texto del perfil."""
    import hashlib
    lvl = level_of(cfg)
    pid = profile or effective(cfg)[0]
    text = "%d|%s|%s" % (lvl, pid, all_profiles(cfg).get(pid, ("", ""))[1])
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def valid_versions(cfg):
    """Versiones aceptadas al delegar: la del perfil fijo, o cualquiera del nivel actual si es automático."""
    if profile_of(cfg) == AUTO:
        return {version(cfg, p): p for p in all_profiles(cfg)}
    pid = profile_of(cfg)
    return {version(cfg, pid): pid}


def guide(cfg, task=None, override=None):
    """Pre-instrucciones que el pensador sigue al escribir el plan o el brief."""
    lvl = level_of(cfg)
    name, budget, rule = LEVELS[lvl]
    pid, why = effective(cfg, task, override)
    plabel, ptext = all_profiles(cfg)[pid]
    ver = version(cfg, pid)
    auto = profile_of(cfg) == AUTO and not override
    lines = [
        "PAUTAS PARA EL PENSADOR (cómo escribirle al ejecutor) · versión %s" % ver,
        ("Reglas fijas para TODO este chat: no hace falta volver a leerlas. Al delegar pasá --pautas %s;"
         " si el usuario las cambia, delegate te avisa y te muestra las nuevas." % ver),
        "Perfil: %s (%s) · Expresividad: %d/5 (%s)" % (plabel, why, lvl, name),
    ]
    if auto and not task:
        lines.append("- Perfil AUTOMÁTICO: para cada tarea nueva corré `coord guide --tarea \"<pedido>\"` y "
                     "usá el perfil que sugiere (o `--perfil X` si preferís otro).")
    elif auto:
        lines.append("- Perfil AUTOMÁTICO: si la próxima tarea es de otro tipo, volvé a correr "
                     "`coord guide --tarea \"<pedido>\"`; si es del mismo tipo, seguí con estas pautas.")
    lines += ["- Extensión: hasta ~%d palabras por sección del plan (o por brief suelto)." % budget,
              "- %s" % rule]
    if ptext:
        lines += ["", "Perfil %s:" % plabel, ptext]
    lines += ["", "Siempre: rutas en vez de contenido pegado; ACEPTACIÓN con comandos o comprobaciones concretas."]
    return "\n".join(lines)
