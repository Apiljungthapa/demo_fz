"""Database connection: SQLAlchemy's asyncio engine on MySQL (aiomysql driver).

Every request gets its own AsyncSession. Sessions keep objects usable after commit
(expire_on_commit=False), and relationships that responses need are eager-loaded in the
models, because an async session cannot lazy-load an attribute when it is first read.
"""

from collections.abc import AsyncIterator, Iterator

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def make_engine(url: str) -> AsyncEngine:
    # Tests open the database from more than one event loop (the test client and the
    # command line), so they skip connection pooling.
    pool = {"poolclass": NullPool} if settings.environment == "test" else {}

    if url.startswith("sqlite"):  # used by the test suite
        engine = create_async_engine(url, **pool)

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    if not pool:
        # pool_recycle stays below MySQL's wait_timeout, so idle connections are replaced
        # before the server closes them; pool_pre_ping catches any that were closed anyway.
        pool = {"pool_size": 10, "max_overflow": 20, "pool_recycle": 1800, "pool_pre_ping": True}
    # READ COMMITTED: each query sees bookings committed by other requests a moment ago,
    # which the availability check relies on (MySQL's default, REPEATABLE READ, would not).
    return create_async_engine(url, isolation_level="READ COMMITTED", **pool)


engine = make_engine(settings.database_url)
SessionLocal = async_sessionmaker(engine, autoflush=False, expire_on_commit=False)


def sync_url(url: str) -> str:
    """The same database through a synchronous driver (used by the front-desk, POS and payroll routes)."""
    return url.replace("+aiosqlite", "").replace("+aiomysql", "+pymysql")


def make_sync_engine(url: str):
    url = sync_url(url)
    pool = {"poolclass": NullPool} if settings.environment == "test" else {}
    if url.startswith("sqlite"):
        engine = create_engine(url, connect_args={"timeout": 30}, **pool)

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    if not pool:
        pool = {"pool_size": 10, "max_overflow": 20, "pool_recycle": 1800, "pool_pre_ping": True}
    return create_engine(url, isolation_level="READ COMMITTED", **pool)


sync_engine = make_sync_engine(settings.database_url)
SyncSession = sessionmaker(sync_engine, autoflush=False, expire_on_commit=False)


def get_sync_db() -> Iterator[Session]:
    """One synchronous session per request. FastAPI runs plain `def` routes in a thread, so they never block the server."""
    with SyncSession() as db:
        yield db


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as db:
        yield db
