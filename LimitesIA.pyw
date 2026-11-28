# Doble clic para abrir Límites IA (pythonw: sin consola).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from limites_ia.app import main  # noqa: E402

main()
