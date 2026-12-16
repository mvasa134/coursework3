from typing import AsyncGenerator
from urllib.parse import quote_plus

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import get_settings

settings = get_settings()


class Base(DeclarativeBase):
    pass


def _configure_mssql_connection(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("SET NOCOUNT ON")
    cursor.close()


def get_sync_engine() -> Engine:
    """Створює синхронний двигун для MSSQL через pyodbc."""
    quoted = quote_plus(settings.build_connection_string())
    url = f"mssql+pyodbc:///?odbc_connect={quoted}"

    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=25,
        max_overflow=50,
        pool_timeout=30,
        echo=False,
        fast_executemany=True,
    )
    event.listen(engine, "connect", _configure_mssql_connection)
    return engine


sync_engine = get_sync_engine()


@event.listens_for(sync_engine, "first_connect")
def _disable_sync_sane_rowcount(dbapi_connection, connection_record):
    sync_engine.dialect.supports_sane_rowcount = False
    sync_engine.dialect.supports_sane_multi_rowcount = False


SyncSessionLocal = sessionmaker(
    bind=sync_engine, autocommit=False, autoflush=False, expire_on_commit=False
)


try:
    def get_async_engine():
        quoted = quote_plus(settings.build_connection_string())
        url = f"mssql+aioodbc:///?odbc_connect={quoted}"
        engine = create_async_engine(
            url,
            pool_pre_ping=True,
            pool_recycle=1800,
            pool_size=25,
            max_overflow=50,
            pool_timeout=30,
            echo=False,
        )
        event.listen(engine.sync_engine, "connect", _configure_mssql_connection)

        @event.listens_for(engine.sync_engine, "first_connect")
        def _disable_async_sane_rowcount(dbapi_connection, connection_record):
            engine.sync_engine.dialect.supports_sane_rowcount = False
            engine.sync_engine.dialect.supports_sane_multi_rowcount = False

        return engine

    async_engine = get_async_engine()
    AsyncSessionLocal = async_sessionmaker(
        bind=async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
except ImportError:
    async_engine = None
    AsyncSessionLocal = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    if AsyncSessionLocal is None:
        raise RuntimeError(
            "aioodbc не встановлено. Встановіть aioodbc або використовуйте синхронну сесію через run_in_threadpool."
        )

    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def get_sync_db():
    db = SyncSessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


async def check_db_connection() -> bool:
    try:
        if async_engine:
            async with async_engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        else:
            with sync_engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def init_db() -> None:
    import app.models

    if not await check_db_connection():
        raise RuntimeError("Немає з'єднання з базою даних — перевірте MSSQL_CONNECTION_STRING")
