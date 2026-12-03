"""Rutas de cash closing."""

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
import datetime
import flask_login
import io
import json
import os
import sqlite3
from decimal import Decimal, InvalidOperation
# Blueprint registration is centralized in backend.routes.
from database import (
    crear_cierre_caja,
    crear_conexion,
    eliminar_venta_manual_caja,
    guardar_configuracion_cierre_caja,
    guardar_venta_manual_caja,
    incluir_ventas_manuales_en_resumen,
    obtener_configuracion_cierre_caja,
    obtener_ventas_manuales_caja,
    obtener_ventas_aprobadas_para_cierre,
)

from backend.routes.auth import role_required
from backend.cash_closing_scheduler import procesar_cierres_automaticos


def _leer_monto_no_negativo(valor, nombre):
    try:
        monto = Decimal(str(valor))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f'El valor de {nombre} no es válido.')
    if not monto.is_finite() or monto < 0:
        raise ValueError(f'El valor de {nombre} debe ser un monto no negativo.')
    return float(monto.quantize(Decimal('0.01')))


def _fecha_operativa_solicitada(valor):
    try:
        fecha_operativa = datetime.date.fromisoformat(str(valor or ''))
    except ValueError as error:
        raise ValueError('La fecha operativa no es válida.') from error
    if fecha_operativa > datetime.date.today():
        raise ValueError('No se pueden registrar movimientos para una fecha futura.')
    return fecha_operativa.isoformat()

def obtener_cotizaciones_del_dia(conn, fecha_operativa):
    cursor = conn.cursor()
    cursor.execute('''
        SELECT mc.cotizacion_id, mc.fecha AS fecha_pago, mc.ingreso_total,
               mc.tipo_pago, c.numero_cotizacion, c.cliente_nombre,
               c.cliente_celular, c.total AS total_cotizacion, c.estado,
               COALESCE(NULLIF(TRIM(c.vendedor_nombre), ''), u.nombre) AS creador
        FROM movimientos_caja mc
        JOIN cotizaciones c ON c.id = mc.cotizacion_id
        LEFT JOIN usuarios u ON u.id = c.usuario_id
        WHERE date(mc.fecha) = ?
        ORDER BY mc.fecha, mc.id
    ''', (fecha_operativa,))
    cotizaciones = {}
    for pago in cursor.fetchall():
        cot_id = pago['cotizacion_id']
        if cot_id not in cotizaciones:
            cotizaciones[cot_id] = {
                'id': cot_id,
                'numero': pago['numero_cotizacion'] or str(cot_id),
                'cliente': pago['cliente_nombre'],
                'celular': pago['cliente_celular'] or '',
                'total': pago['total_cotizacion'] or 0,
                'estado': pago['estado'],
                'creador': pago['creador'] or '',
                'pagos_dia': [],
                'total_pagado_dia': 0,
                'productos': [],
            }
        fecha_pago = str(pago['fecha_pago'] or '')
        cotizaciones[cot_id]['pagos_dia'].append({
            'fecha': fecha_pago[11:16],
            'medio': pago['tipo_pago'] or 'No especificado',
            'monto': pago['ingreso_total'] or 0,
        })
        cotizaciones[cot_id]['total_pagado_dia'] += pago['ingreso_total'] or 0

    for cot_id, cotizacion in cotizaciones.items():
        cursor.execute('''
            SELECT COALESCE(i.nombre, 'Producto eliminado') AS nombre,
                   cd.cantidad, cd.precio_unitario_cotizado,
                   cd.cantidad * cd.precio_unitario_cotizado AS subtotal
            FROM cotizacion_detalles cd
            LEFT JOIN inventario i ON i.id = cd.producto_id
            WHERE cd.cotizacion_id = ?
            ORDER BY cd.id
        ''', (cot_id,))
        cotizacion['productos'] = [dict(row) for row in cursor.fetchall()]
    return list(cotizaciones.values())

bp = Blueprint('cash_closing', __name__)

@bp.route('/cierre_caja', methods=['GET', 'POST'])
@role_required('caja')
def cierre_caja():
    try:
        procesar_cierres_automaticos(
            admin_principal_id=current_app.config.get('ADMIN_PRINCIPAL_ID', 1)
        )
    except Exception:
        current_app.logger.exception('No se pudieron recuperar los cierres automáticos pendientes.')
        flash('No se pudieron procesar los cierres automáticos pendientes. Revisa el registro del servidor.', 'danger')

    hoy = datetime.date.today()
    conn = crear_conexion()
    fecha_solicitada = request.values.get('fecha', '').strip()
    if fecha_solicitada:
        try:
            fecha_operativa = datetime.date.fromisoformat(fecha_solicitada)
        except Exception:
            fecha_operativa = hoy
    else:
        fecha_operativa = hoy

    cierre_actual = conn.execute(
        "SELECT automatico FROM cierres_caja WHERE fecha_operativa=?",
        (fecha_operativa.isoformat(),),
    ).fetchone()
    cierre_ya_registrado = cierre_actual is not None

    fechas_pendientes = [
        r[0] for r in conn.execute(
            """SELECT DISTINCT date(fecha)
               FROM movimientos_caja mc
               WHERE NOT EXISTS (
                   SELECT 1 FROM cierres_caja cc WHERE cc.fecha_operativa = date(mc.fecha)
               )
               ORDER BY date(mc.fecha) ASC"""
        ).fetchall()
    ]
    conn.close()

    fecha_objetivo = fecha_operativa.isoformat()
    hoy_ini = f'{fecha_objetivo} 00:00:00'
    hoy_fin = f'{fecha_objetivo} 23:59:59'
    segundos_hasta_cambio = max(
        1,
        (
            datetime.datetime.combine(hoy + datetime.timedelta(days=1), datetime.time.min)
            - datetime.datetime.now()
        ).total_seconds(),
    )

    if request.method == 'POST':
        if cierre_ya_registrado:
            flash('Esta fecha ya tiene un cierre. No se registrÃ³ otro.', 'warning')
            return redirect(url_for('cash_closing.cierre_caja', fecha=fecha_objetivo))
        try:
            res = crear_cierre_caja(
                hoy_ini, hoy_fin, flask_login.current_user.id,
                float(request.form.get('monto_apertura', 0)),
                float(request.form.get('ingresos_extra', 0)),
                float(request.form.get('egresos', 0)),
                float(request.form.get('efectivo_en_caja', 0)),
                request.form.get('observaciones', '')
            )
            if res['success']:
                flash('Cierre Guardado', 'success')
                return redirect(url_for('cash_closing.cierre_caja', fecha=fecha_objetivo))
            else:
                flash(res['message'], 'danger')
        except Exception as e:
            flash(f'Error: {e}', 'danger')

    datos = obtener_ventas_aprobadas_para_cierre(hoy_ini, hoy_fin)
    ganancia = datos['total_ventas'] - datos['costo_total_cierre']
    conn = crear_conexion()
    cierres_recientes = conn.execute("""
        SELECT c.id, c.fecha, c.fecha_operativa, c.total_ventas, c.diferencia,
               c.automatico, u.nombre
        FROM cierres_caja c JOIN usuarios u ON u.id=c.usuario_id
        ORDER BY c.fecha_operativa DESC, c.fecha DESC
    """).fetchall()
    cierres_recientes = [dict(cierre) for cierre in cierres_recientes]
    for cierre in cierres_recientes:
        fecha_op = cierre.get('fecha_operativa') or str(cierre.get('fecha') or '')[:10]
        cierre['fecha_operativa'] = fecha_op
        try:
            cierre['fecha'] = datetime.datetime.strptime(fecha_op, '%Y-%m-%d').strftime('%d/%m/%Y')
        except Exception:
            cierre['fecha'] = fecha_op
        cierre['cotizaciones_dia'] = obtener_cotizaciones_del_dia(conn, fecha_op)
    conn.close()
    ventas_manuales = obtener_ventas_manuales_caja(fecha_objetivo)
    configuracion_cierre = obtener_configuracion_cierre_caja(fecha_objetivo)

    return render_template('cierre_caja/cierre.html',
                           total_ventas=datos['total_ventas'],
                           desglose_ventas=datos['desglose_pagos'],
                           total_cogs_dia=datos['costo_total_cierre'],
                           ganancia_bruta_dia=ganancia,
                           movimientos_db=datos['movimientos'],
                           cierres_recientes=cierres_recientes,
                           fecha_hoy=fecha_operativa.strftime('%d/%m/%Y'),
                           today_iso=hoy.isoformat(),
                           fecha_operativa_iso=fecha_operativa.isoformat(),
                           segundos_hasta_cambio=segundos_hasta_cambio,
                           fechas_pendientes=fechas_pendientes,
                           cierre_pendiente=fecha_operativa < hoy,
                           cierre_ya_registrado=cierre_ya_registrado,
                           cierre_automatico=bool(cierre_actual['automatico']) if cierre_actual else False,
                           ventas_manuales=ventas_manuales,
                           configuracion_cierre=configuracion_cierre)


@bp.route('/cierre_caja/configuracion', methods=['POST'])
@role_required('caja')
def guardar_configuracion_cierre():
    try:
        datos = request.get_json(silent=True) or request.form
        fecha_operativa = _fecha_operativa_solicitada(datos.get('fecha_operativa'))
        montos = (
            _leer_monto_no_negativo(datos.get('monto_apertura'), 'monto inicial'),
            _leer_monto_no_negativo(datos.get('ingresos_extra'), 'ingresos extra'),
            _leer_monto_no_negativo(datos.get('egresos'), 'egresos'),
        )
    except ValueError as error:
        return jsonify({'success': False, 'message': str(error)}), 400
    resultado = guardar_configuracion_cierre_caja(
        fecha_operativa,
        flask_login.current_user.id,
        *montos,
    )
    return jsonify(resultado), 200 if resultado['success'] else 409


@bp.route('/cierre_caja/ventas-manuales', methods=['POST'])
@role_required('caja')
def registrar_venta_manual_caja():
    try:
        datos = request.get_json(silent=True) or request.form
        fecha_operativa = _fecha_operativa_solicitada(datos.get('fecha_operativa'))
        monto = _leer_monto_no_negativo(datos.get('monto'), 'venta')
        if monto <= 0:
            raise ValueError('El monto de la venta debe ser mayor que cero.')
        tipo_pago = str(datos.get('tipo_pago') or '').strip()
        if tipo_pago not in {'Efectivo', 'Tarjeta', 'Yape', 'Plin', 'Transferencia'}:
            raise ValueError('Selecciona un medio de pago válido.')
    except ValueError as error:
        return jsonify({'success': False, 'message': str(error)}), 400
    resultado = guardar_venta_manual_caja(
        fecha_operativa,
        flask_login.current_user.id,
        monto,
        tipo_pago,
    )
    return jsonify(resultado), 201 if resultado['success'] else 409


@bp.route('/cierre_caja/ventas-manuales/<string:venta_id>', methods=['DELETE'])
@role_required('caja')
def quitar_venta_manual_caja(venta_id):
    resultado = eliminar_venta_manual_caja(venta_id)
    return jsonify(resultado), 200 if resultado['success'] else 409

@bp.route('/cierre_caja/historial')
@role_required('caja')
def historial_cierre_caja():
    return redirect(url_for('cash_closing.cierre_caja'))

@bp.route('/cierre_caja/editar/<int:id>', methods=['GET', 'POST'])
@role_required('caja')
def editar_cierre_caja(id):
    conn = crear_conexion()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, fecha_operativa FROM cierres_caja WHERE id=?",
        (id,),
    )
    cierre_existente = cursor.fetchone()
    if not cierre_existente:
        conn.close()
        flash('Cierre no encontrado.', 'danger')
        return redirect(url_for('cash_closing.cierre_caja'))

    fecha_objetivo = cierre_existente['fecha_operativa'] or str(cierre_existente['fecha'])[:10]
    if request.method == 'POST':
        try:
            apertura = float(request.form.get('monto_apertura', 0))
            ingresos_extra = float(request.form.get('ingresos_extra', 0))
            egresos = float(request.form.get('egresos', 0))
            efectivo_en_caja = float(request.form.get('efectivo_en_caja', 0))
            observaciones = request.form.get('observaciones', '').strip()

            inicio = f'{fecha_objetivo} 00:00:00'
            fin = f'{fecha_objetivo} 23:59:59'
            datos = incluir_ventas_manuales_en_resumen(
                obtener_ventas_aprobadas_para_cierre(inicio, fin),
                inicio,
                fin,
            )
            efectivo_ventas = datos['desglose_pagos'].get('Efectivo', 0.0)
            otros_medios_teoricos = datos['total_ventas'] - efectivo_ventas
            efectivo_teorico = apertura + efectivo_ventas + ingresos_extra - egresos
            diferencia = efectivo_en_caja - efectivo_teorico
            diferencia_total = diferencia
            ganancia = datos['total_ventas'] - datos['costo_total_cierre']

            conn.execute("""
                UPDATE cierres_caja SET 
                    total_ventas=?, efectivo_en_caja=?, diferencia=?,
                    observaciones=?, desglose_pagos=?, diferencia_total=?,
                    monto_apertura=?, ingresos_extra=?, egresos=?,
                    efectivo_teorico=?, otros_medios_teoricos=?,
                    costo_total_cierre=?, ganancia_bruta=?
                WHERE id=?
            """, (
                datos['total_ventas'],
                efectivo_en_caja,
                diferencia,
                observaciones,
                json.dumps(datos['desglose_pagos']),
                diferencia_total,
                apertura,
                ingresos_extra,
                egresos,
                efectivo_teorico,
                otros_medios_teoricos,
                datos['costo_total_cierre'],
                ganancia,
                id
            ))
            conn.commit()
            flash('Cierre actualizado', 'success')
            conn.close()
            return redirect(url_for('cash_closing.cierre_caja', fecha=fecha_objetivo))
        except Exception as e:
            flash(f'Error: {e}', 'danger')
            conn.close()
            return redirect(url_for('cash_closing.editar_cierre_caja', id=id))

    cursor = conn.cursor()
    cursor.execute("SELECT * FROM cierres_caja WHERE id=?", (id,))
    row = cursor.fetchone()
    conn.close()
    if not row: 
        return redirect(url_for('cash_closing.cierre_caja'))

    cierre = dict(row)
    try:
        cierre['desglose_pagos'] = json.loads(cierre['desglose_pagos'])
    except Exception:
        cierre['desglose_pagos'] = {}

    ap, ef, ing, eg = (
        cierre.get('monto_apertura') or 0, 
        cierre.get('efectivo_teorico') or 0, 
        cierre.get('ingresos_extra') or 0, 
        cierre.get('egresos') or 0
    )
    cierre['efectivo_teorico_final'] = ap + ef + ing - eg
    cierre['cierre_total_dia'] = (
        (cierre.get('efectivo_en_caja') or 0) + 
        (cierre.get('otros_medios_teoricos') or 0)
    )

    return render_template('cierre_caja/editar.html', cierre=cierre)

@bp.route('/eliminar_cierre_caja/<int:cierre_id>', methods=['POST'])
@role_required('caja')
def eliminar_cierre_caja(cierre_id):
    try:
        conn = crear_conexion()
        conn.execute("DELETE FROM cierres_caja WHERE id=?", (cierre_id,))
        conn.commit()
        conn.close()
        flash('Cierre eliminado correctamente', 'success')
    except Exception as e:
        flash('Error al eliminar: ' + str(e), 'danger')
    return redirect(url_for('cash_closing.cierre_caja'))

@bp.route('/cierre_caja/imprimir/<int:cierre_id>')
@role_required('caja')
def imprimir_cierre_caja(cierre_id):
    conn = crear_conexion()
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.*, u.nombre 
        FROM cierres_caja c 
        JOIN usuarios u ON c.usuario_id = u.id 
        WHERE c.id = ?
    """, (cierre_id,))
    row = cursor.fetchone()
    conn.close()
    if not row: 
        flash('Cierre no encontrado', 'danger')
        return redirect(url_for('cash_closing.cierre_caja'))

    cierre = dict(row)
    try:
        cierre['desglose_pagos'] = json.loads(cierre['desglose_pagos'])
    except Exception:
        cierre['desglose_pagos'] = {}

    ap, ef, ing, eg = (
        cierre.get('monto_apertura') or 0, 
        cierre.get('efectivo_teorico') or 0, 
        cierre.get('ingresos_extra') or 0, 
        cierre.get('egresos') or 0
    )
    cierre['efectivo_teorico_final'] = ap + ef + ing - eg

    html = render_template('cierre_caja/informe_pdf.html', cierre=cierre)
    pdf = io.BytesIO()
    from xhtml2pdf import pisa

    def resolver_recurso(uri, _):
        prefijos_estaticos = ('/static/', 'static/')
        for prefijo in prefijos_estaticos:
            if uri.startswith(prefijo):
                ruta = os.path.realpath(os.path.join(current_app.static_folder, uri[len(prefijo):]))
                raiz_estatica = os.path.realpath(current_app.static_folder)
                if os.path.commonpath([raiz_estatica, ruta]) == raiz_estatica:
                    return ruta
                break
        return uri

    resultado_pdf = pisa.CreatePDF(html, dest=pdf, encoding='UTF-8', link_callback=resolver_recurso)
    if resultado_pdf.err or not pdf.getvalue():
        current_app.logger.error(
            'No se pudo generar el PDF del cierre %s (errores xhtml2pdf: %s)',
            cierre_id,
            resultado_pdf.err,
        )
        flash('No se pudo generar el PDF del cierre. Inténtalo nuevamente.', 'danger')
        return redirect(url_for('cash_closing.cierre_caja'))

    pdf.seek(0)
    return send_file(
        pdf, 
        as_attachment=True, 
        download_name=f"Cierre_{cierre_id}.pdf", 
        mimetype='application/pdf'
    )


@bp.route('/cierre_caja/detalle/<int:cierre_id>/pdf')
@role_required('caja')
def exportar_detalle_cierre_pdf(cierre_id):
    conn = crear_conexion()
    cierre = conn.execute(
        "SELECT id, fecha, fecha_operativa, total_ventas FROM cierres_caja WHERE id=?",
        (cierre_id,),
    ).fetchone()
    if not cierre:
        conn.close()
        flash('Cierre no encontrado.', 'danger')
        return redirect(url_for('cash_closing.cierre_caja'))

    fecha_operativa = cierre['fecha_operativa'] or str(cierre['fecha'] or '')[:10]
    try:
        fecha_legible = datetime.datetime.strptime(fecha_operativa, '%Y-%m-%d').strftime('%d/%m/%Y')
    except (TypeError, ValueError):
        fecha_legible = fecha_operativa
    cotizaciones = obtener_cotizaciones_del_dia(conn, fecha_operativa)
    conn.close()
    ventas_manuales = obtener_ventas_manuales_caja(fecha_operativa)

    pdf = io.BytesIO()
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_RIGHT
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        from xml.sax.saxutils import escape as xml_escape

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'CashClosingTitle', parent=styles['Title'], fontName='Helvetica-Bold',
            fontSize=16, leading=20, textColor=colors.HexColor('#17365d'), alignment=0,
        )
        meta_style = ParagraphStyle(
            'CashClosingMeta', parent=styles['Normal'], fontName='Helvetica',
            fontSize=9, leading=12, textColor=colors.HexColor('#59636e'),
        )
        header_style = ParagraphStyle(
            'CashClosingHeader', parent=styles['Normal'], fontName='Helvetica-Bold',
            fontSize=8, leading=10, textColor=colors.white, alignment=TA_CENTER,
        )
        cell_style = ParagraphStyle(
            'CashClosingCell', parent=styles['Normal'], fontName='Helvetica',
            fontSize=7.5, leading=9,
        )
        right_style = ParagraphStyle('CashClosingRight', parent=cell_style, alignment=TA_RIGHT)
        center_style = ParagraphStyle('CashClosingCenter', parent=cell_style, alignment=TA_CENTER)
        total_label_style = ParagraphStyle(
            'CashClosingTotalLabel', parent=styles['Normal'], fontName='Helvetica-Bold',
            fontSize=11, leading=14, textColor=colors.white,
        )
        total_amount_style = ParagraphStyle(
            'CashClosingTotalAmount', parent=styles['Normal'], fontName='Helvetica-Bold',
            fontSize=11, leading=14, textColor=colors.white, alignment=TA_RIGHT,
        )

        def safe_text(value):
            return xml_escape(str(value or '')).replace('\n', '<br/>')

        def money(value):
            return f'S/ {float(value or 0):,.2f}'

        def payment_color(medio):
            medio_normalizado = str(medio or '').casefold()
            if 'yape' in medio_normalizado:
                return '#7c3aed'
            if 'efectivo' in medio_normalizado:
                return '#2563eb'
            if 'transfer' in medio_normalizado:
                return '#16a34a'
            return '#334155'

        story = [
            Paragraph(f'REPORTE DIARIO DE CIERRE DE CAJA #{cierre_id}', title_style),
            Spacer(1, 4),
            Paragraph(
                f'Fecha: {safe_text(fecha_legible)} · {len(cotizaciones)} cotización(es) y '
                f'{len(ventas_manuales)} venta(s) manual(es)',
                meta_style,
            ),
            Spacer(1, 12),
        ]
        headers = ['Cotización y cliente', 'Productos vendidos', 'Cobros del día', 'Total cotización', 'Cobrado ese día', 'Estado y vendedor']
        rows = [[Paragraph(label, header_style) for label in headers]]
        for cot in cotizaciones:
            productos = '<br/>'.join(
                f"{safe_text(p.get('nombre'))} x {safe_text(p.get('cantidad'))} — {money(p.get('subtotal'))}"
                for p in cot.get('productos', [])
            ) or 'Sin productos'
            pagos = '<br/>'.join(
                f"<font color='{payment_color(p.get('medio'))}'><b>{safe_text(p.get('medio') or 'No especificado')}</b></font>: "
                f"{money(p.get('monto'))} ({safe_text(p.get('fecha'))})"
                for p in cot.get('pagos_dia', [])
            ) or 'Sin pagos'
            cliente = (
                f"<b>#{safe_text(cot.get('numero'))}</b><br/>{safe_text(cot.get('cliente'))}"
                f"<br/><font color='#68737d'>{safe_text(cot.get('celular'))}</font>"
            )
            estado = (
                f"Estado: {safe_text(cot.get('estado'))}<br/>"
                f"Vendedor: {safe_text(cot.get('creador'))}"
            )
            rows.append([
                Paragraph(cliente, cell_style), Paragraph(productos, cell_style),
                Paragraph(pagos, cell_style), Paragraph(money(cot.get('total')), right_style),
                Paragraph(money(cot.get('total_pagado_dia')), right_style),
                Paragraph(estado, cell_style),
            ])

        for venta in ventas_manuales:
            hora_venta = str(venta.get('fecha') or '').split(' ')[-1][:5]
            pago_manual = (
                f"<font color='{payment_color(venta.get('tipo_pago'))}'><b>"
                f"{safe_text(venta.get('tipo_pago') or 'No especificado')}</b></font>: "
                f"{money(venta.get('monto'))} ({safe_text(hora_venta)})"
            )
            rows.append([
                Paragraph('Venta manual', cell_style),
                Paragraph('Registro manual', cell_style),
                Paragraph(pago_manual, cell_style),
                Paragraph('-', center_style),
                Paragraph(money(venta.get('monto')), right_style),
                Paragraph('Venta manual', cell_style),
            ])

        if not cotizaciones and not ventas_manuales:
            rows.append([Paragraph('No hubo cotizaciones cobradas durante este día.', center_style)] + [''] * 5)

        total_cobrado_dia = (
            sum(float(cot.get('total_pagado_dia') or 0) for cot in cotizaciones)
            + sum(float(venta.get('monto') or 0) for venta in ventas_manuales)
        )
        table = Table(rows, colWidths=[105, 175, 175, 90, 90, 95], repeatRows=1, hAlign='LEFT')
        table_commands = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17365d')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('GRID', (0, 0), (-1, -1), 0.45, colors.HexColor('#cbd5e1')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#edf5fb')]),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
            ('TOPPADDING', (0, 0), (-1, -1), 7),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ]
        if not cotizaciones and not ventas_manuales:
            table_commands.append(('SPAN', (0, 1), (-1, 1)))
        table.setStyle(TableStyle(table_commands))
        total_table = Table(
            [[
                Paragraph('TOTAL DE VENTA DIARIA', total_label_style),
                Paragraph(money(total_cobrado_dia), total_amount_style),
            ]],
            colWidths=[535, 195],
            hAlign='LEFT',
        )
        total_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (0, 0), colors.HexColor('#17365d')),
            ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#087e8b')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('RIGHTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
        ]))
        doc = SimpleDocTemplate(
            pdf, pagesize=landscape(A4), rightMargin=24, leftMargin=24,
            topMargin=24, bottomMargin=24, title=f'Detalle Cierre {cierre_id}',
        )
        doc.build(story + [table, Spacer(1, 12), total_table])
    except Exception:
        current_app.logger.exception('Error generando el PDF de detalle del cierre %s', cierre_id)
        return current_app.response_class('No se pudo generar el PDF del detalle.', status=500, mimetype='text/plain')

    pdf.seek(0)
    return send_file(
        pdf,
        as_attachment=True,
        download_name=f'Detalle_Cierre_{cierre_id}.pdf',
        mimetype='application/pdf',
    )
