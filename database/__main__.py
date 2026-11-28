"""Allow `python -m database` to initialize the active database."""

from database import crear_conexion, inicializar_db


if __name__ == '__main__':
    inicializar_db()
    print("\nBase de datos lista para usar.")
    conn = crear_conexion()
    try:
        total = conn.execute("SELECT COUNT(*) AS total FROM inventario").fetchone()['total']
        print(f"Productos en inventario: {total}")
    finally:
        conn.close()
