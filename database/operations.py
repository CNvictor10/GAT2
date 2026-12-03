"""Transactional database operations for quotes, payments, and cash closing."""
import datetime
import json
import uuid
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
                       COALESCE(NULLIF(cd.unidades_por_caja, 0), 1) AS unidades_por_caja,
                       i.cantidad AS stock_actual, i.nombre AS prod_nombre
                FROM cotizacion_detalles cd
                JOIN inventario i ON i.id = cd.producto_id
                WHERE cd.cotizacion_id = ?
            """ + lock_inventory, (cotizacion_id,))
            detalles = cursor.fetchall()
            for detalle in detalles:
                unidades_totales = detalle['cantidad'] * detalle['unidades_por_caja']
                if unidades_totales > detalle['stock_actual']:
                    conn.rollback()
                    return {"success": False, "message": f"Stock insuficiente: {detalle['prod_nombre']}"}
            for detalle in detalles:
                unidades_totales = detalle['cantidad'] * detalle['unidades_por_caja']
                cursor.execute("UPDATE inventario SET cantidad = cantidad - ? WHERE id = ?",
                               (unidades_totales, detalle['producto_id']))
                cogs += (detalle['costo_unitario'] or 0.0) * unidades_totales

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

        movimientos.sort(key=lambda movimiento: (movimiento['fecha'], str(movimiento['id'])))
        return {
            "total_ventas": round(total, 2),
            "costo_total_cierre": round(cogs, 2),
            "desglose_pagos": desglose,
            "movimientos": movimientos,
        }
    finally:
        conn.close()


def incluir_ventas_manuales_en_resumen(datos, fecha_inicio, fecha_fin):
    """Include persisted manual sales in a cash close, without duplicating page rows."""
    conn = crear_conexion()
    try:
        filas = conn.execute(
            """SELECT monto, tipo_pago
               FROM ventas_manuales_caja
               WHERE fecha_operativa >= ? AND fecha_operativa <= ?""",
            (str(fecha_inicio)[:10], str(fecha_fin)[:10]),
        ).fetchall()
    finally:
        conn.close()

    for fila in filas:
        monto = float(fila['monto'] or 0)
        tipo_pago = fila['tipo_pago'] or 'Efectivo'
        datos['total_ventas'] = round(datos['total_ventas'] + monto, 2)
        datos['desglose_pagos'][tipo_pago] = round(
            datos['desglose_pagos'].get(tipo_pago, 0) + monto, 2
        )
    return datos


def _bloquear_fecha_cierre(conn, fecha_operativa):
    conn.execute("BEGIN IMMEDIATE;")
    if getattr(conn, 'is_postgresql', False):
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext(?))",
            (f"cierre-caja:{fecha_operativa}",),
        )


def obtener_configuracion_cierre_caja(fecha_operativa):
    conn = crear_conexion()
    try:
        fila = conn.execute(
            """SELECT monto_apertura, ingresos_extra, egresos, usuario_id
               FROM configuracion_cierre_caja WHERE fecha_operativa=?""",
            (fecha_operativa,),
        ).fetchone()
        return dict(fila) if fila else {
            'monto_apertura': 0.0,
            'ingresos_extra': 0.0,
            'egresos': 0.0,
            'usuario_id': None,
        }
    finally:
        conn.close()


def guardar_configuracion_cierre_caja(fecha_operativa, uid, apertura, extra, egresos):
    conn = crear_conexion()
    try:
        _bloquear_fecha_cierre(conn, fecha_operativa)
        if conn.execute(
            "SELECT 1 FROM cierres_caja WHERE fecha_operativa=?",
            (fecha_operativa,),
        ).fetchone():
            conn.rollback()
            return {"success": False, "message": "Esta fecha ya tiene un cierre registrado."}
        conn.execute(
            """INSERT INTO configuracion_cierre_caja
               (fecha_operativa, monto_apertura, ingresos_extra, egresos, usuario_id, actualizado_en)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(fecha_operativa) DO UPDATE SET
                   monto_apertura=excluded.monto_apertura,
                   ingresos_extra=excluded.ingresos_extra,
                   egresos=excluded.egresos,
                   usuario_id=excluded.usuario_id,
                   actualizado_en=excluded.actualizado_en""",
            (
                fecha_operativa,
                apertura,
                extra,
                egresos,
                uid,
                datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            ),
        )
        conn.commit()
        return {"success": True, "message": "Datos de apertura guardados."}
    except Exception as error:
        conn.rollback()
        return {"success": False, "message": f"No se pudieron guardar los datos de apertura: {error}"}
    finally:
        conn.close()


def obtener_ventas_manuales_caja(fecha_operativa):
    conn = crear_conexion()
    try:
        filas = conn.execute(
            """SELECT id, fecha, monto, tipo_pago, usuario_id
               FROM ventas_manuales_caja WHERE fecha_operativa=?
               ORDER BY fecha, id""",
            (fecha_operativa,),
        ).fetchall()
        return [dict(fila) for fila in filas]
    finally:
        conn.close()


def guardar_venta_manual_caja(fecha_operativa, uid, monto, tipo_pago):
    venta_id = uuid.uuid4().hex
    fecha = datetime.datetime.now()
    conn = crear_conexion()
    try:
        _bloquear_fecha_cierre(conn, fecha_operativa)
        if conn.execute(
            "SELECT 1 FROM cierres_caja WHERE fecha_operativa=?",
            (fecha_operativa,),
        ).fetchone():
            conn.rollback()
            return {"success": False, "message": "Esta fecha ya tiene un cierre registrado."}
        conn.execute(
            """INSERT INTO ventas_manuales_caja
               (id, fecha_operativa, fecha, monto, tipo_pago, usuario_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                venta_id,
                fecha_operativa,
                fecha.strftime('%Y-%m-%d %H:%M:%S'),
                monto,
                tipo_pago,
                uid,
            ),
        )
        conn.commit()
        return {
            "success": True,
            "venta": {
                "id": venta_id,
                "monto": monto,
                "tipo_pago": tipo_pago,
                "hora": fecha.strftime('%H:%M'),
            },
        }
    except Exception as error:
        conn.rollback()
        return {"success": False, "message": f"No se pudo guardar la venta manual: {error}"}
    finally:
        conn.close()


def eliminar_venta_manual_caja(venta_id):
    conn = crear_conexion()
    try:
        fila = conn.execute(
            "SELECT fecha_operativa FROM ventas_manuales_caja WHERE id=?",
            (venta_id,),
        ).fetchone()
        if not fila:
            return {"success": False, "message": "La venta manual ya no existe."}
        fecha_operativa = fila['fecha_operativa']
        _bloquear_fecha_cierre(conn, fecha_operativa)
        if conn.execute(
            "SELECT 1 FROM cierres_caja WHERE fecha_operativa=?",
            (fecha_operativa,),
        ).fetchone():
            conn.rollback()
            return {"success": False, "message": "No se pueden quitar ventas de una fecha ya cerrada."}
        conn.execute("DELETE FROM ventas_manuales_caja WHERE id=?", (venta_id,))
        conn.commit()
        return {"success": True}
    except Exception as error:
        conn.rollback()
        return {"success": False, "message": f"No se pudo eliminar la venta manual: {error}"}
    finally:
        conn.close()


def crear_cierre_caja(inicio, fin, uid, apertura, extra, egresos, fisico, obs, automatico=False):
    fecha_operativa = str(inicio)[:10]
    conn = crear_conexion()
    try:
        _bloquear_fecha_cierre(conn, fecha_operativa)
        existente = conn.execute("SELECT 1 FROM cierres_caja WHERE fecha_operativa=?", (fecha_operativa,)).fetchone()
        if existente:
            conn.rollback()
            return {"success": False, "message": f"La caja del {fecha_operativa} ya tiene un cierre registrado."}
        if automatico:
            configuracion = conn.execute(
                """SELECT monto_apertura, ingresos_extra, egresos
                   FROM configuracion_cierre_caja WHERE fecha_operativa=?""",
                (fecha_operativa,),
            ).fetchone()
            if configuracion:
                apertura, extra, egresos = (
                    float(configuracion['monto_apertura'] or 0),
                    float(configuracion['ingresos_extra'] or 0),
                    float(configuracion['egresos'] or 0),
                )
        datos = incluir_ventas_manuales_en_resumen(
            obtener_ventas_aprobadas_para_cierre(inicio, fin),
            inicio,
            fin,
        )
        total_ventas = datos['total_ventas']
        cogs = datos['costo_total_cierre']
        efectivo_ventas = datos['desglose_pagos'].get('Efectivo', 0.0)
        otros_medios_teoricos = total_ventas - efectivo_ventas
        efectivo_teorico = apertura + efectivo_ventas + extra - egresos
        if automatico:
            fisico = efectivo_teorico
            obs = (obs.strip() + ' ' if obs and obs.strip() else '') + (
                'Cierre automático con saldo teórico; no se realizó conteo físico.'
            )
        diferencia = fisico - efectivo_teorico
        ganancia = total_ventas - cogs
        fecha = datetime.datetime.now().strftime('%Y-%m-%d')
        hora = datetime.datetime.now().strftime('%H:%M:%S')
        conn.execute("""
            INSERT INTO cierres_caja (fecha, hora, total_ventas, efectivo_en_caja, diferencia,
            observaciones, usuario_id, desglose_pagos, monto_apertura, ingresos_extra, egresos,
            efectivo_teorico, otros_medios_teoricos, costo_total_cierre, ganancia_bruta,
            diferencia_total, fecha_operativa, automatico)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (fecha, hora, total_ventas, fisico, diferencia, obs, uid, json.dumps(datos['desglose_pagos']),
              apertura, extra, egresos, efectivo_teorico, otros_medios_teoricos, cogs, ganancia,
              diferencia, fecha_operativa, int(automatico)))
        conn.commit()
        return {"success": True, "message": "Cierre registrado."}
    except Exception as e:
        conn.rollback()
        return {"success": False, "message": f"Error: {str(e)}"}
    finally:
        conn.close()
