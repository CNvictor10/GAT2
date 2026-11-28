# Datos locales y de preproducción

Esta carpeta contiene datos operativos locales y copias históricas. No es código
de la aplicación.

- `archive/`: bases antiguas preservadas. No son bases activas y no se deben
  editar durante el uso normal.
- `staging/`: destino sugerido para una copia de preproducción. Debe contener
  una copia de la base SQLite y de `uploads/products/` antes de probar cambios.
- La base activa existente sigue en `../database/donglai.db` por compatibilidad.
  Las fotografías activas siguen en `../frontend/static/uploads/products/`.

Para aislar una copia de prueba, configura `GAT_DATA_DIR` hacia una carpeta que
contenga `gat.sqlite3` y `uploads/products/`. Para evitar crear una base vacía,
copia primero la base activa con SQLite Backup o `VACUUM INTO` y copia las
fotografías. No uses `data/archive/` como destino de trabajo.

Las bases, imágenes de usuarios y secretos no deben añadirse a Git. El archivo
`.gitignore` ya excluye archivos SQLite y `.env`; revisa `git status` antes de
compartir o publicar el repositorio porque algunas imágenes históricas están
versionadas desde antes de esta organización.
