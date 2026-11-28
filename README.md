# GAT

Aplicación web local para gestionar inventario, cotizaciones y cierres de caja. Está construida con Flask y plantillas Jinja. Los datos se guardan en una base relacional centralizada: SQLite por defecto, con opción de PostgreSQL. Excel solo se usa para importar o exportar productos.

## Ejecutar en Windows

En VS Code, abre directamente la carpeta `GAT` que contiene `backend/`, `frontend/`, `database/` y `.vscode/`. Así se usa una sola carpeta de proyecto y el entorno correcto. En la terminal integrada ejecuta:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python database.py
python crear_admin.py
$env:GAT_SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
python app.py
```

En la primera configuración, `crear_admin.py` permite crear una cuenta administradora o promover tu usuario existente con su DNI y asignarle una contraseña. No hay contraseñas predeterminadas. Abre `http://127.0.0.1:5000`. La clave de sesión generada se conserva solo en esa ventana de PowerShell; para mantener las sesiones entre reinicios, configura `GAT_SECRET_KEY` de forma permanente.

## Configuración

La aplicación acepta estas variables de entorno; ninguna es obligatoria para el uso local:

| Variable | Uso | Valor predeterminado |
| --- | --- | --- |
| `GAT_SECRET_KEY` | Firma segura de las sesiones | Clave aleatoria por ejecución |
| `GAT_DATABASE_PATH` | Ruta del archivo SQLite | `database/donglai.db` |
| `GAT_DATABASE_URL` | Conexión a PostgreSQL; si se configura, tiene prioridad sobre SQLite | Sin configurar (SQLite) |
| `GAT_EXCEL_PATH` | Ruta del Excel de productos | `PRODUCTOS.xlsx` junto al código (o `PRODUCTS.xlsx`) |
| `GAT_HOST` | Interfaz de red | `0.0.0.0` (permite acceso en la red local) |
| `GAT_PORT` | Puerto HTTP | `5000` |
| `GAT_DEBUG` | Activa el depurador local (`1`, `true`, `yes` o `si`) | Desactivado |

Respalda `database/donglai.db` y el Excel antes de moverlos o reemplazarlos. La carpeta `dist` y los ejecutables compilados son salidas de distribución; el código fuente es la versión editable.

## Cómo está organizado el código

- `app.py`, `database.py` y `crear_admin.py`: lanzadores de compatibilidad para conservar los comandos existentes.
- `backend/`: servidor Flask, rutas, autenticación, idiomas, importación de Excel y utilidades de administración.
- `database/`: esquema, acceso a SQLite/PostgreSQL y migrador; `donglai.db` sigue siendo el origen activo hasta completar la migración. Los archivos `.db` locales están excluidos de Git.
- `frontend/templates/` y `frontend/static/`: páginas HTML, estilos, imágenes y archivos estáticos subidos.
- `data/archive/`: bases originales preservadas antes de consolidar los datos. No se usan al ejecutar la aplicación.
- `data/archive/donglai_dist_backup.db`: origen con el historial de cotizaciones y cierres.
- `data/archive/donglai_parent_source.db`: origen con el inventario de la carpeta contenedora.
- `data/archive/donglai_project_before_merge.db`: copia de la base activa anterior a la consolidación.
- `app.spec`: configuración de PyInstaller para generar la aplicación de escritorio.
- `backend/excel_handler.py`: lectura del catálogo Excel. `Cant/Caja` se guarda en `unidades_por_caja`; el stock se toma de `Stock Inicial`, `Stock`, `Existencias` o `Cantidad Inicial` si una de esas columnas existe. Si falta, conserva el stock actual y asigna cero a productos nuevos.
- `backend/crear_admin.py`: configuración local y segura del administrador inicial; también permite recuperar el acceso del administrador desde la terminal del equipo.
- `database/migrate_to_postgresql.py`: copia los datos SQLite a una base PostgreSQL vacía, conserva los IDs y valida los conteos y referencias sin modificar el origen.
- Desde Inventario se puede descargar el listado visible como Excel para conteo físico; conserva la búsqueda y agrega columnas para conteo, diferencia y observaciones.
- Las cotizaciones usan un folio correlativo mensual (`AAAAMM-XXXX`); la secuencia vuelve a `0001` al cambiar de mes. La lista y el detalle muestran ese folio, y permite buscarlo sin cambiar el ID interno.
- El módulo **Control de importaciones**, disponible para el administrador, organiza los registros del Excel `oficial.xlsx`; permite consultar, filtrar, agregar y editar importaciones, y descargar el listado filtrado en Excel.
- Las cotizaciones se abren como PDF en el navegador para imprimir; el archivo usa el nombre del cliente. El PDF muestra el vendedor junto al total, con datos y medios de pago legibles.
- Al crear cuentas de trabajadores desde Administración se solicita también su número de celular.

Las URL y los comandos actuales se conservan; los lanzadores de la raíz reenvían al código organizado por capas. La app conserva el esquema relacional existente al cambiar de motor; la migración PostgreSQL no modifica ni elimina el archivo SQLite de origen.

La base activa reúne el inventario y el historial encontrados en los archivos originales. Para trabajar, abre únicamente esta carpeta del proyecto en VS Code y usa su `.venv`; evita abrir la carpeta contenedora que está un nivel arriba.

## Usar PostgreSQL local

SQLite sigue siendo la opción predeterminada. Para usar PostgreSQL, instala PostgreSQL para Windows y crea una base vacía (por ejemplo, `gat`) y un usuario propio para la aplicación. No uses la cuenta de superusuario de PostgreSQL para ejecutar GAT.

En VS Code se recomienda la extensión **PostgreSQL** de Microsoft; la carpeta `.vscode` la sugiere automáticamente. Conecta la extensión a tu instancia local para ejecutar consultas y revisar las tablas. La app y la extensión usan la misma base, pero el trabajo operativo habitual debe realizarse desde las pantallas de la app para respetar sus validaciones.

Antes de iniciar la app con la nueva base, activa el entorno virtual y configura `GAT_DATABASE_URL` en la terminal de PowerShell sin guardar la contraseña en el repositorio. La URL tiene este formato:

```text
postgresql://USUARIO:CONTRASENA@localhost:5432/gat
```

Si la contraseña contiene caracteres especiales, codifícalos para URL. Mantén esa URL fuera del código, los archivos versionados y capturas que compartas.

Luego ejecuta la migración:

```powershell
python -m database.migrate_to_postgresql
```

El comando crea/verifica el esquema PostgreSQL, exige que las tablas de destino estén vacías, copia los registros y conserva la base SQLite intacta. Si ya hay registros en PostgreSQL o falla la verificación, se detiene y revierte la copia. Haz una copia de seguridad antes de migrar; no arranques la app contra PostgreSQL antes de completar la migración, porque una base vacía puede importar productos desde Excel.

Después de verificar los conteos, inicia la app con `python app.py` en la misma terminal que tiene configurada `GAT_DATABASE_URL`. Para volver a SQLite, cierra la app y elimina esa variable de entorno de la terminal.

## Administración de cuentas

El menú **Administrar usuarios** solo aparece para administradores. Para habilitar tu cuenta principal, ejecuta `python crear_admin.py` en la terminal de VS Code; ingresa tu DNI y elige una contraseña. En ese alta inicial, la cuenta indicada queda como única administradora y las cuentas admin antiguas pasan a trabajador. Luego puedes dar de alta a cada trabajador desde el panel. El registro público está deshabilitado para impedir que alguien se asigne permisos por su cuenta.

Roles disponibles: **Inventario / almacén**, **Ventas / cotizaciones**, **Caja / cierres**, **Trabajador general** (sin área hasta que se le asigne) y **Administrador** (acceso total). Los trabajadores inician directamente en su área. Las cuentas nuevas reciben una contraseña temporal que deben cambiar en el primer ingreso. Un administrador puede otorgar acceso de administrador a otra persona desde el panel.

Para trabajar con más de una empresa emisora, entra en **Razones sociales** desde el menú de administración y registra cada nombre legal, RUC y datos de contacto o pago. Al crear o editar una cotización se elige la empresa emisora; esos datos se guardan como una copia en la cotización y aparecen en el detalle y el PDF. Las cotizaciones anteriores quedan marcadas sin asignar y el inventario continúa compartido entre las empresas.

En el panel también se pueden eliminar cuentas que no tengan cotizaciones ni cierres asociados. Para conservar el historial, una cuenta con operaciones vinculadas solo puede desactivarse.

## Preferencias del navegador

La aplicación no guarda un idioma elegido en su propio menú. Usa el idioma preferido que envía el navegador para mostrar la traducción disponible (español, inglés o chino); si no hay coincidencia, usa español. El tema claro u oscuro sigue la preferencia de apariencia del sistema operativo y se actualiza si cambia mientras la página está abierta. La traducción automática adicional que ofrece cada navegador depende de la configuración del visitante.
