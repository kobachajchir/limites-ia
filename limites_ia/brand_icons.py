"""Guarda localmente los iconos públicos de los proveedores."""
import io
import sys
import zipfile
from pathlib import Path
from urllib.request import urlopen

ASSETS = Path(__file__).resolve().with_name('assets')
ANTIGRAVITY = 'https://antigravity.google/assets/image/brand/antigravity-icon__full-color.png'
OPENAI = 'https://cdn.openai.com/brand/openai-logos.zip'


def download(url):
    with urlopen(url, timeout=8) as response:
        return response.read()


def install():
    ASSETS.mkdir(exist_ok=True)
    antigravity = ASSETS / 'antigravity.png'
    try:
        if not antigravity.is_file():
            antigravity.write_bytes(download(ANTIGRAVITY))
    except OSError as error:
        print(f'Icono de Antigravity: {error}', file=sys.stderr)
    logos = {ASSETS / 'chatgpt-on-dark.png': 'White', ASSETS / 'chatgpt-on-light.png': 'Black'}
    missing = {path: color for path, color in logos.items() if not path.is_file()}
    if missing:
        try:
            with zipfile.ZipFile(io.BytesIO(download(OPENAI))) as archive:
                for path, color in missing.items():
                    path.write_bytes(archive.read(f'OpenAI-logos/PNGs/OAI_OpenAI-Blossom_{color}.png'))
        except (OSError, zipfile.BadZipFile, KeyError) as error:
            print(f'Iconos de OpenAI: {error}', file=sys.stderr)


if __name__ == '__main__':
    install()
