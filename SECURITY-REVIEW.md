# Revisión de seguridad

**Fecha:** 2026-11-16

**Alcance:** revisión estática de autenticación, autorización, vistas y configuración del servidor. No se modificó código de la aplicación.

## Hallazgos

### 1. XSS almacenado en el panel — Alto

- **Evidencia:** [`frontend/templates/inicio.html`](frontend/templates/inicio.html#L643) inserta `c.cliente` en una plantilla HTML y asigna el resultado a `innerHTML` en la línea 653. También se incorpora `p.nombre` en el HTML en las líneas 668 y 681. Los valores provienen de datos de cotizaciones y productos.
- **Impacto:** un usuario autenticado que pueda guardar un nombre malicioso podría hacer que el navegador de otro usuario ejecute JavaScript en el origen de la aplicación al cargar el panel.
- **Recomendación:** construir elementos DOM y asignar texto mediante `textContent`; no interpolar datos no confiables en `innerHTML`. Si se requiere HTML, aplicar escape adecuado al contexto.
- **Confianza:** 9/10.

### 2. Bypass de autorización para el rol `usuario` — Alto

- **Evidencia:** [`backend/routes/auth.py`](backend/routes/auth.py#L59) exime explícitamente al rol `usuario` de la comprobación de roles requeridos. Las cuentas nuevas reciben ese rol en [`backend/routes/admin.py`](backend/routes/admin.py#L146).
- **Impacto:** cuentas de trabajador general pueden acceder a rutas limitadas a áreas operativas, incluidas inventario, cotizaciones y cierres de caja.
- **Recomendación:** retirar la excepción y validar la lista de roles permitidos en todas las rutas protegidas. Definir permisos explícitos para usuarios sin área asignada.
- **Confianza:** 9/10.

### 3. Servidor HTTP expuesto en la red local — Medio

- **Evidencia:** [`backend/app.py`](backend/app.py#L257) inicia Flask con `GAT_HOST` por defecto en `0.0.0.0` y llama a `app.run` sin TLS. No se observó configuración de cookie `Secure` en este punto.
- **Impacto:** si el servidor es accesible en una red no confiable y el tráfico no está protegido por un proxy HTTPS, las credenciales o cookies de sesión podrían quedar expuestas a interceptación.
- **Recomendación:** usar un servidor de despliegue detrás de HTTPS y configurar atributos seguros de cookies; limitar el host a loopback cuando el acceso de red no sea necesario.
- **Confianza:** 9/10.

## Controles observados

- Las contraseñas se procesan con funciones de hash y verificación de Werkzeug.
- Se comprueban cuentas inactivas y versiones de sesión al cargar usuarios.
- Las consultas de base de datos observadas usan parámetros enlazados.
- Las cargas tienen límite de tamaño y verificaciones de extensión/firma de imagen.

## No verificado

No se pudo verificar la configuración real del entorno, TLS del proxy/servidor de producción, segmentación de red, reglas de firewall ni cifrado de la conexión a PostgreSQL. Los controles anteriores no sustituyen una validación de despliegue.
