"""Todo lo que este backend persiste está en UTC. MongoDB ya entrega las fechas
con zona (`tz_aware=True` en core/db_mongo.py); ClickHouse las entrega sin
zona, y reetiquetarlas sin convertir es correcto: nunca hay que sumar o restar
horas al leer de vuelta un timestamp guardado por esta misma app."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from src.core.config import get_settings


def como_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def inicio_del_dia_local(ahora_utc: datetime) -> datetime:
    """Medianoche de hoy en la zona horaria de la operación, expresada en UTC."""
    local = ahora_utc.astimezone(ZoneInfo(get_settings().zona_horaria_operacion))
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)
