"""Schema initialization and backward-compatible schema updates."""
import re
from database.connection import crear_conexion

def asegurar_columna_dni_usuarios(conn=None):
    """Añade DNI a bases existentes sin modificar las cuentas antiguas."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    cursor = conn.cursor()
    tabla = cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'usuarios'"
    ).fetchone()
    if not tabla:
        if cerrar_conexion:
            conn.close()
        return

    columnas = {fila[1] for fila in cursor.execute("PRAGMA table_info(usuarios)")}
    if 'dni' not in columnas:
        cursor.execute("ALTER TABLE usuarios ADD COLUMN dni TEXT")

    dnis_usados = {
        str(fila[0]).strip()
        for fila in cursor.execute("SELECT dni FROM usuarios WHERE dni IS NOT NULL AND dni <> ''")
    }
    for usuario_id, email in cursor.execute(
        "SELECT id, email FROM usuarios WHERE dni IS NULL AND email LIKE 'dni-%@users.invalid'"
    ).fetchall():
        coincidencia = re.fullmatch(r'dni-(\d{8})@users\.invalid', email or '', re.IGNORECASE)
        if coincidencia and coincidencia.group(1) not in dnis_usados:
            dni_legacy = coincidencia.group(1)
            cursor.execute("UPDATE usuarios SET dni=? WHERE id=?", (dni_legacy, usuario_id))
            dnis_usados.add(dni_legacy)

    cursor.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_usuarios_dni "
        "ON usuarios(dni) WHERE dni IS NOT NULL AND dni <> ''"
    )
    conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columna_unidades_por_caja(conn=None):
    """Guarda por separado el contenido de una caja y las existencias del producto."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    tabla = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventario'"
    ).fetchone()
    if tabla:
        columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(inventario)")}
        if 'unidades_por_caja' not in columnas:
            conn.execute("ALTER TABLE inventario ADD COLUMN unidades_por_caja INTEGER NOT NULL DEFAULT 0")
            conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columna_unidad_cotizacion(conn=None):
    """Guarda la unidad elegida para cada producto cotizado."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    tabla = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cotizacion_detalles'"
    ).fetchone()
    if tabla:
        columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(cotizacion_detalles)")}
        if 'unidad' not in columnas:
            conn.execute("ALTER TABLE cotizacion_detalles ADD COLUMN unidad TEXT NOT NULL DEFAULT 'und'")
            conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columna_unidades_detalle_cotizacion(conn=None):
    """Conserva en cada cotizaciÃ³n las unidades que contiene su empaque."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    tabla = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cotizacion_detalles'"
    ).fetchone()
    if tabla:
        columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(cotizacion_detalles)")}
        if 'unidades_por_caja' not in columnas:
            conn.execute("ALTER TABLE cotizacion_detalles ADD COLUMN unidades_por_caja INTEGER")
            conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columna_imagen_producto(conn=None):
    """Añade la ruta de imagen al catálogo existente sin alterar sus productos."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    tabla = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='inventario'"
    ).fetchone()
    if tabla:
        columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(inventario)")}
        if 'imagen' not in columnas:
            conn.execute("ALTER TABLE inventario ADD COLUMN imagen TEXT NOT NULL DEFAULT ''")
            conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columnas_administracion_usuarios(conn=None):
    """Añade los campos necesarios para suspender cuentas y exigir cambios de clave."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    tabla = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='usuarios'"
    ).fetchone()
    if tabla:
        columnas = {fila[1] for fila in conn.execute("PRAGMA table_info(usuarios)")}
        if 'activo' not in columnas:
            conn.execute("ALTER TABLE usuarios ADD COLUMN activo INTEGER NOT NULL DEFAULT 1")
        if 'debe_cambiar_password' not in columnas:
            conn.execute("ALTER TABLE usuarios ADD COLUMN debe_cambiar_password INTEGER NOT NULL DEFAULT 0")
        if 'session_version' not in columnas:
            conn.execute("ALTER TABLE usuarios ADD COLUMN session_version INTEGER NOT NULL DEFAULT 0")
        if 'celular' not in columnas:
            conn.execute("ALTER TABLE usuarios ADD COLUMN celular TEXT NOT NULL DEFAULT ''")
        conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columnas_razon_social_cotizaciones(conn=None):
    """Añade razones sociales configurables y guarda una copia en cada cotización."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    conn.execute(
        """CREATE TABLE IF NOT EXISTS razones_sociales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT NOT NULL COLLATE NOCASE UNIQUE,
            ruc TEXT NOT NULL DEFAULT '',
            telefono TEXT NOT NULL DEFAULT '',
            medios_pago TEXT NOT NULL DEFAULT '',
            activa INTEGER NOT NULL DEFAULT 1,
            fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_razones_sociales_nombre_lower "
        "ON razones_sociales(LOWER(nombre))"
    )
    tabla = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cotizaciones'"
    ).fetchone()
    if tabla:
        columnas = {fila[1] for fila in conn.execute('PRAGMA table_info(cotizaciones)')}
        migraciones = {
            'razon_social_id': 'INTEGER',
            'razon_social_nombre': "TEXT NOT NULL DEFAULT ''",
            'razon_social_ruc': "TEXT NOT NULL DEFAULT ''",
            'razon_social_telefono': "TEXT NOT NULL DEFAULT ''",
            'razon_social_medios_pago': "TEXT NOT NULL DEFAULT ''",
            'vendedor_nombre': "TEXT NOT NULL DEFAULT ''",
        }
        for columna, tipo in migraciones.items():
            if columna not in columnas:
                conn.execute(f'ALTER TABLE cotizaciones ADD COLUMN {columna} {tipo}')
        conn.execute(
            """UPDATE cotizaciones
               SET vendedor_nombre = COALESCE(
                   (SELECT nombre FROM usuarios WHERE usuarios.id = cotizaciones.usuario_id), ''
               )
               WHERE vendedor_nombre IS NULL OR TRIM(vendedor_nombre) = ''"""
        )
    conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_columnas_folios_y_cierres(conn=None):
    """Aplica al iniciar la app los folios mensuales y fechas operativas de caja."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    tablas = {fila[0] for fila in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN ('cotizaciones', 'cierres_caja')"
    )}
    if 'cotizaciones' in tablas:
        columnas = {fila[1] for fila in conn.execute('PRAGMA table_info(cotizaciones)')}
        if 'numero_cotizacion' not in columnas:
            conn.execute("ALTER TABLE cotizaciones ADD COLUMN numero_cotizacion TEXT NOT NULL DEFAULT ''")
        if 'observacion_rechazo' not in columnas:
            conn.execute("ALTER TABLE cotizaciones ADD COLUMN observacion_rechazo TEXT NOT NULL DEFAULT ''")
        filas_sin_folio = conn.execute(
            "SELECT id, fecha FROM cotizaciones WHERE numero_cotizacion IS NULL OR numero_cotizacion='' ORDER BY fecha, id"
        ).fetchall()
        for fila in filas_sin_folio:
            periodo = str(fila['fecha'] or '')[:7].replace('-', '')
            if len(periodo) != 6 or not periodo.isdigit():
                periodo = '000000'
            ultimo = conn.execute(
                "SELECT COALESCE(MAX(CAST(substr(numero_cotizacion, 8) AS INTEGER)), 0) "
                "FROM cotizaciones WHERE numero_cotizacion LIKE ?", (f'{periodo}-%',),
            ).fetchone()[0]
            conn.execute("UPDATE cotizaciones SET numero_cotizacion=? WHERE id=?",
                         (f'{periodo}-{ultimo + 1:04d}', fila['id']))
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_cotizaciones_numero ON cotizaciones(numero_cotizacion)")
    if 'cierres_caja' in tablas:
        columnas = {fila[1] for fila in conn.execute('PRAGMA table_info(cierres_caja)')}
        if 'fecha_operativa' not in columnas:
            conn.execute("ALTER TABLE cierres_caja ADD COLUMN fecha_operativa TEXT NOT NULL DEFAULT ''")
        if 'automatico' not in columnas:
            conn.execute("ALTER TABLE cierres_caja ADD COLUMN automatico INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE cierres_caja SET fecha_operativa=substr(fecha, 1, 10) WHERE fecha_operativa='' OR fecha_operativa IS NULL")
    conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_tablas_cierre_caja(conn=None):
    """Guarda ventas manuales y datos de apertura fuera de la sesión del navegador."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    conn.execute(
        """CREATE TABLE IF NOT EXISTS ventas_manuales_caja (
            id TEXT PRIMARY KEY,
            fecha_operativa TEXT NOT NULL,
            fecha TEXT NOT NULL,
            monto REAL NOT NULL,
            tipo_pago TEXT NOT NULL,
            usuario_id INTEGER NOT NULL,
            FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ventas_manuales_caja_fecha "
        "ON ventas_manuales_caja(fecha_operativa, fecha)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS configuracion_cierre_caja (
            fecha_operativa TEXT PRIMARY KEY,
            monto_apertura REAL NOT NULL DEFAULT 0,
            ingresos_extra REAL NOT NULL DEFAULT 0,
            egresos REAL NOT NULL DEFAULT 0,
            usuario_id INTEGER NOT NULL,
            actualizado_en TEXT NOT NULL,
            FOREIGN KEY (usuario_id) REFERENCES usuarios (id)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS estado_cierre_caja_automatico (
            id INTEGER PRIMARY KEY,
            fecha_procesada TEXT NOT NULL
        )"""
    )
    conn.commit()
    if cerrar_conexion:
        conn.close()

def asegurar_tabla_importaciones(conn=None):
    """Crea el registro independiente de seguimiento de importaciones."""
    cerrar_conexion = conn is None
    conn = conn or crear_conexion()
    conn.execute(
        """CREATE TABLE IF NOT EXISTS importaciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            numero_importacion TEXT NOT NULL UNIQUE,
            dua_dam TEXT NOT NULL DEFAULT '',
            fecha_emision_pedido TEXT,
            fecha_estimada_llegada TEXT,
            fecha_real_llegada TEXT,
            puerto_origen TEXT NOT NULL DEFAULT '',
            medio_transporte TEXT NOT NULL DEFAULT '',
            agente_carga TEXT NOT NULL DEFAULT '',
            demora_dias INTEGER,
            canal_sunat TEXT NOT NULL DEFAULT '',
            fecha_ingreso_callao TEXT,
            dias_levante INTEGER,
            incidencias TEXT NOT NULL DEFAULT '',
            categoria_producto TEXT NOT NULL DEFAULT '',
            volumen_peso TEXT NOT NULL DEFAULT '',
            proveedor TEXT NOT NULL DEFAULT '',
            tipo_proveedor TEXT NOT NULL DEFAULT '',
            fecha_creacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            fecha_actualizacion TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_importaciones_dua ON importaciones(dua_dam)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_importaciones_proveedor ON importaciones(proveedor)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_importaciones_canal ON importaciones(canal_sunat)"
    )
    conn.commit()
    if cerrar_conexion:
        conn.close()

def importar_productos_desde_excel(archivo=None):
    """Importa sin borrar productos ni cambiar el stock existente."""
    from backend.excel_handler import sincronizar_inventario_desde_excel

    resultado = sincronizar_inventario_desde_excel(archivo)
    if not resultado.get('success'):
        print(f"No se importó el Excel: {resultado.get('message', 'error desconocido')}")
        return 0
    return int(resultado.get('importados', 0))

def inicializar_db(importar_excel_si_vacio=True):
    """Crea tablas, añade columnas faltantes (migraciones) y datos iniciales."""
    conn = crear_conexion()
    cursor = conn.cursor()

    def check_and_add_column(table, column, type, default=None):
        cursor.execute(f"PRAGMA table_info({table})")
        cols = [col[1] for col in cursor.fetchall()]
        if column not in cols:
            print(f"Migrando: Añadiendo '{column}' a '{table}'...")
            default_clause = ""
            if default is not None:
                if default == 'NULL':
                    default_clause = " DEFAULT NULL"
                elif isinstance(default, (int, float)):
                    default_clause = f" DEFAULT {default}"
                else:
                    default_clause = f" DEFAULT '{default}'"
            try:
                cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {type}{default_clause}")
                conn.commit()
                print(f"Éxito: Columna {column} añadida a {table}.")
            except Exception as e:
                print(f"Error migración al añadir {column} a {table}: {e}")

    print("Creando o verificando tablas...")
    cursor.execute('''CREATE TABLE IF NOT EXISTS usuarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nombre TEXT NOT NULL,
        email TEXT UNIQUE,
        dni TEXT UNIQUE,
        password TEXT NOT NULL,
        rol TEXT NOT NULL DEFAULT 'usuario',
        activo INTEGER NOT NULL DEFAULT 1,
        debe_cambiar_password INTEGER NOT NULL DEFAULT 0,
        session_version INTEGER NOT NULL DEFAULT 0,
        fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
    asegurar_columna_dni_usuarios(conn)
    asegurar_columnas_administracion_usuarios(conn)

    cursor.execute('''CREATE TABLE IF NOT EXISTS inventario (
        id INTEGER PRIMARY KEY,
        nombre TEXT NOT NULL,
        nombre_en TEXT DEFAULT '',
        nombre_zh TEXT DEFAULT '',
        descripcion TEXT,
        cantidad INTEGER NOT NULL DEFAULT 0 CHECK(cantidad >= 0),
        precio_unitario REAL NOT NULL,
        precio_unidad REAL DEFAULT 0,
        umbral_stock INTEGER DEFAULT 10,
        costo_adquisicion REAL DEFAULT 0,
        unidades_por_caja INTEGER NOT NULL DEFAULT 0,
        imagen TEXT NOT NULL DEFAULT '',
        fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS cotizaciones (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cliente_nombre TEXT NOT NULL,
        cliente_celular TEXT,
        cliente_email TEXT,
        cliente_ruc TEXT,
        fecha TEXT NOT NULL,
        total REAL NOT NULL,
        estado TEXT NOT NULL DEFAULT 'pendiente',
        tipo_pago TEXT,
        fecha_aprobacion TEXT,
        cliente_direccion TEXT,
        usuario_id INTEGER NOT NULL,
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id))''')
    asegurar_columnas_razon_social_cotizaciones(conn)

    cursor.execute('''CREATE TABLE IF NOT EXISTS cotizacion_detalles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cotizacion_id INTEGER NOT NULL,
        producto_id INTEGER NOT NULL,
        cantidad INTEGER NOT NULL,
        descripcion TEXT,
        precio_unitario_cotizado REAL NOT NULL,
        costo_unitario REAL DEFAULT 0,
        unidades_por_caja INTEGER,
        FOREIGN KEY (cotizacion_id) REFERENCES cotizaciones (id),
        FOREIGN KEY (producto_id) REFERENCES inventario (id))''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS cierres_caja (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fecha TEXT NOT NULL,
        hora TEXT NOT NULL,
        total_ventas REAL NOT NULL,
        efectivo_en_caja REAL NOT NULL,
        diferencia REAL NOT NULL,
        observaciones TEXT,
        usuario_id INTEGER NOT NULL,
        desglose_pagos TEXT NOT NULL,
        diferencia_total REAL DEFAULT 0,
        monto_apertura REAL DEFAULT 0,
        ingresos_extra REAL DEFAULT 0,
        egresos REAL DEFAULT 0,
        efectivo_teorico REAL DEFAULT 0,
        otros_medios_teoricos REAL DEFAULT 0,
        costo_total_cierre REAL DEFAULT 0,
        ganancia_bruta REAL DEFAULT 0,
        fecha_operativa TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (usuario_id) REFERENCES usuarios (id))''')

    cursor.execute('''CREATE TABLE IF NOT EXISTS movimientos_caja (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        cotizacion_id INTEGER NOT NULL,
        fecha TEXT NOT NULL,
        ingreso_total REAL NOT NULL,
        costo_total REAL NOT NULL,
        tipo_pago TEXT NOT NULL DEFAULT 'Efectivo',
        FOREIGN KEY(cotizacion_id) REFERENCES cotizaciones(id))''')

    conn.commit()

    print("Iniciando migraciones de columnas...")
    asegurar_columnas_folios_y_cierres(conn)
    check_and_add_column('inventario', 'precio_unidad', 'REAL', 0.0)
    check_and_add_column('inventario', 'costo_adquisicion', 'REAL', 0.0)
    check_and_add_column('inventario', 'nombre_en', 'TEXT', '')
    check_and_add_column('inventario', 'nombre_zh', 'TEXT', '')
    check_and_add_column('inventario', 'unidades_por_caja', 'INTEGER', 0)
    check_and_add_column('inventario', 'imagen', 'TEXT', '')
    check_and_add_column('cotizaciones', 'fecha_aprobacion', 'TEXT', 'NULL')
    check_and_add_column('cotizaciones', 'cliente_direccion', 'TEXT', '')
    check_and_add_column('cotizaciones', 'observacion_rechazo', 'TEXT', '')
    # Asigna folios mensuales a los registros históricos, conservando el ID interno.
    check_and_add_column('cotizacion_detalles', 'costo_unitario', 'REAL', 0.0)
    check_and_add_column('cotizacion_detalles', 'unidad', "TEXT", 'und')
    asegurar_columna_unidades_detalle_cotizacion(conn)
    check_and_add_column('movimientos_caja', 'tipo_pago', 'TEXT', 'Efectivo')
    check_and_add_column('cierres_caja', 'diferencia_total', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'monto_apertura', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'ingresos_extra', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'egresos', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'efectivo_teorico', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'otros_medios_teoricos', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'costo_total_cierre', 'REAL', 0.0)
    check_and_add_column('cierres_caja', 'ganancia_bruta', 'REAL', 0.0)

    print("Verificando usuario administrador...")
    cursor.execute("SELECT COUNT(*) FROM usuarios WHERE rol='admin' AND activo=1")
    if cursor.fetchone()[0] == 0:
        print("No hay usuario administrador. Ejecuta crear_admin.py para habilitar el acceso inicial.")

    cursor.execute("SELECT COUNT(*) FROM inventario")
    inventario_vacio = cursor.fetchone()[0] == 0
    if inventario_vacio and importar_excel_si_vacio:
        print("📦 Inventario vacío: importando productos desde Excel sin borrar registros.")
        importar_productos_desde_excel()

    conn.close()
    print("✅ Inicialización de la base de datos completada.")

def sincronizar_inventario_desde_excel(archivo=None):
    from backend.excel_handler import sincronizar_inventario_desde_excel as sincronizar
    return sincronizar(archivo)
