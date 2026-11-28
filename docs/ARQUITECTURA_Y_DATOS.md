# Arquitectura y gestión de datos de GAT

## Cómo arranca

`app.py` en la raíz conserva el comando histórico `python app.py` y delega en
`backend.app`. Este último crea la instancia Flask, conecta configuración,
seguridad y funciones compartidas, e importa los módulos de `backend/routes/`.
Esos módulos definen Blueprints y registran las rutas por área mediante
`@bp.route`; `backend/routes/__init__.py` los monta en la app. No existe un
`app.py` dentro de `backend/routes/`. Los nombres internos de endpoint ahora
incluyen su módulo (`inventory.listar_inventario`), pero las URL HTTP se
mantienen iguales.

```mermaid
flowchart TD
    A["python app.py"] --> B["app.py: lanzador compatible"]
    B --> C["backend.app: aplicación Flask"]
    C --> R["backend/routes: vistas HTTP"]
    R --> D["database: consultas y esquema"]
    C --> F["frontend: plantillas y recursos estáticos"]
    D --> DB["SQLite local o PostgreSQL configurado"]
    R --> U["almacenamiento persistente de imágenes"]
```

La capa `database/` queda dividida en `connection.py` (conexiones y motor),
`schema.py` (creación y evolución del esquema), `inventory.py` (consultas de
catálogo) y `operations.py` (operaciones transaccionales). `database/__init__.py`
conserva los nombres públicos para no romper los imports existentes. La
selección de idioma vive en `backend/localization.py`.

Los casos de uso van en `backend/services/`; el panel delega allí la consulta
de sus indicadores y el inventario sus altas, ediciones y bajas. Las vistas
HTTP gestionan autenticación, formularios y respuestas.

`database.py` y `crear_admin.py` siguen como lanzadores históricos. `backend.app.create_app()` construye Flask, configura extensiones y monta los Blueprints. El objeto `app` predeterminado conserva compatibilidad con `python app.py` y servidores WSGI. Las rutas ya no importan desde `backend.app`; usan dependencias de Flask, `current_app` y los módulos de datos directamente. El siguiente paso es extraer las consultas y reglas que aún viven dentro de las vistas.

## Qué datos existen

| Dato | Ubicación actual | Uso |
| --- | --- | --- |
| Base SQLite activa | `database/donglai.db` | Fuente operativa predeterminada |
| Bases históricas | `data/archive/` | Copias preservadas, no activas |
| Fotos de productos | `frontend/static/uploads/products/` | Referencias guardadas en inventario |
| Excel de catálogo | `PRODUCTOS.xlsx` | Importación/exportación; no es la base principal |

La carpeta `data/archive/` se conserva como archivo. No se debe apuntar la app a
una copia histórica ni editar esas bases directamente.

## Separar desarrollo, preproducción y producción

Las rutas se configuran en `backend/settings.py`. Si no se establece nada,
GAT conserva las ubicaciones actuales. Si se define `GAT_DATA_DIR`, SQLite usa
`<GAT_DATA_DIR>/gat.sqlite3` y las imágenes se guardan en
`<GAT_DATA_DIR>/uploads/products/`. `GAT_DATABASE_PATH` y `GAT_UPLOADS_DIR`
permiten configurar esas ubicaciones por separado. `GAT_EXCEL_PATH` selecciona
el Excel de importación. Las rutas relativas se resuelven desde la raíz del
proyecto.

Para preparar una copia de preproducción en PowerShell, con la aplicación
detenida:

```powershell
python -m database.prepare_staging --destination data/staging
$env:GAT_DATA_DIR = (Resolve-Path .\data\staging).Path
python app.py
```

El preparador verifica la integridad de la base, usa la API de respaldo de
SQLite, copia las imágenes y se detiene si el destino ya existe para evitar
sobrescribir datos. Al iniciar con `GAT_DATA_DIR`, la app leerá y escribirá solo la base y
las fotos de `data/staging/`. No ejecutes `python database.py` antes de copiar
la base: la inicialización puede crear una base nueva y cargar productos desde
el Excel si encuentra el inventario vacío.

Para volver a la configuración habitual, cierra esa terminal o ejecuta
`Remove-Item Env:GAT_DATA_DIR`. Mantén `GAT_SECRET_KEY`, `GAT_DATABASE_URL` y
cualquier contraseña fuera de Git. En producción, monta el directorio de datos
como almacenamiento persistente y respáldalo junto con las fotos. La base de
datos y el almacenamiento de fotos deben respaldarse de forma coordinada.

## Pendientes antes de producción

- Mover las consultas y reglas de negocio que aún viven dentro de las vistas.
- Usar migraciones de esquema versionadas en lugar de alterar tablas durante
  importaciones de módulos.
- Confirmar servidor WSGI, HTTPS, secretos, cookies seguras, copias automáticas
  y restauración probada en el entorno objetivo.
- Auditar los archivos ya versionados: actualmente hay fotos de productos
  rastreadas en Git. No se quitaron porque pueden formar parte del catálogo.
- Actualizar el informe de seguridad cuando cada hallazgo se verifique contra
  la versión desplegada; el informe estático previo puede quedar desactualizado.
