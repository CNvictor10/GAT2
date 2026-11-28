"""Rutas de dashboard."""

from flask import Blueprint, current_app, jsonify, render_template
import flask_login

from backend.services.dashboard import obtener_datos_dashboard
# Blueprint registration is centralized in backend.routes.

bp = Blueprint('dashboard', __name__)

@bp.route('/inicio')
@flask_login.login_required
def menu_inicio():
    return render_template('inicio.html')

# =============================================================================
# API: DATOS DEL DASHBOARD (USANDO BD)
# =============================================================================

@bp.route('/api/dashboard_data')
@flask_login.login_required
def api_dashboard_data():
    try:
        return jsonify({'success': True, 'data': obtener_datos_dashboard()})
    except Exception as error:
        current_app.logger.exception('No se pudieron obtener los datos del panel.')
        return jsonify({'success': False, 'error': str(error)}), 500

# =============================================================================
# RUTAS: INVENTARIO (USANDO BASE DE DATOS)
# =============================================================================
