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
DEFAULT_PROFILE = "general"


def level_of(cfg):
    try:
        v = int(cfg.get("expressiveness", DEFAULT_LEVEL))
    except (TypeError, ValueError):
        v = DEFAULT_LEVEL
    return min(5, max(1, v))


def all_profiles(cfg):
    """Perfiles integrados + los del usuario (config.json → "profiles": {id: {label, instructions}})."""
    out = dict(PROFILES)
    custom = cfg.get("profiles")
    if isinstance(custom, dict):
        for key, val in custom.items():
            if isinstance(key, str) and key and isinstance(val, dict) and isinstance(val.get("instructions"), str):
                out[key] = (str(val.get("label") or key), val["instructions"])
    return out


def profile_of(cfg):
    name = cfg.get("brief_profile")
    return name if isinstance(name, str) and name in all_profiles(cfg) else DEFAULT_PROFILE


def version(cfg):
    """Huella corta de las pautas vigentes: cambia sólo si cambian perfil, nivel o el texto del perfil."""
    import hashlib
    lvl = level_of(cfg)
    pid = profile_of(cfg)
    text = "%d|%s|%s" % (lvl, pid, all_profiles(cfg)[pid][1])
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


def guide(cfg):
    """Pre-instrucciones que el pensador sigue al escribir el plan o el brief."""
    lvl = level_of(cfg)
    name, budget, rule = LEVELS[lvl]
    pid = profile_of(cfg)
    plabel, ptext = all_profiles(cfg)[pid]
    lines = [
        "PAUTAS PARA EL PENSADOR (cómo escribirle al ejecutor) · versión %s" % version(cfg),
        "Reglas fijas para TODO este chat: no hace falta volver a leerlas. Al delegar pasá --pautas %s;"
        " si el usuario las cambia, delegate te avisa y te muestra las nuevas." % version(cfg),
        "Perfil: %s · Expresividad: %d/5 (%s)" % (plabel, lvl, name),
        "- Extensión: hasta ~%d palabras por sección del plan (o por brief suelto)." % budget,
        "- %s" % rule,
    ]
    if ptext:
        lines += ["", "Perfil %s:" % plabel, ptext]
    lines += ["", "Siempre: rutas en vez de contenido pegado; ACEPTACIÓN con comandos o comprobaciones concretas."]
    return "\n".join(lines)
