"""Registro de Blueprints HTTP agrupados por funcionalidad."""


def register_routes(app):
    """Import and register every route group on the configured Flask app."""
    from backend.routes import (
        auth,
        admin,
        cash_closing,
        dashboard,
        importations,
        inventory,
        quotes,
    )

    for module in (auth, admin, dashboard, inventory, importations, quotes, cash_closing):
        app.register_blueprint(module.bp)
