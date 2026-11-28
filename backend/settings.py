"""Centralized filesystem paths for local, staging, and production deployments."""

import os

try:
    from dotenv import load_dotenv
except ImportError:  # Preserve startup for older local virtual environments.
    load_dotenv = None


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if load_dotenv is not None:
    load_dotenv(os.path.join(PROJECT_ROOT, '.env'))


def _project_path(value):
    """Resolve relative environment paths from the project root, not the shell cwd."""
    if not value:
        return None
    if os.path.isabs(value):
        return os.path.normpath(value)
    return os.path.normpath(os.path.join(PROJECT_ROOT, value))


DATA_DIR = _project_path(os.environ.get('GAT_DATA_DIR'))

DATABASE_PATH = (
    _project_path(os.environ.get('GAT_DATABASE_PATH'))
    or (os.path.join(DATA_DIR, 'gat.sqlite3') if DATA_DIR else None)
    or os.path.join(PROJECT_ROOT, 'database', 'donglai.db')
)

PRODUCT_UPLOAD_FOLDER = (
    _project_path(os.environ.get('GAT_UPLOADS_DIR'))
    or (os.path.join(DATA_DIR, 'uploads', 'products') if DATA_DIR else None)
    or os.path.join(PROJECT_ROOT, 'frontend', 'static', 'uploads', 'products')
)

EXCEL_PATH = (
    _project_path(os.environ.get('GAT_EXCEL_PATH'))
    or os.path.join(PROJECT_ROOT, 'PRODUCTOS.xlsx')
)
