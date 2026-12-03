"""Public database API retained for existing imports and commands."""
from database.connection import DATABASE_URL, DB_NAME, crear_conexion
from database.inventory import (
    buscar_productos_bd,
    get_productos_bajo_stock_bd,
    obtener_inventario_desde_bd,
    obtener_producto_por_id_bd,
    precio_producto_unitario,
)
from database.operations import (
    aprobar_cotizacion,
    crear_cierre_caja,
    eliminar_venta_manual_caja,
    guardar_configuracion_cierre_caja,
    guardar_venta_manual_caja,
    incluir_ventas_manuales_en_resumen,
    obtener_configuracion_cierre_caja,
    obtener_ventas_manuales_caja,
    obtener_ventas_aprobadas_para_cierre,
    registrar_pago_cotizacion,
)
from database.schema import (
    asegurar_columna_dni_usuarios,
    asegurar_columna_imagen_producto,
    asegurar_columna_unidad_cotizacion,
    asegurar_columna_unidades_detalle_cotizacion,
    asegurar_columna_unidades_por_caja,
    asegurar_columnas_administracion_usuarios,
    asegurar_columnas_folios_y_cierres,
    asegurar_columnas_razon_social_cotizaciones,
    asegurar_tablas_cierre_caja,
    asegurar_tabla_importaciones,
    importar_productos_desde_excel,
    inicializar_db,
    sincronizar_inventario_desde_excel,
)
