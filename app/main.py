import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import os
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.api import include_routers
from app.mqtt.service import mqtt_lifespan, mqtt_service
from app.services.scheduler import start_scheduler, stop_scheduler
import logging

import structlog

settings = get_settings()

logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO), format="%(message)s")

structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer() if not settings.is_development else structlog.dev.ConsoleRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan для FastAPI — запуск/зупинка сервісів."""
    structlog.get_logger().info("app_starting", env=settings.app_env)

    from app.db.session import SyncSessionLocal
    from app.models.user import Role

    _db = SyncSessionLocal()
    try:
        _existing = {r.role_name for r in _db.query(Role).all()}
        for _name, _desc in [
            ("Адміністратор", "Керування користувачами, ролями, сценаріями та порогами"),
            ("Диспетчер", "Моніторинг мережі, ручне керування яскравістю, наряди"),
            ("Інженер", "Виконання нарядів на ремонт"),
            ("Аналітик", "Перегляд аналітики, звіти, розрахунок економії"),
        ]:
            if _name not in _existing:
                _db.add(Role(role_name=_name, description=_desc))
        _db.commit()
        structlog.get_logger().info("roles_seeded", existing=list(_existing))
    except Exception as _e:
        _db.rollback()
        structlog.get_logger().warning("roles_seed_failed", error=str(_e))
    finally:
        _db.close()

    async with mqtt_lifespan():
        start_scheduler()

        tg_task = None
        from app.services import telegram_bot

        if telegram_bot.configured() and settings.telegram_polling:
            tg_task = asyncio.create_task(telegram_bot.polling_loop())

        yield

        if tg_task is not None:
            tg_task.cancel()

    stop_scheduler()
    structlog.get_logger().info("app_stopped")


def create_app() -> FastAPI:
    """Створення FastAPI додатку."""
    app = FastAPI(
        title="Інформаційна система інтелектуального керування вуличним освітленням",
        description="API для моніторингу, керування та діагностики мережі вуличного освітлення",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=settings.cors_origin_list != ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    include_routers(app)

    frontend_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
    app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.is_development,
        workers=settings.app_workers,
        log_level=settings.log_level.lower(),
    )