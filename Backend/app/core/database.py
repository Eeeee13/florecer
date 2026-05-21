"""
Database lifecycle managers.

- SQLite  : SQLAlchemy 2.0 async engine + session factory
- Neo4j   : Official async driver, exposed as a FastAPI dependency
"""
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from neo4j import AsyncDriver, AsyncGraphDatabase
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

# ---------------------------------------------------------------------------
# SQLite / SQLAlchemy
# ---------------------------------------------------------------------------

async_engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    # SQLite-specific: allow multi-threaded access inside async tasks
    connect_args={"check_same_thread": False},
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_sql_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a SQLAlchemy async session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Neo4j
# ---------------------------------------------------------------------------

_neo4j_driver: AsyncDriver | None = None


def get_neo4j_driver() -> AsyncDriver:
    """Return the singleton Neo4j async driver (initialised at startup)."""
    if _neo4j_driver is None:
        raise RuntimeError("Neo4j driver has not been initialised. Call init_neo4j() first.")
    return _neo4j_driver


async def init_neo4j() -> None:
    global _neo4j_driver
    _neo4j_driver = AsyncGraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
    )
    await _neo4j_driver.verify_connectivity()


async def close_neo4j() -> None:
    global _neo4j_driver
    if _neo4j_driver is not None:
        await _neo4j_driver.close()
        _neo4j_driver = None


async def get_neo4j_session():
    """FastAPI dependency that yields a Neo4j async session."""
    driver = get_neo4j_driver()
    async with driver.session(database=settings.NEO4J_DATABASE) as session:
        yield session


# ---------------------------------------------------------------------------
# Lifespan helper (import into main.py)
# ---------------------------------------------------------------------------

@asynccontextmanager
async def db_lifespan(_app):
    """Manages startup / shutdown of both databases."""
    # ---- startup ----
    from app.models.sql_models import Base  # local import avoids circular deps
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await init_neo4j()
    yield
    # ---- shutdown ----
    await close_neo4j()
    await async_engine.dispose()