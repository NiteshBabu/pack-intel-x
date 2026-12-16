import pytest
from httpx import AsyncClient


@pytest.fixture
async def customer_data():
    return {
        "email": "customer@example.com",
        "password": "securepassword123",
        "full_name": "Test Customer",
    }


class TestAuth:
    async def test_register_customer(self, client: AsyncClient, customer_data):
        response = await client.post("/api/v1/auth/register", json=customer_data)
        assert response.status_code == 201
        data = response.json()
        assert data["email"] == customer_data["email"]
        assert data["full_name"] == customer_data["full_name"]
        assert "id" in data
        assert "created_at" in data

    async def test_register_duplicate_email(
        self, client: AsyncClient, customer_data, db_session: AsyncSession
    ):
        await client.post("/api/v1/auth/register", json=customer_data)
        response = await client.post("/api/v1/auth/register", json=customer_data)
        assert response.status_code == 409

    async def test_register_missing_password(self, client: AsyncClient):
        response = await client.post(
            "/api/v1/auth/register",
            json={"email": "test@example.com"},
        )
        assert response.status_code == 422

    async def test_login_success(self, client: AsyncClient, customer_data):
        await client.post("/api/v1/auth/register", json=customer_data)
        response = await client.post(
            "/api/v1/auth/login",
            json={
                "email": customer_data["email"],
                "password": customer_data["password"],
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["expires_in"] > 0

    async def test_login_wrong_password(self, client: AsyncClient, customer_data):
        await client.post("/api/v1/auth/register", json=customer_data)
        response = await client.post(
            "/api/v1/auth/login",
            json={
                "email": customer_data["email"],
                "password": "wrongpassword",
            },
        )
        assert response.status_code == 401

    async def test_login_nonexistent_user(self, client: AsyncClient):
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "nonexistent@example.com", "password": "password123"},
        )
        assert response.status_code == 401

    async def test_get_me(self, client: AsyncClient, customer_data):
        await client.post("/api/v1/auth/register", json=customer_data)
        login_response = await client.post(
            "/api/v1/auth/login",
            json={
                "email": customer_data["email"],
                "password": customer_data["password"],
            },
        )
        token = login_response.json()["access_token"]

        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["email"] == customer_data["email"]

    async def test_get_me_no_token(self, client: AsyncClient):
        response = await client.get("/api/v1/auth/me")
        assert response.status_code == 401

    async def test_get_me_invalid_token(self, client: AsyncClient):
        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer invalid-token"},
        )
        assert response.status_code == 401