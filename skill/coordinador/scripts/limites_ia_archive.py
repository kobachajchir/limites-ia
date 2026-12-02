"""Ubicación de la comunicación y los informes del Coordinador."""
import hashlib
import json
import os
import tempfile
from pathlib import Path


def location(config):
    value = config.get('archive_dir')
    return Path(value).expanduser() if isinstance(value, str) and value else None


def archives(config):
    current = location(config)
    previous = config.get('archive_history', [])
    result = [current] if current is not None else []
    if isinstance(previous, list):
        result.extend(Path(value).expanduser() for value in previous if isinstance(value, str) and value)
    return tuple(dict.fromkeys(result))


def _project_directory(archive, cwd):
    absolute = os.path.abspath(cwd)
    key = hashlib.sha256(os.path.normcase(absolute).encode('utf-8')).hexdigest()[:12]
    return archive / f'{Path(absolute).name or "proyecto"}-{key}'


def destination(cwd, config):
    archive = location(config)
    if archive is None:
        return Path(cwd) / '.coord'
    return _project_directory(archive, cwd)


def prepare_destination(cwd, config):
    root = destination(cwd, config)
    root.mkdir(parents=True, exist_ok=True)
    try:
        with (root / '.gitignore').open('x', encoding='utf-8') as ignore:
            ignore.write('*\n')
    except FileExistsError:
        pass
    return root


def project_metadata(cwd, config):
    roots = [_project_directory(archive, cwd) for archive in archives(config)]
    roots.append(Path(cwd) / '.coord')
    return (meta for root in dict.fromkeys(roots) for meta in root.glob('*/meta.json'))


def set_location(config_file, folder):
    config_file = Path(config_file)
    previous = config_file.read_bytes() if config_file.exists() else b''
    config = json.loads(previous.decode('utf-8-sig')) if previous else {}
    if not isinstance(config, dict):
        raise ValueError('La configuración del Coordinador debe ser un objeto JSON.')
    past = archives(config)
    current = Path(folder).expanduser().resolve() if folder else None
    if current:
        current.mkdir(parents=True, exist_ok=True)
    config['archive_dir'] = str(current) if current else None
    config['archive_history'] = [str(path) for path in past if path != current]
    config_file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=config_file.parent, prefix='.coord-config-', delete=False) as stream:
        staging = Path(stream.name)
        stream.write((json.dumps(config, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    try:
        existing = config_file.read_bytes() if config_file.exists() else b''
        if existing != previous:
            raise OSError('La configuración cambió. Volvé a guardar la carpeta.')
        os.replace(staging, config_file)
    finally:
        staging.unlink(missing_ok=True)
