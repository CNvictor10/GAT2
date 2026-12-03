"""Scheduled, idempotent cash-closing for completed operating days."""

import datetime
import threading

from database import crear_cierre_caja, crear_conexion


_scheduler_lock = threading.Lock()
_scheduler_started = False


def _usuario_responsable(fecha_operativa, admin_principal_id):
    conn = crear_conexion()
    try:
        usuario = conn.execute(
            """SELECT usuario_id FROM configuracion_cierre_caja
               WHERE fecha_operativa=?""",
            (fecha_operativa,),
        ).fetchone()
        if not usuario:
            usuario = conn.execute(
                """SELECT usuario_id FROM ventas_manuales_caja
                   WHERE fecha_operativa=? ORDER BY fecha DESC LIMIT 1""",
                (fecha_operativa,),
            ).fetchone()
        if usuario:
            return usuario['usuario_id']
        usuario = conn.execute(
            "SELECT id FROM usuarios WHERE id=? AND activo=1",
            (admin_principal_id,),
        ).fetchone()
        if not usuario:
            usuario = conn.execute(
                "SELECT id FROM usuarios WHERE activo=1 ORDER BY id LIMIT 1"
            ).fetchone()
        return usuario['id'] if usuario else None
    finally:
        conn.close()


def _guardar_fecha_procesada(fecha_operativa):
    conn = crear_conexion()
    try:
        conn.execute(
            """INSERT INTO estado_cierre_caja_automatico (id, fecha_procesada)
               VALUES (1, ?)
               ON CONFLICT(id) DO UPDATE SET fecha_procesada =
                   CASE WHEN excluded.fecha_procesada > fecha_procesada
                        THEN excluded.fecha_procesada ELSE fecha_procesada END""",
            (fecha_operativa,),
        )
        conn.commit()
    finally:
        conn.close()


def procesar_cierres_automaticos(fecha_hoy=None, admin_principal_id=1):
    """Close yesterday and any days missed while the application was offline."""
    hoy = fecha_hoy or datetime.date.today()
    fecha_limite = hoy - datetime.timedelta(days=1)
    conn = crear_conexion()
    try:
        estado = conn.execute(
            "SELECT fecha_procesada FROM estado_cierre_caja_automatico WHERE id=1"
        ).fetchone()
    finally:
        conn.close()

    if estado:
        fecha_inicio = datetime.date.fromisoformat(estado['fecha_procesada']) + datetime.timedelta(days=1)
    else:
        fecha_inicio = fecha_limite
    if fecha_inicio > fecha_limite:
        return []

    procesadas = []
    fecha_actual = fecha_inicio
    while fecha_actual <= fecha_limite:
        fecha_operativa = fecha_actual.isoformat()
        conn = crear_conexion()
        try:
            cierre_existente = conn.execute(
                "SELECT 1 FROM cierres_caja WHERE fecha_operativa=?",
                (fecha_operativa,),
            ).fetchone()
        finally:
            conn.close()

        if not cierre_existente:
            usuario_id = _usuario_responsable(fecha_operativa, admin_principal_id)
            if usuario_id is None:
                raise RuntimeError(
                    f"No se puede cerrar automáticamente {fecha_operativa}: "
                    "no hay usuarios activos para asignar el cierre."
                )
            inicio = f'{fecha_operativa} 00:00:00'
            fin = f'{fecha_operativa} 23:59:59'
            resultado = crear_cierre_caja(
                inicio,
                fin,
                usuario_id,
                0,
                0,
                0,
                0,
                '',
                automatico=True,
            )
            if not resultado['success']:
                conn = crear_conexion()
                try:
                    cierre_existente = conn.execute(
                        "SELECT 1 FROM cierres_caja WHERE fecha_operativa=?",
                        (fecha_operativa,),
                    ).fetchone()
                finally:
                    conn.close()
                if not cierre_existente:
                    raise RuntimeError(
                        f"No se pudo cerrar automáticamente {fecha_operativa}: "
                        f"{resultado['message']}"
                    )

        _guardar_fecha_procesada(fecha_operativa)
        procesadas.append(fecha_operativa)
        fecha_actual += datetime.timedelta(days=1)
    return procesadas


def iniciar_scheduler_cierre_caja(app, intervalo_segundos=30):
    """Run the midnight close in the server and catch up after restarts."""
    global _scheduler_started
    if app.testing:
        return
    with _scheduler_lock:
        if _scheduler_started:
            return
        _scheduler_started = True

    def ejecutar():
        while True:
            try:
                with app.app_context():
                    procesadas = procesar_cierres_automaticos(
                        admin_principal_id=app.config.get('ADMIN_PRINCIPAL_ID', 1)
                    )
                    for fecha_operativa in procesadas:
                        app.logger.info(
                            'Cierre automático de caja guardado para %s.',
                            fecha_operativa,
                        )
            except Exception:
                app.logger.exception('Error al procesar cierres automáticos de caja.')
            threading.Event().wait(intervalo_segundos)

    threading.Thread(
        target=ejecutar,
        name='cash-closing-scheduler',
        daemon=True,
    ).start()
