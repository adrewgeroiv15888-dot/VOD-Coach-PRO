import secrets

from fastapi.testclient import TestClient

from vodcoach.cloud import create_cloud


def identity(client, name):
    payload = dict(username=name, password=secrets.token_urlsafe(24))
    assert client.post("/accounts", json=payload).status_code == 201
    token = client.post("/sessions", json=payload).json()["token"]
    return {"Authorization": "Bearer " + token, "Idempotency-Key": secrets.token_hex(8)}


def test_isolated_accounts(tmp_path):
    with TestClient(create_cloud(tmp_path)) as client:
        one, two = identity(client, "alice"), identity(client, "bob")
        assert client.get("/profile").status_code in (401, 403)
        assert client.put("/profile", headers=one, json={"display_name":"A"}).is_success
        assert client.get("/profile", headers=two).json() == {}
        assert client.get("/profile", headers=one).json()["display_name"] == "A"
        assert client.post("/demos", headers=one, content=b"bad").status_code == 422
        assert client.get("/history", headers=two).json() == []
        assert client.delete("/sessions/current", headers=one).is_success
        assert client.get("/profile", headers=one).status_code == 401
