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
        assert client.put(
            "/profile", headers=one, json={"display_name": "A"}
        ).is_success
        assert client.get("/profile", headers=two).json() == {}
        assert client.get("/profile", headers=one).json()["display_name"] == "A"
        assert client.post("/demos", headers=one, content=b"bad").status_code == 422
        assert client.get("/history", headers=two).json() == []
        assert client.delete("/sessions/current", headers=one).is_success
        assert client.get("/profile", headers=one).status_code == 401


def test_sandbox_guard(tmp_path, monkeypatch):
    from vodcoach import billing

    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.setenv("VOD_FREE_LIMIT", "0")
    with TestClient(create_cloud(tmp_path)) as client:
        user = identity(client, "alex")
        assert client.get("/subscription", headers=user).json()["plan"] == "free"
        assert client.post("/billing/pro", headers=user).status_code == 503
        assert client.post("/coach/a/b", headers=user).status_code == 403
        assert client.get("/usage", headers=user).json()["ai"]["requests"] == 0
        assert (
            client.post(
                "/jobs", headers=user, json={"demo": "a" * 64, "player": "1"}
            ).status_code
            == 404
        )
    monkeypatch.setenv("STRIPE_PRICE_PRO", "price_local")
    sub = {
        "livemode": False,
        "status": "active",
        "items": {"data": [{"price": {"id": "price_local"}}]},
    }
    assert billing.resolve([sub])[0] == "pro"
    assert billing.resolve([{**sub, "status": "past_due"}])[0] == "free"
    assert billing.resolve([{**sub, "livemode": True}])[0] == "free"
    monkeypatch.setenv("VOD_INPUT_PER_MILLION", "1")
    monkeypatch.setenv("VOD_OUTPUT_PER_MILLION", "2")
    assert billing.cost(100, 50) == 0.0002
    assert billing.cost(None, 1) is None


def test_free_cannot_publish_private_results(tmp_path, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    with TestClient(create_cloud(tmp_path)) as client:
        user = identity(client, "testowner")
        assert (
            client.put(
                "/team", headers=user, json={"name": "Test", "members": []}
            ).status_code
            == 403
        )
        assert client.put("/team/reports/game/1", headers=user).status_code == 403
        assert client.get("/team/reports", headers=user).json() == []


def test_account_portal_is_served_only_by_service(tmp_path):
    with TestClient(create_cloud(tmp_path)) as client:
        portal = client.get("/")
        assert portal.status_code == 200 and 'id="profile"' in portal.text
        assert portal.headers["cache-control"] == "no-store"
        assert "/sessions/current" in portal.text
