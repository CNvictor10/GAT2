"""Copy the active SQLite database into an empty PostgreSQL database."""

import os
import sqlite3
import sys

from database import DB_NAME, DATABASE_URL, crear_conexion, inicializar_db


TABLES = (
    'usuarios',
    'inventario',
    'razones_sociales',
    'cotizaciones',
    'cotizacion_detalles',
    'movimientos_caja',
    'cierres_caja',
    'importaciones',
)
SEQUENCED_TABLES = (
    'usuarios',
    'razones_sociales',
    'cotizaciones',
    'cotizacion_detalles',
    'movimientos_caja',
    'cierres_caja',
    'importaciones',
)


def _column_names(connection, table):
    return [row[1] for row in connection.execute(f'PRAGMA table_info({table})')]


def _check_foreign_keys(connection):
    relationships = (
        ('cotizaciones', 'usuario_id', 'usuarios', 'id'),
        ('cotizaciones', 'razon_social_id', 'razones_sociales', 'id'),
        ('cotizacion_detalles', 'cotizacion_id', 'cotizaciones', 'id'),
        ('cotizacion_detalles', 'producto_id', 'inventario', 'id'),
        ('cierres_caja', 'usuario_id', 'usuarios', 'id'),
        ('movimientos_caja', 'cotizacion_id', 'cotizaciones', 'id'),
    )
    for child, child_key, parent, parent_key in relationships:
        orphan = connection.execute(
            f"""SELECT 1 FROM {child} c
                LEFT JOIN {parent} p ON p.{parent_key} = c.{child_key}
                WHERE c.{child_key} IS NOT NULL AND p.{parent_key} IS NULL
                LIMIT 1"""
        ).fetchone()
        if orphan:
            raise RuntimeError(f'La tabla {child} contiene una referencia inválida a {parent}.')


def migrate():
    if not DATABASE_URL:
        raise RuntimeError(
            'Configura GAT_DATABASE_URL para apuntar a la base PostgreSQL de destino.'
        )
    if not os.path.isfile(DB_NAME):
        raise RuntimeError(f'No se encontró la base SQLite de origen: {DB_NAME}')

    sqlite_connection = sqlite3.connect(DB_NAME)
    sqlite_connection.row_factory = sqlite3.Row
    try:
        integrity = sqlite_connection.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise RuntimeError(f'La base SQLite no pasó integrity_check: {integrity}')
        invalid_reference = sqlite_connection.execute('PRAGMA foreign_key_check').fetchone()
        if invalid_reference:
            raise RuntimeError(
                'La base SQLite contiene una referencia inválida en '
                f'{invalid_reference[0]} (fila {invalid_reference[1]}).'
            )
        source_tables = {
            row[0]
            for row in sqlite_connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        source_tables.intersection_update(TABLES)
        if not source_tables:
            raise RuntimeError('No se encontraron tablas de GAT en la base SQLite.')

        postgres_connection = crear_conexion()
        try:
            existing_tables = postgres_connection.execute(
                """SELECT table_name
                   FROM information_schema.tables
                   WHERE table_schema = current_schema()
                     AND table_name IN (?, ?, ?, ?, ?, ?, ?, ?)""",
                TABLES,
            ).fetchall()
            for row in existing_tables:
                table = row[0]
                count = postgres_connection.execute(
                    f'SELECT COUNT(*) FROM {table}'
                ).fetchone()[0]
                if count:
                    raise RuntimeError(
                        f'La tabla PostgreSQL {table} ya contiene {count} registros. '
                        'La migración se detuvo sin copiar ni modificar registros.'
                    )
        finally:
            postgres_connection.close()

        inicializar_db(importar_excel_si_vacio=False)
        postgres_connection = crear_conexion()
        try:
            for table in TABLES:
                count = postgres_connection.execute(
                    f'SELECT COUNT(*) FROM {table}'
                ).fetchone()[0]
                if count:
                    raise RuntimeError(
                        f'La tabla PostgreSQL {table} ya contiene {count} registros. '
                        'La migración se detuvo sin copiar datos.'
                    )

            source_counts = {}
            for table in TABLES:
                if table not in source_tables:
                    continue
                source_columns = _column_names(sqlite_connection, table)
                target_columns = _column_names(postgres_connection, table)
                if not set(source_columns).issubset(target_columns):
                    missing = sorted(set(source_columns) - set(target_columns))
                    raise RuntimeError(
                        f'El esquema PostgreSQL de {table} no tiene las columnas: '
                        f'{", ".join(missing)}.'
                    )
                rows = sqlite_connection.execute(f'SELECT * FROM {table}').fetchall()
                source_counts[table] = len(rows)
                if not rows:
                    continue
                placeholders = ', '.join('?' for _ in source_columns)
                columns_sql = ', '.join(source_columns)
                postgres_connection.cursor().executemany(
                    f'INSERT INTO {table} ({columns_sql}) VALUES ({placeholders})',
                    [tuple(row[column] for column in source_columns) for row in rows],
                )

            for table in SEQUENCED_TABLES:
                if table not in source_tables:
                    continue
                postgres_connection.execute(
                    """SELECT setval(
                           pg_get_serial_sequence(%s, 'id'),
                           COALESCE(MAX(id), 1),
                           MAX(id) IS NOT NULL
                       ) FROM """ + table,
                    (table,),
                )

            _check_foreign_keys(postgres_connection)
            for table, expected in source_counts.items():
                actual = postgres_connection.execute(
                    f'SELECT COUNT(*) FROM {table}'
                ).fetchone()[0]
                if actual != expected:
                    raise RuntimeError(
                        f'Verificación fallida en {table}: SQLite={expected}, '
                        f'PostgreSQL={actual}.'
                    )
            postgres_connection.commit()
        except Exception:
            postgres_connection.rollback()
            raise
        finally:
            postgres_connection.close()
        print('Migración completada. SQLite se conservó sin cambios.')
        for table, count in source_counts.items():
            print(f'  {table}: {count}')
    finally:
        sqlite_connection.close()


if __name__ == '__main__':
    try:
        migrate()
    except Exception as exc:
        print(f'No se completó la migración: {exc}', file=sys.stderr)
        raise SystemExit(1) from exc
