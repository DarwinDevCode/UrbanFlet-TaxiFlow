from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase

from src.core.config import get_settings

_client: AsyncMongoClient | None = None


def get_mongo_client() -> AsyncMongoClient:
    global _client
    if _client is None:
        # w="majority" a nivel de conexión: sostiene el contrato de write-ahead
        # de la bitácora (CU-O17) sin depender de una opción por-llamada.
        # tz_aware: las fechas se leen con zona UTC y así llegan a los portales;
        # sin zona, el navegador las toma como hora local (5 horas de diferencia).
        _client = AsyncMongoClient(get_settings().mongo_uri, w="majority", tz_aware=True)
    return _client


def get_database() -> AsyncDatabase:
    return get_mongo_client()[get_settings().mongo_db_name]


async def close_mongo_client() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


# Índices mínimos declarados en diseno_base_datos.md §2.1.
# write_concern por defecto de la conexión es "majority"; la bitácora (core/audit.py)
# lo exige explícitamente para cumplir el write-ahead de CU-O17.
async def ensure_indexes() -> None:
    db = get_database()

    # sparse=True: el registro ahora acepta teléfono O correo (a elección del
    # usuario) — muchas cuentas comparten "no tengo teléfono" o "no tengo
    # correo", y un índice único no-sparse trataría esos `null`/ausentes
    # como el mismo valor duplicado a partir de la segunda cuenta así.
    await db.usuarios.create_index("telefono", unique=True, sparse=True)
    await db.usuarios.create_index("email", unique=True, sparse=True)

    await db.viajes.create_index([("pasajero_id", 1), ("ts_solicitud", 1)])
    await db.viajes.create_index([("conductor_id", 1), ("ts_solicitud", 1)])
    await db.viajes.create_index(
        "estado",
        partialFilterExpression={
            "estado": {"$in": ["SOLICITADO", "OFERTADO", "ASIGNADO", "EN_CAMINO", "EN_CURSO"]}
        },
    )
    # Índice separado para el panel táctico de Despacho
    # (`listar_sin_conductor_y_cancelados_hoy`, GET
    # /viajes/panel-tactico/sin-conductor-cancelados): SIN_CONDUCTOR/CANCELADO
    # no están cubiertos por el índice parcial de arriba (ese es solo para
    # estados activos). Sin este índice, la query hace collection scan
    # completo -- detectado tras sembrar ~1.3M viajes históricos (dataset
    # NYC, ver CLAUDE.md): el endpoint pasó de <50ms a ~1.15s. Partial
    # porque solo estos 2 estados importan para este filtro.
    await db.viajes.create_index(
        [("estado", 1), ("ts_solicitud", -1)],
        partialFilterExpression={"estado": {"$in": ["SIN_CONDUCTOR", "CANCELADO"]}},
    )
    # Índice para `listar_bandeja_discrepancias` (CU-O09 A4, VIAJE_SIN_PAGO):
    # filtra viajes FINALIZADO con ts_fin viejo -- mismo problema que el
    # índice de arriba, FINALIZADO tampoco está en el parcial de estados
    # activos. Confirmado con explain() tras la siembra NYC: COLLSCAN sobre
    # 1.33M documentos para encontrar 3 -- 902ms.
    await db.viajes.create_index(
        [("estado", 1), ("ts_fin", 1)],
        partialFilterExpression={"estado": "FINALIZADO"},
    )

    await db.ofertas.create_index([("conductor_id", 1), ("ts_emision", 1)])

    await db.pagos.create_index("viaje_id", unique=True)
    await db.pagos.create_index("estado")
    await db.movimientos.create_index("liquidacion_id")
    await db.movimientos.create_index("viaje_id")

    # CU-O11: consolidar por socio los viajes PAGADO de un periodo (por
    # ts_fin, no ts_solicitud — el periodo de liquidación es sobre cuándo se
    # cerró y cobró el viaje, no cuándo se pidió).
    await db.viajes.create_index([("conductor_id", 1), ("estado", 1), ("ts_fin", 1)])

    await db.liquidaciones.create_index([("conductor_id", 1), ("periodo_fin", -1)])
    await db.liquidaciones.create_index("estado")
    # Chequeo de idempotencia de generar_liquidaciones(): ¿ya existe una
    # liquidación de este socio para este periodo?
    await db.liquidaciones.create_index([("conductor_id", 1), ("periodo_inicio", 1)], unique=True)
    await db.movimientos.create_index([("liquidacion_id", 1), ("ts", 1)])

    await db.documentos.create_index("fecha_vencimiento")

    await db.bitacora.create_index([("actor_id", 1), ("ts", 1)])

    await db.posiciones.create_index([("vehiculo_id", 1), ("ts_servidor", 1)])
    await db.posiciones.create_index("ts_servidor", expireAfterSeconds=7 * 24 * 60 * 60)

    await db.solicitudes.create_index("estado")
    await db.solicitudes.create_index("usuario_id")
    await db.solicitudes.create_index([("cedula", 1), ("estado", 1)])

    await db.vehiculos.create_index("placa", unique=True)
    await db.vehiculos.create_index("propietario_id")
    await db.usuarios.create_index("conductor.cedula")

    await db.ordenes.create_index("estado")
    await db.ordenes.create_index("vehiculo_id")

    await db.parametros.create_index([("tipo", 1), ("vigente_desde", -1)])
    # Salvaguarda de integridad, no solo de aplicación: `_crear_version`
    # (parametros/service.py) ya cierra la versión abierta previa antes de
    # insertar una nueva, pero eso solo protege a quien pase por el servicio
    # real -- una inserción manual directa a Mongo (como la que dejó 2
    # documentos "vigentes para siempre" de tipo=comision en este mismo
    # entorno, corregida con `scripts/consolidar_parametro_comision.py`)
    # no pasa por ese código y el bug puede repetirse. Este índice único
    # parcial hace que la propia base de datos rechace cualquier segunda
    # inserción con `vigente_hasta:null` para la misma serie, sin importar
    # cómo se haya escrito. `franja` está ausente en los documentos de
    # `tipo="comision"` (esa serie no se particiona por franja) -- Mongo
    # indexa un campo ausente como null, así que los 2 documentos de
    # comisión sin franja colisionan entre sí en la misma entrada de
    # índice (exactamente lo que se quiere: 1 serie global, 1 vigente).
    # Los de `tipo="tarifa"` sí traen `franja`, así que DIURNA y NOCTURNA
    # siguen siendo series independientes, cada una con su propio vigente.
    await db.parametros.create_index(
        [("tipo", 1), ("franja", 1)],
        unique=True,
        partialFilterExpression={"vigente_hasta": None},
        name="parametros_vigente_unico",
    )

    # Módulo 1 de admin_sistema (specs/specs-administrativas/admin_sistema.md):
    # búsqueda/filtro de cuentas por rol y por estado (GET /usuarios).
    await db.usuarios.create_index("roles")
    await db.usuarios.create_index("estado")

    # Módulo 2.2 de admin_sistema: un flag es único por nombre (no hay
    # versión histórica como en `parametros`, es un interruptor).
    await db.feature_flags.create_index("nombre", unique=True)

    # Módulo 3.2/3.3 de admin_sistema: catálogos de referencia, nombre único.
    await db.tipos_documento.create_index("nombre", unique=True)
    await db.motivos_cancelacion.create_index("nombre", unique=True)
    # Punto #3 de la ronda de usabilidad (2026-08-07): mismo patrón para el
    # catálogo de talleres.
    await db.talleres.create_index("nombre", unique=True)
    # Catálogos Ronda 1 (Ola 1.5): marca/color de vehículo, mismo patrón.
    await db.marcas_vehiculo.create_index("nombre", unique=True)
    await db.colores_vehiculo.create_index("nombre", unique=True)
    # Catálogos Ola 3 (PROPUESTA_CATALOGOS_Y_ADMINISTRACION.md §3.2): repuestos.
    await db.repuestos.create_index("nombre", unique=True)

    # Punto #6 de la ronda de usabilidad (2026-08-07): histórico de
    # latencia/estado del panel de Monitoreo -- TTL de 7 días (aprobado
    # explícitamente), un snapshot por componente en cada consulta real del
    # panel (incl. el auto-refresco de 20s del frontend).
    await db.historial_monitoreo.create_index("ts", expireAfterSeconds=7 * 24 * 60 * 60)
    await db.historial_monitoreo.create_index([("componente", 1), ("ts", 1)])

    # Sección 4.2 de ux_complementaria.md: bandeja de notificaciones in-app.
    # TTL de 30 días (más generoso que el histórico de monitoreo -- esto es
    # contenido visible al usuario final, no solo telemetría interna).
    await db.notificaciones_usuario.create_index("ts", expireAfterSeconds=30 * 24 * 60 * 60)
    await db.notificaciones_usuario.create_index([("usuario_id", 1), ("ts", -1)])
    await db.notificaciones_usuario.create_index([("usuario_id", 1), ("leida", 1)])

    # Sección 1.1 de ux_complementaria.md: direcciones favoritas del pasajero.
    await db.direcciones_favoritas.create_index("usuario_id")

    # Sección 1.2 de ux_complementaria.md: compartir viaje en tiempo real --
    # sparse porque la mayoría de los viajes nunca tienen este campo.
    await db.viajes.create_index("token_compartir", unique=True, sparse=True)

    # Ronda 2 del flujo de fallas, Fase C: la bandeja del Jefe de
    # Mantenimiento (Fase D) filtra por estado, ordenado por fecha reciente.
    await db.reportes_falla.create_index([("estado", 1), ("ts", -1)])
    await db.reportes_falla.create_index("vehiculo_id")
