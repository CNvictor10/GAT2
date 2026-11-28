"""Create an isolated, non-overwriting SQLite and product-image staging copy."""

import argparse
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from backend.settings import DATABASE_PATH, PRODUCT_UPLOAD_FOLDER, PROJECT_ROOT
from database.connection import DATABASE_URL


DEFAULT_SOURCE = Path(DATABASE_PATH)
DEFAULT_IMAGES = Path(PRODUCT_UPLOAD_FOLDER)


def prepare_staging(source, destination):
    source = Path(source).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    database_target = destination / 'gat.sqlite3'
    images_target = destination / 'uploads' / 'products'

    if DATABASE_URL and not os.environ.get('GAT_DATABASE_PATH'):
        raise RuntimeError(
            'GAT está configurada para PostgreSQL. Este comando copia SQLite; '
            'prepara la base PostgreSQL con pg_dump y copia las imágenes por separado.'
        )
    if not source.is_file():
        raise FileNotFoundError(f'No se encontró la base SQLite de origen: {source}')
    if destination.exists():
        raise FileExistsError(
            f'El destino ya existe: {destination}. Elige otro directorio para evitar sobrescribir datos.'
        )
    if source == database_target:
        raise ValueError('El origen y el destino de la base deben ser distintos.')

    destination.mkdir(parents=True)
    try:
        with closing(sqlite3.connect(source)) as source_connection:
            integrity = source_connection.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity != 'ok':
                raise RuntimeError(f'La base de origen no pasó integrity_check: {integrity}')
            with closing(sqlite3.connect(database_target)) as target_connection:
                source_connection.backup(target_connection)
                target_integrity = target_connection.execute('PRAGMA integrity_check').fetchone()[0]
                if target_integrity != 'ok':
                    raise RuntimeError(f'La copia no pasó integrity_check: {target_integrity}')

        if DEFAULT_IMAGES.is_dir():
            shutil.copytree(DEFAULT_IMAGES, images_target)
        else:
            images_target.mkdir(parents=True)
    except Exception:
        shutil.rmtree(destination, ignore_errors=True)
        raise

    print(f'Copia de preproducción creada en: {destination}')
    print('Actívala con: $env:GAT_DATA_DIR = (Resolve-Path <destino>).Path')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--source',
        default=str(DEFAULT_SOURCE),
        help=f'Base SQLite de origen (predeterminado: {DEFAULT_SOURCE})',
    )
    parser.add_argument(
        '--destination',
        default=str(Path(PROJECT_ROOT) / 'data' / 'staging'),
        help='Directorio nuevo para la copia (no puede existir previamente).',
    )
    arguments = parser.parse_args()
    prepare_staging(arguments.source, arguments.destination)


if __name__ == '__main__':
    main()
