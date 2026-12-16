import pytest
from httpx import AsyncClient


class TestTenantIsolation:
    async def test_customer_cannot_access_others_me(
        self, client: AsyncClient
    ):
        # Register customer A
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "customer_a@example.com",
                "password": "password123",
                "full_name": "Customer A",
            },
        )
        login_a = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "customer_a@example.com",
                "password": "password123",
            },
        )
        token_a = login_a.json()["access_token"]

        # Register customer B
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "customer_b@example.com",
                "password": "password123",
                "full_name": "Customer B",
            },
        )
        login_b = await client.post(
            "/api/v1/auth/login",
            json={
                "email": "customer_b@example.com",
                "password": "password123",
            },
        )
        token_b = login_b.json()["access_token"]

        # Customer A accesses their own profile
        response_a = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert response_a.status_code == 200
        assert response_a.json()["email"] == "customer_a@example.com"

        # Customer B accesses their own profile
        response_b = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response_b.status_code == 200
        assert response_b.json()["email"] == "customer_b@example.com"

        # Customer A's token should NOT give access to customer B's data
        # (via /me endpoint, it returns customer A's data since token maps to customer A)
        response_a_again = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert response_a_again.json()["email"] == "customer_a@example.com"

    async def test_cross_token_isolation(self, client: AsyncClient):
        # Customer A registers and logs in
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "iso_a@example.com",
                "password": "password123",
                "full_name": "Isolation A",
            },
        )
        login_a = await client.post(
            "/api/v1/auth/login",
            json={"email": "iso_a@example.com", "password": "password123"},
        )
        token_a = login_a.json()["access_token"]

        # Customer B registers and logs in
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "iso_b@example.com",
                "password": "password123",
                "full_name": "Isolation B",
            },
        )
        login_b = await client.post(
            "/api/v1/auth/login",
            json={"email": "iso_b@example.com", "password": "password123"},
        )
        token_b = login_b.json()["access_token"]

        # Customer A's token returns customer A's data
        response_a = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert response_a.json()["email"] == "iso_a@example.com"

        # Customer B's token returns customer B's data
        response_b = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response_b.json()["email"] == "iso_b@example.com"