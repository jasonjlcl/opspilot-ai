import pytest
from httpx import ASGITransport, AsyncClient

from opspilot.api import app
from opspilot.delivery import DEMO_QUESTION

DELIVERY_URL = "/api/v1/analysis/delivery"
pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(anyio_backend):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as session:
        yield session


async def test_http_response_contains_only_the_query_evidence_and_aggregates(client):
    response = await client.post(DELIVERY_URL, json={"question": DEMO_QUESTION})

    assert response.status_code == 200
    result = response.json()
    assert result["change_pp"] == -7.0
    assert result["evidence"]["dataset"] == "harbor-finch-v1"
    assert result["evidence"]["scope"] == ["north", "east", "west"]
    assert "WHERE org_id = :organization" in result["evidence"]["query"]
    assert "shipment_id" not in response.text


@pytest.mark.parametrize("actor", ["administrator", "missing-fixture", "east-analyst"])
async def test_forbidden_http_requests_do_not_return_evidence(client, actor):
    response = await client.post(
        DELIVERY_URL,
        headers={"X-OpsPilot-Actor": actor},
        json={"question": "Compare North Hub on-time delivery in November and December."},
    )

    assert response.status_code == 403
    assert set(response.json()) == {"detail"}


@pytest.mark.parametrize("body", [
    {"question": "  "},
    {"question": "x" * 501},
    {"question": DEMO_QUESTION, "organization": "decoy-logistics"},
])
async def test_request_body_is_bounded_and_cannot_set_organization(client, body):
    response = await client.post(DELIVERY_URL, json=body)
    assert response.status_code == 422


async def test_public_host_is_rejected(client):
    response = await client.get("/api/v1/health", headers={"Host": "untrusted.example"})
    assert response.status_code == 400
