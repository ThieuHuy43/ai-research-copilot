"""Shared pytest fixtures.

Tests run against a real PostgreSQL+pgvector database (docker-compose),
using a separate "<db>_test" database so they never touch dev data. The
test database is created automatically if it doesn't exist.
"""

import asyncio
import os
import sys

if sys.platform == "win32":
    # Match app.main's policy. Must be set before any event loop is created.
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# Tells app.database to use NullPool (see there for why). Must be set here,
# not derived from pytest's own PYTEST_CURRENT_TEST, because some test
# modules import app.models at collection time - before any test's setup
# phase - which would otherwise import app.database too early.
os.environ["TESTING"] = "1"

# Must happen before any `app.*` import: redirect to an isolated test DB.
_DEFAULT_DEV_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/research_copilot"
_base_url = os.environ.get("DATABASE_URL", _DEFAULT_DEV_URL)
if not _base_url.endswith("_test"):
    scheme_and_host, _, dbname = _base_url.rpartition("/")
    os.environ["DATABASE_URL"] = f"{scheme_and_host}/{dbname}_test"

from pathlib import Path  # noqa: E402
from urllib.parse import urlparse  # noqa: E402

import asyncpg  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

FIXTURES_DIR = Path(__file__).parent / "fixtures"


async def _ensure_test_database(async_url: str) -> None:
    plain_url = async_url.replace("+asyncpg", "")
    dbname = urlparse(plain_url).path.lstrip("/")
    maintenance_url = plain_url.rsplit("/", 1)[0] + "/postgres"
    conn = await asyncpg.connect(maintenance_url)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", dbname)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        await conn.close()


@pytest_asyncio.fixture(scope="session")
async def _db_ready():
    await _ensure_test_database(os.environ["DATABASE_URL"])
    from app.database import engine, init_db

    await init_db()
    # init_db() ran on this session-scoped fixture's own event loop; the
    # first real test gets a different (function-scoped) loop, so start it
    # with an empty pool rather than a connection bound to this loop.
    await engine.dispose()

    # Warm up asyncpg/greenlet's first-connection machinery here (fully
    # awaited, nothing racing it) rather than let the first real test pay
    # for it during its own teardown.
    from sqlalchemy import text

    from app.database import async_session_factory

    async with async_session_factory() as warm_session:
        await warm_session.execute(text("SELECT 1"))
    await engine.dispose()

    yield


@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine_after_test(_db_ready):
    """Each test gets its own event loop (pytest-asyncio default); the
    async engine's pooled asyncpg connections are bound to whichever loop
    created them, so without this the *next* test's loop inherits dead
    connections and every query fails with "attached to a different loop".
    Disposing after each test forces fresh connections next time.
    """
    yield
    from app.database import engine

    await engine.dispose()


@pytest_asyncio.fixture
async def client(_db_ready):
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def db_session(_db_ready):
    from app.database import async_session_factory

    session = async_session_factory()
    try:
        yield session
    finally:
        try:
            await session.close()
        except RuntimeError:
            # Benign Windows ProactorEventLoop/asyncpg/greenlet teardown
            # race closing this test's connection after the test body
            # (and all its assertions) already completed successfully -
            # not a real failure. Safe to ignore.
            pass


@pytest_asyncio.fixture
async def project(client):
    """A fresh project, deleted (cascades to everything) after the test."""
    resp = await client.post(
        "/api/projects",
        json={
            "name": "Test Project",
            "research_topic": "Efficient transformers",
            "description": "pytest fixture project",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    yield data
    await client.delete(f"/api/projects/{data['id']}")
