from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db, check_db_connection
from app.mqtt.service import mqtt_service
from app.schemas.common import HealthCheck

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthCheck)
async def health_check(db: AsyncSession = Depends(get_db)):
    """Перевірка стану сервісу та підключень."""
    db_ok = await check_db_connection()
    mqtt_ok = bool(mqtt_service.connected)

    return HealthCheck(
        status="healthy" if (db_ok and mqtt_ok) else "degraded",
        timestamp=datetime.now(timezone.utc),
        database=db_ok,
        mqtt=mqtt_ok,
    )


@router.get("/health/live")
async def liveness():
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness(db: AsyncSession = Depends(get_db)):
    db_ok = await check_db_connection()
    if not db_ok:
        return JSONResponse(status_code=503, content={"status": "not ready", "database": False})
    return {"status": "ready", "database": True}