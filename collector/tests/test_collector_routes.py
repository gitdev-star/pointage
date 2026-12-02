# test_collector_routes.py: smoke tests for the collector service
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "collector"}


def test_delete_user_rejects_invalid_service_key():
    with patch("app.routers.device_admin_routes.delete_user_from_all_devices") as mock_delete:
        response = client.delete("/devices/users/3445", headers={"X-Service-Key": "wrong-key"})
    assert response.status_code == 403
    mock_delete.assert_not_called()


async def test_adms_handshake_without_known_device(test_client):
    response = await test_client.get("/iclock/cdata", params={"SN": "UNKNOWN", "options": "all"})
    assert response.status_code == 200
    assert "ATTLOGStamp=None" in response.text
