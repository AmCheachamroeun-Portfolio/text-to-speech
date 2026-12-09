from fastapi.testclient import TestClient


def test_health_and_openapi(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    spec = client.get("/api/openapi.json").json()
    assert len(spec["paths"]) > 60
