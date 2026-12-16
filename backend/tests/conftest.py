import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.deps import get_db
from app.core.config import get_settings
from app.core.database import Base
from app.main import app

settings = get_settings()

TEST_DATABASE_URL = settings.DATABASE_URL

test_engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)
TestAsyncSessionLocal = async_sessionmaker(
    test_engine, class_=AsyncSession, expire_on_commit=False
)


async def override_get_db():
    async with TestAsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(scope="session", autouse=True)
async def setup_test_db():
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


@pytest.fixture
async def db_session():
    async with TestAsyncSessionLocal() as session:
        try:
            yield session
            await session.rollback()
        finally:
            await session.close()


@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac


@pytest.fixture
async def customer_token(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "customer_a@example.com",
            "password": "password123",
            "full_name": "Customer A",
        },
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "customer_a@example.com", "password": "password123"},
    )
    token = login.json()["access_token"]
    # Get customer ID from /me
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    customer_id = me.json()["id"]
    return token, customer_id


@pytest.fixture
async def customer_token_b(client: AsyncClient):
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "customer_b@example.com",
            "password": "password123",
            "full_name": "Customer B",
        },
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "customer_b@example.com", "password": "password123"},
    )
    token = login.json()["access_token"]
    me = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    customer_id = me.json()["id"]
    return token, customer_id