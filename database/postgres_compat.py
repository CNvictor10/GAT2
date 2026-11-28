"""Compatibility layer for the app's existing DB-API calls on PostgreSQL."""

import re
import sqlite3
import os
from urllib.parse import urlparse, parse_qs

import psycopg


class Row:
    def __init__(self, names, values):
        self._names = tuple(names)
        self._values = tuple(values)
        self._positions = {name: index for index, name in enumerate(self._names)}

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._values[key]
        return self._values[self._positions[key]]

    def __iter__(self):
        return iter(self._values)

    def __len__(self):
        return len(self._values)

    def keys(self):
        return self._names

    def get(self, key, default=None):
        try:
            return self[key]
        except (KeyError, IndexError):
            return default


def _replace_parameters(sql):
    result = []
    quote = None
    index = 0
    while index < len(sql):
        char = sql[index]
        if quote:
            result.append(char)
            if char == quote:
                if index + 1 < len(sql) and sql[index + 1] == quote:
                    result.append(sql[index + 1])
                    index += 1
                else:
                    quote = None
        elif char in ("'", '"'):
            quote = char
            result.append(char)
        elif char == '?':
            result.append('%s')
        else:
            result.append(char)
        index += 1
    return ''.join(result)


def _replace_strftime(sql):
    output = []
    index = 0
    pattern = re.compile(r'\bstrftime\s*\(', re.IGNORECASE)
    while True:
        match = pattern.search(sql, index)
        if not match:
            output.append(sql[index:])
            break
        output.append(sql[index:match.start()])
        start = match.end()
        depth = 0
        quote = None
        comma = None
        end = None
        position = start
        while position < len(sql):
            char = sql[position]
            if quote:
                if char == quote:
                    if position + 1 < len(sql) and sql[position + 1] == quote:
                        position += 1
                    else:
                        quote = None
            elif char in ("'", '"'):
                quote = char
            elif char == '(':
                depth += 1
            elif char == ')':
                if depth == 0:
                    end = position
                    break
                depth -= 1
            elif char == ',' and depth == 0 and comma is None:
                comma = position
            position += 1
        if comma is None or end is None:
            output.append(sql[match.start():])
            break
        format_value = sql[start:comma].strip()
        expression = sql[comma + 1:end].strip()
        formats = {
            '%Y-%m-%d %H:%M:%S': 'YYYY-MM-DD HH24:MI:SS',
            '%Y-%m-%d': 'YYYY-MM-DD',
            '%Y-%m': 'YYYY-MM',
        }
        if format_value.startswith("'") and format_value.endswith("'"):
            pg_format = formats.get(format_value[1:-1])
        else:
            pg_format = None
        if pg_format is None:
            output.append(sql[match.start():end + 1])
        else:
            output.append(f"to_char(CAST({expression} AS TIMESTAMP), '{pg_format}')")
        index = end + 1
    return ''.join(output)


def _translate_sql(sql):
    sql = _replace_strftime(sql)
    if re.match(r'\s*SELECT\b', sql, flags=re.IGNORECASE):
        sql = re.sub(
            r'([A-Za-z_][A-Za-z_0-9.]*(?:\([^()]*\))?)\s+COLLATE\s+NOCASE\b',
            r'LOWER(\1)',
            sql,
            flags=re.IGNORECASE,
        )
    sql = re.sub(r'\bCOLLATE\s+NOCASE\b', '', sql, flags=re.IGNORECASE)
    sql = re.sub(r'\bLIKE\b', 'ILIKE', sql, flags=re.IGNORECASE)
    sql = re.sub(
        r'\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b',
        'SERIAL PRIMARY KEY',
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(r'\bREAL\b', 'DOUBLE PRECISION', sql, flags=re.IGNORECASE)
    sql = re.sub(
        r'\bTEXT(\s+NOT NULL)?\s+DEFAULT\s+CURRENT_TIMESTAMP\b',
        r'TIMESTAMP\1 DEFAULT CURRENT_TIMESTAMP',
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(
        r'\bdate\(([^()]*)\)',
        r'CAST(\1 AS DATE)',
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(
        r'CAST\(\s*numero_importacion\s+AS\s+INTEGER\s*\)',
        "CAST(CASE WHEN numero_importacion ~ '^[0-9]+$' "
        "THEN numero_importacion ELSE '0' END AS INTEGER)",
        sql,
        flags=re.IGNORECASE,
    )
    sql = re.sub(r'\bBEGIN\s+IMMEDIATE\b', 'BEGIN', sql, flags=re.IGNORECASE)
    return _replace_parameters(sql)


class Cursor:
    def __init__(self, connection):
        self._connection = connection
        self._cursor = connection._connection.cursor()

    def execute(self, sql, parameters=()):
        table_info = re.fullmatch(
            r'\s*PRAGMA\s+table_info\(\s*([A-Za-z_][A-Za-z_0-9]*)\s*\)\s*;?\s*',
            sql,
            flags=re.IGNORECASE,
        )
        if table_info:
            table = table_info.group(1)
            self._cursor.execute(
                """
                SELECT c.ordinal_position - 1 AS cid,
                       c.column_name AS name,
                       c.data_type AS type,
                       CASE WHEN c.is_nullable = 'NO' THEN 1 ELSE 0 END AS notnull,
                       c.column_default AS dflt_value,
                       CASE WHEN EXISTS (
                           SELECT 1
                           FROM information_schema.key_column_usage k
                           WHERE k.table_schema = current_schema()
                             AND k.table_name = c.table_name
                             AND k.column_name = c.column_name
                             AND k.constraint_name IN (
                                 SELECT constraint_name
                                 FROM information_schema.table_constraints
                                 WHERE table_schema = current_schema()
                                   AND table_name = c.table_name
                                   AND constraint_type = 'PRIMARY KEY'
                             )
                       ) THEN 1 ELSE 0 END AS pk
                FROM information_schema.columns c
                WHERE c.table_schema = current_schema() AND c.table_name = %s
                ORDER BY c.ordinal_position
                """,
                (table,),
            )
            return self

        sql = re.sub(
            r"sqlite_master\s+WHERE\s+type\s*=\s*'table'\s+AND\s+name\s*=",
            "information_schema.tables WHERE table_schema = current_schema() AND table_name =",
            sql,
            flags=re.IGNORECASE,
        )
        sql = re.sub(
            r"SELECT\s+name\s+FROM\s+sqlite_master\s+WHERE\s+type\s*=\s*'table'",
            "SELECT table_name AS name FROM information_schema.tables WHERE table_schema = current_schema()",
            sql,
            flags=re.IGNORECASE,
        )
        if 'information_schema.tables' in sql:
            sql = re.sub(
                r'\bAND\s+name\s+IN\b',
                'AND table_name IN',
                sql,
                flags=re.IGNORECASE,
            )
        try:
                self._cursor.execute(_translate_sql(sql), parameters or None)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        if self._cursor.rowcount > 0:
            self._connection._total_changes += self._cursor.rowcount
        return self

    def executemany(self, sql, parameters):
        try:
            self._cursor.executemany(_translate_sql(sql), parameters)
        except psycopg.IntegrityError as exc:
            raise sqlite3.IntegrityError(str(exc)) from exc
        if self._cursor.rowcount > 0:
            self._connection._total_changes += self._cursor.rowcount
        return self

    @property
    def description(self):
        return self._cursor.description

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def _row(self, values):
        if values is None:
            return None
        return Row(
            [column.name for column in self._cursor.description],
            values,
        )

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(row) for row in self._cursor.fetchall()]

    def fetchmany(self, size=None):
        rows = self._cursor.fetchmany(size) if size is not None else self._cursor.fetchmany()
        return [self._row(row) for row in rows]

    def close(self):
        self._cursor.close()


class Connection:
    def __init__(self, database_url):
        sslmode = os.environ.get('GAT_DATABASE_SSLMODE', '').strip().lower()
        url = urlparse(database_url)
        query = parse_qs(url.query)
        sslmode_url = (query.get('sslmode', [''])[0] or '').lower()
        host = (url.hostname or '').lower()
        modo_seguro = sslmode or sslmode_url or ('disable' if host in {'localhost', '127.0.0.1', '::1'} else 'verify-full')

        if modo_seguro == 'disable' and host not in {'localhost', '127.0.0.1', '::1'}:
            raise RuntimeError(
                'PostgreSQL remoto requiere GAT_DATABASE_SSLMODE=verify-full '
                'y un certificado raíz confiable.'
            )
        if modo_seguro == 'verify-full':
            separator = '&' if '?' in database_url else '?'
            database_url = f'{database_url}{separator}sslmode=verify-full'
            ca_path = os.environ.get('GAT_DATABASE_SSLROOTCERT', '').strip()
            if ca_path:
                separator = '&' if '?' in database_url else '?'
                database_url = f'{database_url}{separator}sslrootcert={ca_path}'

        self._connection = psycopg.connect(database_url)
        self._total_changes = 0
        self._row_factory = None
        self.is_postgresql = True

    @property
    def row_factory(self):
        return self._row_factory

    @row_factory.setter
    def row_factory(self, value):
        self._row_factory = value

    @property
    def total_changes(self):
        return self._total_changes

    def cursor(self):
        return Cursor(self)

    def execute(self, sql, parameters=()):
        return self.cursor().execute(sql, parameters)

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()
