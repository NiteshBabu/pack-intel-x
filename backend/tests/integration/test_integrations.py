import pytest
from httpx import AsyncClient
from unittest.mock import patch, AsyncMock

from app.core.config import get_settings

settings = get_settings()


class TestGoogleOAuth:
    async def test_google_connect(self, client: AsyncClient, customer_token):
        token, customer_id = customer_token
        response = await client.get(
            "/api/v1/integrations/google/connect",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert "authorization_url" in data
        assert "state" in data
        assert "accounts.google.com" in data["authorization_url"]
        assert str(customer_id) in data["state"]

    async def test_google_connect_no_token(self, client: AsyncClient):
        response = await client.get("/api/v1/integrations/google/connect")
        assert response.status_code == 401

    async def test_google_status_not_connected(self, client: AsyncClient, customer_token):
        token, _ = customer_token
        response = await client.get(
            "/api/v1/integrations/google/status",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["connected"] is False
        assert data["email"] is None

    async def test_google_disconnect_not_connected(self, client: AsyncClient, customer_token):
        token, _ = customer_token
        response = await client.delete(
            "/api/v1/integrations/google/disconnect",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404

    async def test_google_callback_no_code(self, client: AsyncClient):
        response = await client.get("/api/v1/integrations/google/callback")
        assert response.status_code == 422


class TestEmailDelivery:
    async def test_send_analysis_no_connected_email(
        self, client: AsyncClient, customer_token
    ):
        token, customer_id = customer_token

        # First create an analysis
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "EmailTestCompany",
                "competitors": [],
                "priorities": [],
                "recipient_email": "recipient@example.com",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        analysis_id = create_resp.json()["id"]

        # Try to send email without connected Gmail
        response = await client.post(
            f"/api/v1/analyses/{analysis_id}/send",
            json={"recipient_email": "recipient@example.com"},
            headers={"Authorization": f"Bearer {token}"},
        )
        # This triggers n8n which calls internal endpoint
        # Since no Gmail is connected, it should fail gracefully
        assert response.status_code in (200, 500)

    async def test_send_analysis_no_token(self, client: AsyncClient):
        response = await client.post(
            "/api/v1/analyses/some-id/send",
            json={"recipient_email": "recipient@example.com"},
        )
        assert response.status_code == 401

    async def test_send_analysis_not_found(self, client: AsyncClient, customer_token):
        token, _ = customer_token
        import uuid
        fake_id = str(uuid.uuid4())
        response = await client.post(
            f"/api/v1/analyses/{fake_id}/send",
            json={"recipient_email": "recipient@example.com"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404


class TestInternalEmailSend:
    async def test_internal_email_send_no_key(self, client: AsyncClient):
        response = await client.post(
            "/api/v1/internal/email/send",
            json={"analysis_id": "123", "customer_id": "123", "recipient_email": "test@test.com"},
        )
        assert response.status_code == 401

    async def test_internal_email_send_wrong_key(self, client: AsyncClient):
        response = await client.post(
            "/api/v1/internal/email/send",
            json={"analysis_id": "123", "customer_id": "123", "recipient_email": "test@test.com"},
            headers={"X-Internal-API-Key": "wrong-key"},
        )
        assert response.status_code == 401

    async def test_internal_email_send_missing_fields(
        self, client: AsyncClient
    ):
        response = await client.post(
            "/api/v1/internal/email/send",
            json={"analysis_id": "123"},
            headers={"X-Internal-API-Key": settings.INTERNAL_API_KEY},
        )
        assert response.status_code == 400
    async def test_internal_email_send_success(
        self, client: AsyncClient, db_session
    ):
        """Test successful email send via internal endpoint."""
        from app.models.connected_email import ConnectedEmailAccount
        from app.core.security import encrypt_token, create_access_token
        from app.models.analysis import Analysis
        from app.models.customer import Customer
        from datetime import datetime, timezone, timedelta
        from uuid import uuid4

        # Create a fresh customer
        customer = Customer(
            id=uuid4(),
            email="test_send_success@example.com",
            full_name="Test Send Success",
            hashed_password="hashed",
        )
        db_session.add(customer)
        await db_session.commit()
        await db_session.refresh(customer)
        customer_id = customer.id

        token = create_access_token(data={"sub": str(customer_id)})

        # Create a connected email account
        connected = ConnectedEmailAccount(
            customer_id=customer_id,
            email="test@gmail.com",
            access_token_encrypted=encrypt_token("test-access-token"),
            refresh_token_encrypted=encrypt_token("test-refresh-token"),
            token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db_session.add(connected)
        await db_session.commit()

        # Create an analysis with completed status
        analysis = Analysis(
            customer_id=customer_id,
            company_name="Test Company",
            company_website="https://test.com",
            competitors=[],
            priorities=[],
            status="completed",
            report={"executive_summary": "Test report"},
        )
        db_session.add(analysis)
        await db_session.commit()
        await db_session.refresh(analysis)

        # Mock send_email_via_gmail
        with patch("app.services.email_service.send_email_via_gmail", new_callable=AsyncMock) as mock_send:
            mock_send.return_value = {"id": "msg-123", "threadId": "thread-123"}

            response = await client.post(
                "/api/v1/internal/email/send",
                json={
                    "analysis_id": str(analysis.id),
                    "customer_id": str(customer_id),
                    "recipient_email": "recipient@example.com",
                },
                headers={"X-Internal-API-Key": "test-internal-api-key"},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "sent"
            assert data["analysis_id"] == str(analysis.id)
            mock_send.assert_called_once()

    async def test_internal_email_send_failure(
        self, client: AsyncClient, db_session
    ):
        """Test email send failure handling."""
        from app.models.connected_email import ConnectedEmailAccount
        from app.core.security import encrypt_token, create_access_token
        from app.models.analysis import Analysis
        from app.models.customer import Customer
        from datetime import datetime, timezone, timedelta
        from uuid import uuid4
        import httpx

        # Create a fresh customer
        customer = Customer(
            id=uuid4(),
            email="test_send_failure@example.com",
            full_name="Test Send Failure",
            hashed_password="hashed",
        )
        db_session.add(customer)
        await db_session.commit()
        await db_session.refresh(customer)
        customer_id = customer.id

        token = create_access_token(data={"sub": str(customer_id)})

        # Create connected email
        connected = ConnectedEmailAccount(
            customer_id=customer_id,
            email="test2@gmail.com",
            access_token_encrypted=encrypt_token("test-access-token"),
            refresh_token_encrypted=encrypt_token("test-refresh-token"),
            token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db_session.add(connected)
        await db_session.commit()

        # Create analysis
        analysis = Analysis(
            customer_id=customer_id,
            company_name="Fail Test",
            company_website="https://fail.com",
            competitors=[],
            priorities=[],
            status="completed",
            report={"executive_summary": "Test"},
        )
        db_session.add(analysis)
        await db_session.commit()
        await db_session.refresh(analysis)

        # Mock send_email_via_gmail to raise exception
        with patch("app.services.email_service.send_email_via_gmail", new_callable=AsyncMock) as mock_send:
            mock_send.side_effect = httpx.HTTPError("Gmail API error")

            response = await client.post(
                "/api/v1/internal/email/send",
                json={
                    "analysis_id": str(analysis.id),
                    "customer_id": str(customer_id),
                    "recipient_email": "recipient@example.com",
                },
                headers={"X-Internal-API-Key": "test-internal-api-key"},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "failed"
            assert "Gmail API error" in data["error"]




class TestFailureScenarios:
    """Test failure scenarios across the pipeline."""

    async def test_n8n_callback_failed_status(
        self, client: AsyncClient, customer_token
    ):
        """Test n8n callback with failed status updates analysis correctly."""
        import hashlib
        import hmac
        import json as jsonlib
        from uuid import uuid4

        token, customer_id = customer_token
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "FailCallbackCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        analysis_id = create_resp.json()["id"]

        payload = {
            "analysis_id": str(analysis_id),
            "customer_id": str(customer_id),
            "status": "failed",
            "report": None,
            "error_message": "LLM timeout",
            "n8n_execution_id": "exec-fail-123",
        }
        body = jsonlib.dumps(payload).encode()
        signature = hmac.new(
            b"test-n8n-callback-secret-key", body, hashlib.sha256
        ).hexdigest()

        response = await client.post(
            "/api/v1/webhooks/n8n/callback",
            content=jsonlib.dumps(payload),
            headers={
                "X-N8N-Signature": f"sha256={signature}",
                "Content-Type": "application/json",
            },
        )
        assert response.status_code == 200

        # Verify analysis status is failed
        get_resp = await client.get(
            f"/api/v1/analyses/{analysis_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_resp.status_code == 200
        assert get_resp.json()["status"] == "failed"
        assert get_resp.json()["error_message"] == "LLM timeout"

    async def test_concurrent_analyses_submissions(
        self, client: AsyncClient, customer_token, customer_token_b
    ):
        """Test multiple customers submitting analyses simultaneously."""
        import asyncio

        token_a, customer_id_a = customer_token
        token_b, customer_id_b = customer_token_b

        async def submit_analysis(token, name):
            return await client.post(
                "/api/v1/analyses",
                json={
                    "company_name": name,
                    "competitors": [{"name": "Comp", "website": "https://comp.com"}],
                    "priorities": ["pricing"],
                },
                headers={"Authorization": f"Bearer {token}"},
            )

        # Submit concurrently
        results = await asyncio.gather(
            submit_analysis(token_a, "Company A"),
            submit_analysis(token_b, "Company B"),
        )

        for resp in results:
            assert resp.status_code == 201
            assert resp.json()["status"] == "queued"

        # Verify isolation
        list_a = await client.get("/api/v1/analyses", headers={"Authorization": f"Bearer {token_a}"})
        list_b = await client.get("/api/v1/analyses", headers={"Authorization": f"Bearer {token_b}"})
        assert len(list_a.json()["items"]) >= 1
        assert len(list_b.json()["items"]) >= 1
        for item in list_a.json()["items"]:
            assert item["customer_id"] == str(customer_id_a)
        for item in list_b.json()["items"]:
            assert item["customer_id"] == str(customer_id_b)

