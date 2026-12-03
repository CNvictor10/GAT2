"""Rutas de inventory."""

from flask import Blueprint, current_app, flash, make_response, redirect, render_template, request, send_file, url_for
import io
import os
import uuid

from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from werkzeug.utils import secure_filename

from database import sincronizar_inventario_desde_excel
from database.inventory import (
    buscar_productos_bd,
    get_productos_bajo_stock_bd,
    obtener_inventario_desde_bd,
    obtener_producto_por_id_bd,
)
from backend.localization import idioma_de_solicitud
from backend.routes.auth import role_required
from backend.services.inventory import actualizar_producto, crear_producto, eliminar_producto
# Blueprint registration is centralized in backend.routes.


def guardar_imagen_producto(archivo):
    """Guarda únicamente imágenes raster permitidas y devuelve su ruta estática."""
    if not archivo or not archivo.filename:
        return ''
    extension = os.path.splitext(secure_filename(archivo.filename))[1].lower()
    firmas = {
        '.jpg': lambda data: data.startswith(b'\xff\xd8\xff'),
        '.jpeg': lambda data: data.startswith(b'\xff\xd8\xff'),
        '.png': lambda data: data.startswith(b'\x89PNG\r\n\x1a\n'),
        '.webp': lambda data: len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP',
    }
    archivo.stream.seek(0)
    firma = archivo.stream.read(16)
    archivo.stream.seek(0)
    if extension not in firmas or not firmas[extension](firma):
        raise ValueError('La imagen debe ser JPG, PNG o WEBP válida.')
    directorio = current_app.config['PRODUCT_UPLOAD_FOLDER']
    os.makedirs(directorio, exist_ok=True)
    nombre = f"{uuid.uuid4().hex}{extension}"
    archivo.save(os.path.join(directorio, nombre))
    return f"uploads/products/{nombre}"


def eliminar_imagen_producto(ruta):
    if not ruta or not ruta.startswith('uploads/products/'):
        return
    directorio = os.path.realpath(current_app.config['PRODUCT_UPLOAD_FOLDER'])
    archivo = os.path.realpath(os.path.join(current_app.config['PRODUCT_UPLOAD_FOLDER'], os.path.basename(ruta)))
    if os.path.commonpath([directorio, archivo]) == directorio and os.path.isfile(archivo):
        os.remove(archivo)


bp = Blueprint('inventory', __name__)

@bp.route('/inventario/importar-excel', methods=['POST'])
@role_required('inventario')
def importar_inventario_excel():
    archivo = request.files.get('archivo_excel')
    nombre_archivo = (archivo.filename or '').strip() if archivo else ''
    if not archivo or not nombre_archivo:
        flash('Selecciona un archivo Excel .xlsx.', 'warning')
        return redirect(url_for('inventory.listar_inventario'))
    if not nombre_archivo.lower().endswith('.xlsx'):
        flash('El archivo debe tener formato .xlsx.', 'danger')
        return redirect(url_for('inventory.listar_inventario'))

    resultado = sincronizar_inventario_desde_excel(archivo)
    flash(
        resultado.get('message', 'No se pudo importar el Excel.'),
        'success' if resultado.get('success') else 'danger',
    )
    return redirect(url_for('inventory.listar_inventario'))

@bp.route('/inventario')
@role_required('inventario')
def listar_inventario():
    search = request.args.get('search_query', '').strip()
    
    if search:
        productos = buscar_productos_bd(search)
    else:
        productos = obtener_inventario_desde_bd()
    
    bajos = get_productos_bajo_stock_bd()
    
    return render_template('inventario/listar.html', 
                         inventario=productos, 
                         alertas_stock=len(bajos),
                         productos_bajo_stock=bajos, 
                         search_query=search)

@bp.route('/inventario/agregar', methods=['GET', 'POST'])
@role_required('inventario')
def agregar_inventario():
    if request.method == 'POST':
        try:
            imagen = guardar_imagen_producto(request.files.get('imagen'))
            precio_unitario = float(request.form.get('precio_unitario') or request.form.get('precio_unidad_nuevo') or 0)
            unidades_por_caja = int(request.form.get('unidades_por_caja') or 1)
            if unidades_por_caja < 1:
                raise ValueError('Las unidades por caja o empaque deben ser al menos 1.')
            crear_producto({
                'nombre': request.form['nombre'],
                'nombre_en': request.form.get('nombre_en', ''),
                'nombre_zh': request.form.get('nombre_zh', ''),
                'descripcion': request.form['descripcion'],
                'cantidad': int(request.form['cantidad']),
                'precio_unitario': precio_unitario,
                'unidades_por_caja': unidades_por_caja,
                'umbral_stock': int(request.form['umbral_stock']),
                'imagen': imagen,
            })
            flash('Producto agregado correctamente', 'success')
            return redirect(url_for('inventory.listar_inventario'))
            
        except Exception as e:
            flash(f'Error: {e}', 'danger')
    
    return render_template('inventario/agregar.html')

@bp.route('/inventario/editar/<int:id>', methods=['GET', 'POST'])
@role_required('inventario')
def editar_inventario(id):
    producto = obtener_producto_por_id_bd(id)
    
    if not producto:
        flash('Producto no encontrado', 'danger')
        return redirect(url_for('inventory.listar_inventario'))
    
    if request.method == 'POST':
        try:
            imagen_actual = producto.get('imagen', '')
            archivo_imagen = request.files.get('imagen')
            precio_unitario = float(request.form.get('precio_unitario') or request.form.get('precio_unidad_nuevo') or 0)
            unidades_por_caja = int(request.form.get('unidades_por_caja') or 1)
            if unidades_por_caja < 1:
                raise ValueError('Las unidades por caja o empaque deben ser al menos 1.')
            nueva_imagen = guardar_imagen_producto(archivo_imagen) if archivo_imagen and archivo_imagen.filename else imagen_actual
            if request.form.get('quitar_imagen') == '1':
                nueva_imagen = ''
            actualizar_producto(id, {
                'nombre': request.form['nombre'],
                'descripcion': request.form['descripcion'],
                'cantidad': int(request.form['cantidad']),
                'precio_unitario': precio_unitario,
                'unidades_por_caja': unidades_por_caja,
                'umbral_stock': int(request.form['umbral_stock']),
                # El costo es interno y este formulario no lo modifica.
                'costo_adquisicion': float(producto.get('costo_adquisicion', 0)),
                'imagen': nueva_imagen,
            })
            if nueva_imagen != imagen_actual:
                eliminar_imagen_producto(imagen_actual)
            flash('Producto actualizado correctamente', 'success')
            return redirect(url_for('inventory.listar_inventario'))
            
        except Exception as e:
            flash(f'Error: {e}', 'danger')
    
    return render_template('inventario/editar.html', producto=producto)

@bp.route('/inventario/eliminar/<int:id>', methods=['POST'])
@role_required('inventario')
def eliminar_inventario(id):
    try:
        producto = obtener_producto_por_id_bd(id)
        eliminar_producto(id)
        if producto:
            eliminar_imagen_producto(producto.get('imagen', ''))
        flash('Producto eliminado correctamente', 'success')
    except Exception as e:
        flash(f'Error al eliminar: {e}', 'danger')
    
    return redirect(url_for('inventory.listar_inventario'))

@bp.route('/inventario/exportar_excel')
@role_required('inventario')
def exportar_inventario_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.page import PageMargins

    search = request.args.get('search_query', '').strip()
    productos = buscar_productos_bd(search) if search else obtener_inventario_desde_bd()
    idioma = idioma_de_solicitud()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Conteo de inventario'
    sheet.sheet_view.showGridLines = False

    headers = [
        'Producto', 'Código', 'Stock disponible', 'Precio por unidad', 'Mínimo',
        'Conteo físico', 'Diferencia', 'Observaciones',
    ]
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    title = sheet.cell(row=1, column=1, value='CONTEO FÍSICO DE INVENTARIO')
    title.font = Font(name='Arial', size=16, bold=True, color='FFFFFF')
    title.fill = PatternFill('solid', fgColor='1F4E79')
    title.alignment = Alignment(horizontal='left', vertical='center')
    sheet.row_dimensions[1].height = 30

    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
    subtitle = sheet.cell(
        row=2,
        column=1,
        value=f'Listado de productos para conteo manual · Total: {len(productos)}',
    )
    subtitle.font = Font(name='Arial', size=10, italic=True, color='526579')
    subtitle.alignment = Alignment(vertical='center')
    sheet.row_dimensions[2].height = 22

    header_row = 4
    thin_gray = Side(style='thin', color='D8E0E8')
    for column, header in enumerate(headers, 1):
        cell = sheet.cell(row=header_row, column=column, value=header)
        cell.font = Font(name='Arial', size=10, bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='355C7D')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = Border(bottom=Side(style='medium', color='1F4E79'))
    sheet.row_dimensions[header_row].height = 30

    for row_number, producto in enumerate(productos, header_row + 1):
        if idioma == 'en' and producto['nombre_en']:
            nombre = producto['nombre_en']
        elif idioma == 'zh' and producto['nombre_zh']:
            nombre = producto['nombre_zh']
        else:
            nombre = producto['nombre']

        values = [
            nombre,
            f"#{producto['id']}",
            producto['cantidad'],
            producto['precio_unitario'],
            producto['umbral_stock'],
            None,
            f'=IF(F{row_number}="","",F{row_number}-C{row_number})',
            None,
        ]
        for column, value in enumerate(values, 1):
            cell = sheet.cell(row=row_number, column=column, value=value)
            cell.font = Font(name='Arial', size=10, color='172B43')
            cell.alignment = Alignment(
                horizontal='left' if column in (1, 8) else 'center',
                vertical='center',
                wrap_text=column in (1, 8),
            )
            cell.border = Border(bottom=thin_gray)
            if column in (6, 8):
                cell.fill = PatternFill('solid', fgColor='FFF8E7')
            if column == 4:
                cell.number_format = '"S/ " #,##0.00'
            elif column in (3, 5, 6, 7):
                cell.number_format = '#,##0.##;[Red]-#,##0.##'
        sheet.row_dimensions[row_number].height = 27

    widths = {'A': 42, 'B': 12, 'C': 19, 'D': 20, 'E': 13, 'F': 17, 'G': 14, 'H': 30}
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width

    last_row = header_row + len(productos)
    sheet.freeze_panes = 'A5'
    sheet.auto_filter.ref = f'A{header_row}:H{max(header_row, last_row)}'
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.page_margins = PageMargins(left=0.25, right=0.25, top=0.5, bottom=0.5, header=0.2, footer=0.2)
    sheet.print_title_rows = f'1:{header_row}'
    sheet.print_area = f'A1:H{max(header_row, last_row)}'
    sheet.oddFooter.center.text = 'Página &[Page] de &[Pages]'

    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    return send_file(
        buffer,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='Conteo_inventario.xlsx',
    )

@bp.route('/inventario/exportar_pdf')
@role_required('inventario')
def exportar_inventario_pdf():
    productos = obtener_inventario_desde_bd()
    
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    story = [Paragraph("<b>Reporte Inventario</b>", styles['Heading1']), Spacer(1, 12)]
    
    t_data = [['ID', 'Nombre', 'Desc', 'Cant', 'Precio', 'Min']]
    for p in productos:
        t_data.append([str(p['id']), p['nombre'], p['descripcion'][:50] if p['descripcion'] else '', 
                      str(p['cantidad']), f"{p['precio_unitario']:.2f}", str(p['umbral_stock'])])
    
    table = Table(t_data)
    table.setStyle(TableStyle([('GRID', (0, 0), (-1, -1), 1, colors.black)]))
    story.append(table)
    doc.build(story)
    buffer.seek(0)
    
    return make_response(buffer.getvalue(), 200, {
        'Content-Type': 'application/pdf', 
        'Content-Disposition': 'attachment; filename=inventario.pdf'
    })

# =============================================================================
# RUTAS: COTIZACIONES (COMPLETAS)
# =============================================================================
