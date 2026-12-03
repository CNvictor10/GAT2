"""Inventory queries and product data mapping."""

from database.connection import crear_conexion


def precio_producto_unitario(precio_legacy, precio_unidad=0):
    """Devuelve el precio unitario y usa el precio antiguo como respaldo."""
    try:
        unitario = float(precio_unidad or 0)
    except (TypeError, ValueError):
        unitario = 0
    if unitario > 0:
        return unitario
    try:
        return float(precio_legacy or 0)
    except (TypeError, ValueError):
        return 0

def obtener_inventario_desde_bd():
    """Obtiene todos los productos desde la base de datos"""
    try:
        conn = crear_conexion()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, nombre, nombre_en, nombre_zh, descripcion,
                   cantidad, precio_unitario, precio_unidad, umbral_stock, costo_adquisicion,
                   unidades_por_caja, imagen
            FROM inventario
            ORDER BY nombre
        """)
        productos = []
        for row in cursor.fetchall():
            productos.append({
                'id': row[0],
                'nombre': row[1],
                'nombre_en': row[2] or '',
                'nombre_zh': row[3] or '',
                'descripcion': row[4] or '',
                'cantidad': row[5] or 0,
            'precio_unitario': precio_producto_unitario(row[6], row[7]),
            'precio_unidad': precio_producto_unitario(row[6], row[7]),
                'umbral_stock': row[8] or 5,
                'costo_adquisicion': row[9] or 0,
                'unidades_por_caja': row[10] or 0,
                'imagen': row[11] or ''
            })
        conn.close()
        return productos
    except Exception as e:
        print(f"Error obteniendo inventario: {e}")
        return []

def obtener_producto_por_id_bd(producto_id):
    """Obtiene un producto específico desde la base de datos"""
    conn = crear_conexion()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, nombre, nombre_en, nombre_zh, descripcion,
               cantidad, precio_unitario, precio_unidad, umbral_stock, costo_adquisicion, unidades_por_caja, imagen
        FROM inventario
        WHERE id = ?
    """, (producto_id,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return {
            'id': row[0],
            'nombre': row[1],
            'nombre_en': row[2] or '',
            'nombre_zh': row[3] or '',
            'descripcion': row[4] or '',
            'cantidad': row[5] or 0,
            'precio_unitario': precio_producto_unitario(row[6], row[7]),
                'precio_unidad': precio_producto_unitario(row[6], row[7]),
            'umbral_stock': row[8] or 5,
            'costo_adquisicion': row[9] or 0,
            'unidades_por_caja': row[10] or 0,
            'imagen': row[11] or ''
        }
    return None

def get_productos_bajo_stock_bd():
    """Obtiene productos con stock bajo desde la base de datos"""
    conn = crear_conexion()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, nombre, cantidad, umbral_stock
        FROM inventario
        WHERE cantidad <= umbral_stock
        ORDER BY cantidad ASC
    """)
    productos = []
    for row in cursor.fetchall():
        productos.append({
            'id': row[0],
            'nombre': row[1],
            'cantidad': row[2] or 0,
            'umbral_stock': row[3] or 5
        })
    conn.close()
    return productos

def buscar_productos_bd(query):
    """Busca productos en la base de datos"""
    conn = crear_conexion()
    cursor = conn.cursor()
    query = f"%{query}%"
    cursor.execute("""
        SELECT id, nombre, nombre_en, nombre_zh, descripcion,
               cantidad, precio_unitario, precio_unidad, umbral_stock, costo_adquisicion,
               unidades_por_caja, imagen
        FROM inventario
        WHERE nombre LIKE ? OR descripcion LIKE ? OR nombre_en LIKE ? OR nombre_zh LIKE ?
        ORDER BY nombre
    """, (query, query, query, query))
    productos = []
    for row in cursor.fetchall():
        productos.append({
            'id': row[0],
            'nombre': row[1],
            'nombre_en': row[2] or '',
            'nombre_zh': row[3] or '',
            'descripcion': row[4] or '',
            'cantidad': row[5] or 0,
            'precio_unitario': precio_producto_unitario(row[6], row[7]),
                'precio_unidad': precio_producto_unitario(row[6], row[7]),
            'umbral_stock': row[8] or 5,
            'costo_adquisicion': row[9] or 0,
            'unidades_por_caja': row[10] or 0,
            'imagen': row[11] or ''
        })
    conn.close()
    return productos
