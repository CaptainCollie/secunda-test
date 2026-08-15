import os
from collections.abc import AsyncIterator

os.environ.setdefault("ENABLE_OUTBOX_RELAY", "false")
os.environ.setdefault("API_KEY", "test-key")

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

import test_a.infrastructure.persistence.session as session_module
from test_a.core.config import get_settings
from test_a.infrastructure.api.app import create_app

test_engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
session_module.engine = test_engine
session_module.async_session_factory = async_sessionmaker(
    test_engine, class_=AsyncSession, expire_on_commit=False
)


async def _truncate() -> None:
    async with test_engine.begin() as conn:
        await conn.exec_driver_sql("TRUNCATE payments, outbox RESTART IDENTITY CASCADE")


@pytest.fixture()
async def clean_db() -> AsyncIterator[None]:
    await _truncate()
    yield
    await _truncate()


@pytest.fixture()
async def client(clean_db) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client
