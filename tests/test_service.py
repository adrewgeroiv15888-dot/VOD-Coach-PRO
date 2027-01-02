import secrets

from fastapi.testclient import TestClient

from vodcoach.cloud import create_cloud


def identity(client, name):
    payload = {"username": name, "password": secrets.token_urlsafe(24)}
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


def test_sandbox_notices_invalidate_only_matching_customer(tmp_path, monkeypatch):
    import hashlib
    import hmac
    import json
    import sqlite3
    import time

    secret = "whsec_" + secrets.token_hex(16)
    for k, v in {
        "STRIPE_SECRET_KEY": "sk_test_" + secrets.token_hex(12),
        "STRIPE_WEBHOOK_SECRET": secret,
        "STRIPE_PRICE_PRO": "price_one",
        "STRIPE_PRICE_TEAM": "price_two",
        "VOD_BILLING_RETURN": "https://example.invalid",
    }.items():
        monkeypatch.setenv(k, v)

    with (
        TestClient(create_cloud(tmp_path)) as client,
        sqlite3.connect(tmp_path / "accounts.sqlite") as db,
    ):
        db.executemany(
            "INSERT INTO billing(owner,customer,updated) VALUES(?,?,1)",
            [("a", "cus_a"), ("b", "cus_b")],
        )
        db.commit()

        def dispatch(live=False, offset=0):
            body = json.dumps(
                {
                    "livemode": live,
                    "id": "evt_local",
                    "type": "invoice.payment_failed",
                    "data": {"object": {"customer": "cus_a"}},
                }
            ).encode()
            stamp = str(int(time.time()) + offset)
            sig = hmac.new(
                secret.encode(), stamp.encode() + b"." + body, hashlib.sha256
            ).hexdigest()
            return client.post(
                "/webhooks/stripe",
                content=body,
                headers={"Stripe-Signature": f"t={stamp},v1={sig}"},
            )

        assert client.post("/webhooks/stripe", content=b"{}").status_code == 400
        assert (
            dispatch(True).status_code == 400
            and dispatch(offset=-601).status_code == 400
        )
        assert dispatch().status_code == 200
        assert dict(db.execute("SELECT owner,updated FROM billing")) == {"a": 0, "b": 1}
        db.execute("UPDATE billing SET updated=2")
        db.commit()
        assert dispatch().status_code == 200
        assert dict(db.execute("SELECT owner,updated FROM billing")) == {"a": 2, "b": 2}


def test_team_membership_and_revocation_after_expiry(tmp_path, monkeypatch):
    import sqlite3
    import time

    from vodcoach.store import Store

    for k, v in {
        "STRIPE_SECRET_KEY": "sk_test_" + secrets.token_hex(16),
        "STRIPE_PRICE_PRO": "price_one",
        "STRIPE_PRICE_TEAM": "price_two",
        "VOD_BILLING_RETURN": "https://example.invalid",
    }.items():
        monkeypatch.setenv(k, v)
    with (
        TestClient(create_cloud(tmp_path)) as client,
        sqlite3.connect(tmp_path / "accounts.sqlite") as db,
    ):
        owner = identity(client, "captain")
        member = identity(client, "teammate")
        outside = identity(client, "unrelated")
        uid = db.execute("SELECT id FROM users WHERE name='captain'").fetchone()[0]
        db.execute(
            "INSERT INTO billing(owner,customer,tier,status,updated) VALUES(?,?,?,?,?)",
            (uid, "cus_sandbox", "team", "active", time.time()),
        )
        db.commit()
        client.get("/history", headers=owner).raise_for_status()
        (tmp_path / uid).mkdir(exist_ok=True)
        store = Store(tmp_path / uid / "history.db")
        store.save(
            {
                "match_id": "match",
                "steamid": "1",
                "map_name": "de_mirage",
                "player_name": "Player",
                "role_used": "auto",
                "team_analysis": True,
                "findings": [],
                "personal_stats": {"kd": 1.5},
                "chat_events": [{"text": "private"}],
            }
        )
        store.close()
        team = {"name": "Test", "members": ["teammate"]}
        client.put("/team", json=team, headers=owner).raise_for_status()
        assert client.get("/team", headers=owner).json()["members"] == ["teammate"]
        path = "/team/reports/match/1"
        client.put(path, headers=owner).raise_for_status()
        report = client.get("/team/reports", headers=member).json()[0]["report"]
        assert report["statistics"]["kd"] == 1.5 and "chat_events" not in report
        assert not client.get("/team/reports", headers=outside).json()
        assert not client.get("/team", headers=member).json()["published"]
        client.put(
            "/team", json={**team, "members": []}, headers=owner
        ).raise_for_status()
        assert not client.get("/team/reports", headers=member).json()
        db.execute("UPDATE billing SET tier='free', status='canceled'")
        db.commit()
        assert client.put(path, headers=owner).status_code == 403
        client.delete(path, headers=owner).raise_for_status()
        assert not client.get("/team", headers=owner).json()["published"]


def test_upload_quota_is_per_account_deduplicated_and_reclaimable(
    tmp_path, monkeypatch
):
    header = b"PBDEMS2\0"
    monkeypatch.setenv("VOD_UPLOAD_QUOTA_BYTES", str(len(header) + 1))
    with TestClient(create_cloud(tmp_path)) as client:
        owner = identity(client, "uploadtest")
        other = identity(client, "someoneelse")

        def upload(tail):
            return client.post("/demos", headers=owner, content=header + tail)

        original = upload(b"a").json()["demo"]
        assert upload(b"a").json()["demo"] == original
        assert upload(b"b").status_code == 429
        assert not client.get("/demos", headers=other).json()["files"]
        assert client.delete("/demos/" + original, headers=other).status_code == 404
        assert client.get("/demos", headers=owner).json()["files"][0]["id"] == original
        client.delete("/demos/" + original, headers=owner).raise_for_status()
        assert upload(b"b").is_success
