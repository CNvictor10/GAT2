"""Transactional database operations for quotes, payments, and cash closing."""
import datetime
import json
from database.connection import crear_conexion

def registrar_pago_cotizacion(cotizacion_id, monto, tipo_pago):
    conn = crear_conexion()
    try:
        cursor = conn.cursor()
        conn.execute("BEGIN IMMEDIATE;")
        lock_quote = " FOR UPDATE" if getattr(conn, 'is_postgresql', False) else ""
        cursor.execute(
            "SELECT id, total, estado, fecha_aprobacion FROM cotizaciones WHERE id = ?" + lock_quote,
            (cotizacion_id,),
        )
        cot = cursor.fetchone()
        if not cot:
            return {"success": False, "message": f"Cotización ID {cotizacion_id} no encontrada."}
        if cot['estado'] in ('Aprobada', 'Pagada'):
            return {"success": False, "message": "Esta cotización ya está pagada."}

        monto = round(float(monto), 2)
        total = round(float(cot['total'] or 0), 2)
        pagado = round(float(cursor.execute(
            "SELECT COALESCE(SUM(ingreso_total), 0) FROM movimientos_caja WHERE cotizacion_id = ?",
            (cotizacion_id,),
        ).fetchone()[0] or 0), 2)
        saldo = round(total - pagado, 2)
        if monto <= 0:
            return {"success": False, "message": "El monto del abono debe ser mayor que cero."}
        if monto > saldo + 0.001:
            return {"success": False, "message": f"El abono supera el saldo pendiente de S/ {saldo:,.2f}."}
        if not tipo_pago or not tipo_pago.strip():
            return {"success": False, "message": "Selecciona el medio de pago."}

        primer_abono = pagado <= 0
        cogs = 0.0
        if primer_abono:
            lock_inventory = " FOR UPDATE OF i" if getattr(conn, 'is_postgresql', False) else ""
            cursor.execute("""
                SELECT cd.producto_id, cd.cantidad, cd.costo_unitario,
                       i.cantidad AS stock_actual, i.nombre AS prod_nombre
                FROM cotizacion_detalles cd
                JOIN inventario i ON i.id = cd.producto_id
                WHERE cd.cotizacion_id = ?
            """ + lock_inventory, (cotizacion_id,))
            detalles = cursor.fetchall()
            for detalle in detalles:
                if detalle['cantidad'] > detalle['stock_actual']:
                    conn.rollback()
                    return {"success": False, "message": f"Stock insuficiente: {detalle['prod_nombre']}"}
            for detalle in detalles:
                cursor.execute("UPDATE inventario SET cantidad = cantidad - ? WHERE id = ?",
                               (detalle['cantidad'], detalle['producto_id']))
                cogs += (detalle['costo_unitario'] or 0.0) * detalle['cantidad']

        fecha_pago = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        nuevo_pagado = round(pagado + monto, 2)
        nuevo_estado = 'Pagada' if nuevo_pagado >= total - 0.001 else 'Parcial'
        cursor.execute("SELECT COUNT(DISTINCT tipo_pago) FROM movimientos_caja WHERE cotizacion_id=?",
                       (cotizacion_id,))
        metodos_previos = cursor.fetchone()[0]
        metodo_resumen = 'Mixto' if metodos_previos and cursor.execute(
            "SELECT 1 FROM movimientos_caja WHERE cotizacion_id=? AND tipo_pago<>? LIMIT 1",
            (cotizacion_id, tipo_pago),
        ).fetchone() else tipo_pago
        cursor.execute("UPDATE cotizaciones SET estado=?, tipo_pago=?, fecha_aprobacion=COALESCE(fecha_aprobacion, ?) WHERE id=?",
                       (nuevo_estado, metodo_resumen, fecha_pago, cotizacion_id))
        cursor.execute("INSERT INTO movimientos_caja (cotizacion_id, fecha, ingreso_total, costo_total, tipo_pago) VALUES (?,?,?,?,?)",
                       (cotizacion_id, fecha_pago, monto, cogs, tipo_pago))
        conn.commit()
        mensaje = "Pago completo registrado." if nuevo_estado == 'Pagada' else f"Abono registrado. Saldo pendiente: S/ {total - nuevo_pagado:,.2f}."
        if primer_abono:
            mensaje += " Stock descontado."
        return {"success": True, "message": mensaje}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"Error: {str(e)}"}
    finally:
        conn.close()

def aprobar_cotizacion(cotizacion_id, tipo_pago):
    """Compatibilidad con el flujo anterior: registra el saldo completo."""
    conn = crear_conexion()
    try:
        row = conn.execute("SELECT total FROM cotizaciones WHERE id=?", (cotizacion_id,)).fetchone()
        if not row:
            return {"success": False, "message": f"Cotización ID {cotizacion_id} no encontrada."}
        monto = round(float(row['total'] or 0), 2)
    finally:
        conn.close()
    return registrar_pago_cotizacion(cotizacion_id, monto, tipo_pago)

def obtener_ventas_aprobadas_para_cierre(fecha_inicio, fecha_fin):
    conn = crear_conexion()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT SUM(ingreso_total) as t, SUM(costo_total) as c FROM movimientos_caja WHERE fecha >= ? AND fecha <= ?",
                       (fecha_inicio, fecha_fin))
        res = cursor.fetchone()
        total = res['t'] or 0.0
        cogs = res['c'] or 0.0

        cursor.execute("SELECT tipo_pago, SUM(ingreso_total) as s FROM movimientos_caja WHERE fecha >= ? AND fecha <= ? GROUP BY tipo_pago",
                       (fecha_inicio, fecha_fin))
        desglose = {row['tipo_pago']: round(row['s'] or 0.0, 2) for row in cursor.fetchall()}

        cursor.execute("""
            SELECT mc.id, mc.cotizacion_id AS cot_id, mc.fecha,
                   mc.ingreso_total, mc.tipo_pago, c.cliente_nombre,
                   c.numero_cotizacion
            FROM movimientos_caja mc
            JOIN cotizaciones c ON c.id = mc.cotizacion_id
            WHERE mc.fecha >= ? AND mc.fecha <= ?
            ORDER BY mc.fecha, mc.id
        """, (fecha_inicio, fecha_fin))
        movimientos = []
        for row in cursor.fetchall():
            movimiento = dict(row)
            movimiento['fecha'] = str(movimiento['fecha']).split(' ')[-1][:5]
            movimientos.append(movimiento)

        return {"total_ventas": round(total, 2), "costo_total_cierre": round(cogs, 2), "desglose_pagos": desglose, "movimientos": movimientos}
    except Exception as e:
        return {"total_ventas": 0, "costo_total_cierre": 0, "desglose_pagos": {}, "movimientos": []}
    finally:
        conn.close()

def crear_cierre_caja(inicio, fin, uid, apertura, extra, egresos, fisico, obs):
    fecha_operativa = str(inicio)[:10]
    conn = crear_conexion()
    try:
        existente = conn.execute("SELECT 1 FROM cierres_caja WHERE fecha_operativa=?", (fecha_operativa,)).fetchone()
        if existente:
            return {"success": False, "message": f"La caja del {fecha_operativa} ya tiene un cierre registrado."}
    finally:
        conn.close()

    datos = obtener_ventas_aprobadas_para_cierre(inicio, fin)
    total_ventas = datos['total_ventas']
    cogs = datos['costo_total_cierre']

    efectivo_ventas = datos['desglose_pagos'].get('Efectivo', 0.0)
    otros_medios_teoricos = total_ventas - efectivo_ventas
    efectivo_teorico = apertura + efectivo_ventas + extra - egresos
    diferencia = fisico - efectivo_teorico
    ganancia = total_ventas - cogs

    conn = crear_conexion()
    try:
        fecha = datetime.datetime.now().strftime('%Y-%m-%d')
        hora = datetime.datetime.now().strftime('%H:%M:%S')
        conn.execute("""
            INSERT INTO cierres_caja (fecha, hora, total_ventas, efectivo_en_caja, diferencia,
            observaciones, usuario_id, desglose_pagos, monto_apertura, ingresos_extra, egresos,
            efectivo_teorico, otros_medios_teoricos, costo_total_cierre, ganancia_bruta, diferencia_total, fecha_operativa)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (fecha, hora, total_ventas, fisico, diferencia, obs, uid, json.dumps(datos['desglose_pagos']),
              apertura, extra, egresos, efectivo_teorico, otros_medios_teoricos, cogs, ganancia, diferencia, fecha_operativa))
        conn.commit()
        return {"success": True, "message": "Cierre registrado."}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"Error: {str(e)}"}
    finally:
        conn.close()
