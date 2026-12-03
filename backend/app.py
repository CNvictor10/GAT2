"""Flask application factory and compatible development entry point."""

import datetime
import os
import secrets

from flask import Flask, current_app, jsonify, make_response, request, send_from_directory, session

from backend.extensions import login_manager
from backend.localization import idioma_de_solicitud, locale_de_solicitud, t
from backend.settings import PRODUCT_UPLOAD_FOLDER, PROJECT_ROOT
from database import (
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
    obtener_inventario_desde_bd,
)


APP_ENV = os.environ.get('GAT_ENV', 'development').strip().lower()
CONFIGURED_SECRET_KEY = os.environ.get('GAT_SECRET_KEY') or os.environ.get('SECRET_KEY')
USE_WAITRESS = os.environ.get('GAT_USE_WAITRESS', '').strip().lower() in {'1', 'true', 'yes', 'si'}


def obtener_csrf_token():
    token = session.get('_csrf_token')
    if not token:
        token = secrets.token_urlsafe(32)
        session['_csrf_token'] = token
    return token


def product_media(filename):
    """Serve product images from persistent storage outside the app if configured."""
    return send_from_directory(current_app.config['PRODUCT_UPLOAD_FOLDER'], filename)


def proteger_csrf():
    if request.method not in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return None
    if request.endpoint == 'static':
        return None

    token_sesion = session.get('_csrf_token')
    token_solicitud = request.form.get('_csrf_token') or request.headers.get('X-CSRFToken')
    if not token_sesion or not token_solicitud or not secrets.compare_digest(token_sesion, token_solicitud):
        return make_response(jsonify({'error': 'Solicitud rechazada: token CSRF inválido.'}), 403)

    host = request.host.split(':', 1)[0].lower()
    origen = request.headers.get('Origin')
    referer = request.headers.get('Referer')
    if origen:
        origen_host = origen.lower().split('://', 1)[-1].split('/', 1)[0].split(':', 1)[0]
        if origen_host != host:
            return make_response(jsonify({'error': 'Solicitud rechazada: origen no permitido.'}), 403)
    elif referer:
        referer_host = referer.lower().split('://', 1)[-1].split('/', 1)[0].split(':', 1)[0]
        if referer_host != host:
            return make_response(jsonify({'error': 'Solicitud rechazada: origen no permitido.'}), 403)
    return None


def formato_dinero(valor):
    try:
        return f"{float(valor or 0):,.2f}"
    except (TypeError, ValueError):
        return '0.00'


def inject_globals():
    return {
        't': t,
        'idioma_actual': idioma_de_solicitud(),
        'locale_actual': locale_de_solicitud(),
        'datetime': datetime.datetime,
    }


def _validate_production_configuration(secret_key):
    if APP_ENV != 'production':
        return
    if not secret_key:
        raise RuntimeError('Configura GAT_SECRET_KEY antes de iniciar GAT en producción.')
    if not USE_WAITRESS:
        raise RuntimeError('En producción configura GAT_USE_WAITRESS=1 y usa un proxy HTTPS.')


def _prepare_database_schema():
    """Apply the existing idempotent compatibility updates before serving requests."""
    asegurar_columna_unidades_por_caja()
    asegurar_columna_unidad_cotizacion()
    asegurar_columna_unidades_detalle_cotizacion()
    asegurar_columna_imagen_producto()
    asegurar_columna_dni_usuarios()
    asegurar_columnas_administracion_usuarios()
    asegurar_columnas_razon_social_cotizaciones()
    asegurar_columnas_folios_y_cierres()
    asegurar_tablas_cierre_caja()
    asegurar_tabla_importaciones()


def create_app(config=None):
    """Create a configured Flask app and register its route Blueprints."""
    app = Flask(
        __name__,
        root_path=PROJECT_ROOT,
        template_folder=os.path.join(PROJECT_ROOT, 'frontend', 'templates'),
        static_folder=os.path.join(PROJECT_ROOT, 'frontend', 'static'),
    )
    overrides = config or {}
    app.config.update(overrides)
    app.config['TEMPLATES_AUTO_RELOAD'] = overrides.get('TEMPLATES_AUTO_RELOAD', True)
    app.config['MAX_CONTENT_LENGTH'] = overrides.get('MAX_CONTENT_LENGTH', 15 * 1024 * 1024)
    app.config['PRODUCT_UPLOAD_FOLDER'] = overrides.get('PRODUCT_UPLOAD_FOLDER', PRODUCT_UPLOAD_FOLDER)
    app.config['ADMIN_PRINCIPAL_ID'] = overrides.get(
        'ADMIN_PRINCIPAL_ID', int(os.environ.get('GAT_ADMIN_USER_ID', '1'))
    )

    configured_secret = app.config.get('SECRET_KEY') or CONFIGURED_SECRET_KEY
    _validate_production_configuration(configured_secret)
    app.config['SECRET_KEY'] = configured_secret or os.urandom(32)
    app.config['SESSION_COOKIE_HTTPONLY'] = overrides.get('SESSION_COOKIE_HTTPONLY', True)
    app.config['SESSION_COOKIE_SAMESITE'] = overrides.get(
        'SESSION_COOKIE_SAMESITE', os.environ.get('GAT_SESSION_SAMESITE', 'Lax')
    )
    app.config['SESSION_COOKIE_SECURE'] = (
        APP_ENV == 'production'
        or app.config.get('SESSION_COOKIE_SECURE', False)
        or os.environ.get('GAT_COOKIE_SECURE', '').strip().lower() in {'1', 'true', 'yes', 'si'}
    )
    app.jinja_env.globals['admin_principal_id'] = app.config['ADMIN_PRINCIPAL_ID']
    app.jinja_env.globals['csrf_token'] = obtener_csrf_token
    app.jinja_env.filters['dinero'] = formato_dinero
    app.add_url_rule('/media/products/<path:filename>', 'product_media', product_media)
    app.before_request(proteger_csrf)
    app.context_processor(inject_globals)

    _prepare_database_schema()
    login_manager.login_view = 'auth.login'
    login_manager.init_app(app)

    from backend.routes import register_routes

    register_routes(app)
    if not configured_secret:
        app.logger.warning('GAT_SECRET_KEY no está configurada; las sesiones se cerrarán al reiniciar la app.')
    return app


app = create_app()


def iniciar(app_instance=None):
    app_instance = app_instance or app
    from backend.cash_closing_scheduler import iniciar_scheduler_cierre_caja

    iniciar_scheduler_cierre_caja(app_instance)
    print('Iniciando aplicación...')

    try:
        productos = obtener_inventario_desde_bd()
        print(f'Productos en inventario: {len(productos)}')
        if len(productos) == 0:
            print('Advertencia: la base de datos está vacía. Ejecuta python database.py primero.')
    except Exception as error:
        print(f'Error: {error}')
        print('Advertencia: la base de datos no existe o está corrupta.')
        print('Ejecuta: python database.py para crearla')

    debug = os.environ.get('GAT_DEBUG', '').strip().lower() in {'1', 'true', 'yes', 'si'}
    host = os.environ.get('GAT_HOST', '0.0.0.0')
    port = int(os.environ.get('GAT_PORT', '5000'))
    if USE_WAITRESS:
        try:
            from waitress import serve
        except ImportError as error:
            raise RuntimeError(
                'GAT_USE_WAITRESS está activo, pero Waitress no está instalado. '
                'Instala las dependencias de requirements.txt.'
            ) from error
        serve(app_instance, host=host, port=port)
    else:
        if host != '127.0.0.1':
            app_instance.logger.warning(
                'Servidor Flask de desarrollo expuesto. Para producción use GAT_USE_WAITRESS=1 '
                'y un proxy HTTPS.'
            )
        app_instance.run(debug=debug, host=host, port=port)


if __name__ == '__main__':
    iniciar()
