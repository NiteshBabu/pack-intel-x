import hashlib
import hmac
import json
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.security import generate_hmac_signature

settings = get_settings()


class TestAnalyses:
    async def test_create_analysis(self, client: AsyncClient, customer_token):
        token, customer_id = customer_token
        response = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "TestCompany",
                "company_website": "https://testcompany.com",
                "company_description": "A test company",
                "competitors": [
                    {"name": "Competitor A", "website": "https://competa.com"},
                    {"name": "Competitor B", "website": "https://competb.com"},
                ],
                "priorities": ["pricing", "features"],
                "recipient_email": "recipient@example.com",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201
        data = response.json()
        assert data["company_name"] == "TestCompany"
        assert data["status"] == "queued"
        assert data["customer_id"] == str(customer_id)
        assert len(data["competitors"]) == 2
        assert len(data["priorities"]) == 2

    async def test_create_analysis_forwards_competitor_email_to_webhook(
        self, client: AsyncClient, customer_token, monkeypatch
    ):
        token, _ = customer_token
        captured = {}

        async def fake_trigger(payload):
            captured["payload"] = payload

        monkeypatch.setattr(
            "app.api.routes.analyses.trigger_analysis_webhook", fake_trigger
        )

        response = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "EmailCompetitorCompany",
                "competitors": [
                    {
                        "name": "Competitor A",
                        "website": "https://competa.com",
                        "email": "competitor.a@example.com",
                    }
                ],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 201

        competitors = response.json()["competitors"]
        assert len(competitors) == 1
        assert competitors[0]["email"] == "competitor.a@example.com"
        assert (
            captured["payload"]["competitors"][0]["email"]
            == "competitor.a@example.com"
        )

    async def test_create_analysis_survives_webhook_failure(
        self, client: AsyncClient, customer_token, monkeypatch
    ):
        token, _ = customer_token

        async def failing_trigger(payload):
            raise RuntimeError("webhook down")

        monkeypatch.setattr(
            "app.api.routes.analyses.trigger_analysis_webhook",
            failing_trigger,
        )

        response = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "WebhookFailCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        # Dispatch failure is logged but must not fail analysis creation
        assert response.status_code == 201
        assert response.json()["status"] == "queued"

    async def test_create_analysis_no_token(self, client: AsyncClient):
        response = await client.post(
            "/api/v1/analyses",
            json={"company_name": "TestCompany"},
        )
        assert response.status_code == 401

    async def test_list_analyses(self, client: AsyncClient, customer_token):
        token, customer_id = customer_token
        # Create an analysis first
        await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "ListTestCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )

        response = await client.get(
            "/api/v1/analyses",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 1
        assert len(data["items"]) >= 1
        assert data["items"][0]["customer_id"] == str(customer_id)

    async def test_list_analyses_no_token(self, client: AsyncClient):
        response = await client.get("/api/v1/analyses")
        assert response.status_code == 401

    async def test_get_analysis(self, client: AsyncClient, customer_token):
        token, customer_id = customer_token
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "GetTestCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        analysis_id = create_resp.json()["id"]

        response = await client.get(
            f"/api/v1/analyses/{analysis_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == analysis_id
        assert data["company_name"] == "GetTestCompany"

    async def test_get_analysis_not_found(self, client: AsyncClient, customer_token):
        token, _ = customer_token
        fake_id = str(uuid4())
        response = await client.get(
            f"/api/v1/analyses/{fake_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404

    async def test_customer_cannot_access_other_analysis(
        self, client: AsyncClient, customer_token, customer_token_b
    ):
        token_a, customer_id_a = customer_token
        token_b, customer_id_b = customer_token_b

        # Customer A creates an analysis
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "Company A",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token_a}"},
        )
        analysis_id_a = create_resp.json()["id"]

        # Customer B tries to access Customer A's analysis
        response = await client.get(
            f"/api/v1/analyses/{analysis_id_a}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response.status_code == 404

    async def test_list_analyses_customer_isolation(
        self, client: AsyncClient, customer_token, customer_token_b
    ):
        token_a, customer_id_a = customer_token
        token_b, customer_id_b = customer_token_b

        # Customer A creates an analysis
        await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "Company A",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token_a}"},
        )

        # Customer B creates an analysis
        await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "Company B",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token_b}"},
        )

        # Customer A should only see their own analysis
        response_a = await client.get(
            "/api/v1/analyses",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        assert response_a.status_code == 200
        for item in response_a.json()["items"]:
            assert item["customer_id"] == str(customer_id_a)

        # Customer B should only see their own analysis
        response_b = await client.get(
            "/api/v1/analyses",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert response_b.status_code == 200
        for item in response_b.json()["items"]:
            assert item["customer_id"] == str(customer_id_b)


class TestN8nCallback:
    def _make_callback_payload(
        self, analysis_id, customer_id, status="completed", report=None
    ):
        return {
            "analysis_id": str(analysis_id),
            "customer_id": str(customer_id),
            "status": status,
            "report": report or {"executive_summary": "Test report"},
            "error_message": None,
            "n8n_execution_id": "exec-123",
        }

    def _sign_payload(self, payload: dict) -> str:
        body = json.dumps(payload).encode()
        signature = generate_hmac_signature(body, settings.N8N_CALLBACK_SECRET)
        return f"sha256={signature}"

    async def test_n8n_callback_valid_hmac(
        self, client: AsyncClient, customer_token
    ):
        token, customer_id = customer_token
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "CallbackTestCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        analysis_id = create_resp.json()["id"]

        payload = self._make_callback_payload(analysis_id, customer_id, "completed")
        signature = self._sign_payload(payload)

        response = await client.post(
            "/api/v1/webhooks/n8n/callback",
            content=json.dumps(payload),
            headers={
                "X-N8N-Signature": signature,
                "Content-Type": "application/json",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"

        # Verify analysis was updated
        get_resp = await client.get(
            f"/api/v1/analyses/{analysis_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_resp.status_code == 200
        assert get_resp.json()["status"] == "completed"
        assert get_resp.json()["report"] == {"executive_summary": "Test report"}

    async def test_n8n_callback_invalid_hmac(
        self, client: AsyncClient, customer_token
    ):
        token, customer_id = customer_token
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "BadCallbackCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        analysis_id = create_resp.json()["id"]

        payload = self._make_callback_payload(analysis_id, customer_id, "failed")
        # Wrong signature
        response = await client.post(
            "/api/v1/webhooks/n8n/callback",
            content=json.dumps(payload),
            headers={
                "X-N8N-Signature": "sha256=invalidsignature",
                "Content-Type": "application/json",
            },
        )
        assert response.status_code == 401

    async def test_n8n_callback_missing_signature(
        self, client: AsyncClient, customer_token
    ):
        token, customer_id = customer_token
        create_resp = await client.post(
            "/api/v1/analyses",
            json={
                "company_name": "NoSigCompany",
                "competitors": [],
                "priorities": [],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        analysis_id = create_resp.json()["id"]

        payload = self._make_callback_payload(analysis_id, customer_id, "failed")
        response = await client.post(
            "/api/v1/webhooks/n8n/callback",
            content=json.dumps(payload),
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 401

    async def test_n8n_callback_analysis_not_found(
        self, client: AsyncClient
    ):
        # No auth token needed for webhook
        payload = self._make_callback_payload(uuid4(), uuid4(), "failed")
        signature = self._sign_payload(payload)
        response = await client.post(
            "/api/v1/webhooks/n8n/callback",
            content=json.dumps(payload),
            headers={
                "X-N8N-Signature": signature,
                "Content-Type": "application/json",
            },
        )
        assert response.status_code == 404