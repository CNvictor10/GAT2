"""Database connection configuration and DB-API connection factory."""
import os
import sqlite3
from backend.settings import DATABASE_PATH

DB_NAME = DATABASE_PATH
DATABASE_URL = os.environ.get('GAT_DATABASE_URL', '').strip()


def crear_conexion():
    if DATABASE_URL:
        from database.postgres_compat import Connection

        return Connection(DATABASE_URL)
    os.makedirs(os.path.dirname(DB_NAME), exist_ok=True)
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn
