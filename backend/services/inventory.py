"""Inventory write operations with explicit transaction handling."""

from database import crear_conexion


def crear_producto(datos):
    conn = crear_conexion()
    try:
        cursor = conn.cursor()
        cursor.execute('SELECT MAX(id) FROM inventario')
        nuevo_id = (cursor.fetchone()[0] or 0) + 1
        cursor.execute(
            """INSERT INTO inventario (
                   id, nombre, nombre_en, nombre_zh, descripcion, cantidad,
                   precio_unitario, precio_unidad, umbral_stock, costo_adquisicion,
                   unidades_por_caja, imagen
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                nuevo_id,
                datos['nombre'],
                datos.get('nombre_en', ''),
                datos.get('nombre_zh', ''),
                datos['descripcion'],
                datos['cantidad'],
                datos['precio_unitario'],
                datos['precio_unitario'],
                datos['umbral_stock'],
                0,
                datos.get('unidades_por_caja', 1),
                datos.get('imagen', ''),
            ),
        )
        conn.commit()
        return nuevo_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def actualizar_producto(producto_id, datos):
    conn = crear_conexion()
    try:
        conn.execute(
            """UPDATE inventario SET
                   nombre = ?, descripcion = ?, cantidad = ?,
                   precio_unitario = ?, precio_unidad = ?, umbral_stock = ?,
                   costo_adquisicion = ?, unidades_por_caja = ?, imagen = ?,
                   fecha_actualizacion = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (
                datos['nombre'],
                datos['descripcion'],
                datos['cantidad'],
                datos['precio_unitario'],
                datos['precio_unitario'],
                datos['umbral_stock'],
                datos['costo_adquisicion'],
                datos.get('unidades_por_caja', 1),
                datos['imagen'],
                producto_id,
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def eliminar_producto(producto_id):
    conn = crear_conexion()
    try:
        cursor = conn.execute('DELETE FROM inventario WHERE id = ?', (producto_id,))
        conn.commit()
        return cursor.rowcount > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
