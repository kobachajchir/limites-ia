# Doble clic para abrir Límites IA (pythonw: sin consola).
import os
import sys
from pathlib import Path

# Una instalación creada desde una app empaquetada puede estar en LocalCache.
# Resolver su config DESPUÉS de que Python inicializa site-packages conserva Pillow.
here = Path(__file__).resolve().parent
cache = here.parent.parent
if (here.parent.name.lower() == 'local' and cache.name.lower() == 'localcache'
        and cache.parent.parent.name.lower() == 'packages'):
    roaming = cache / 'Roaming'
    if (roaming / 'LimitesIA' / 'config.json').is_file():
        os.environ['APPDATA'] = str(roaming)
    os.environ['LOCALAPPDATA'] = str(cache.parent.parent.parent)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from limites_ia.app import main  # noqa: E402

main()
