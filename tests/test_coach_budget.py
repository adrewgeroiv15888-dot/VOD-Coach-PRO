import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from fastapi.testclient import TestClient
from test_service import identity

from vodcoach import billing, llm
from vodcoach.cloud import create_cloud
from vodcoach.store import Store


def db(root):
    return closing(sqlite3.connect(root / "accounts.sqlite"))


def save(root, name, match="one", **extra):
    with db(root) as con:
        uid = con.execute("SELECT id FROM users WHERE name=?", (name,)).fetchone()[0]
    store = Store(root / uid / "history.db")
    try:
        store.save(
            dict(
                match_id=match,
                steamid="1",
                player_name="demo",
                map_name="de_test",
                team_analysis=False,
                findings=[],
                role_used="auto",
                rounds=[{"round": 1, "start_tick": 0, "end_tick": 100}],
                kills=[dict(round=1, tick=50, attacker="1", victim="2", phase="round", is_duel=True)],
                players={},
                **extra,
            )
        )
    finally:
        store.close()


@pytest.fixture
def coach(tmp_path, monkeypatch):
    for k, v in {
        "ZEQUANT_STORAGE": "local",
        "VOD_DEEPSEEK_KEY": "mock-only",
        "VOD_DEEPSEEK_MODEL": "mock",
        "ZEQUANT_AI_PRICED_MODEL": "mock",
        "VOD_INPUT_PER_MILLION": "1",
        "VOD_OUTPUT_PER_MILLION": "2",
        "ZEQUANT_AI_USER_MICRO_30D": "2000000",
        "ZEQUANT_AI_GLOBAL_MICRO_30D": "4000000",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(
        billing, "subscription", lambda *a, **kw: {"features": ["ai"], "ai": 4}
    )
    calls = []

    def mock(payload, *args):
        with db(tmp_path) as con:
            assert con.execute(
                "SELECT count(*) FROM usage WHERE state='pending'"
            ).fetchone()[0]
        assert payload["max_output_tokens"] == 4096
        calls.append(payload)
        llm.usage_data.set({"prompt_tokens": 10, "completion_tokens": 2})
        return json.dumps(dict(text="mock", priorities=["cover"], references=[0]))

    monkeypatch.setattr(llm, "_cloud_text", mock)
    with TestClient(create_cloud(tmp_path)) as c:
        users = [identity(c, name) for name in ("alpha", "beta")]
        for name in ("alpha", "beta"):
            save(tmp_path, name)
            save(tmp_path, name, "two")
    return users, calls


def post(c, h, match="one", key="original"):
    return c.post(f"/coach/{match}/1", headers={**h, "Idempotency-Key": key})


@pytest.mark.parametrize("global_limit", [True, False])
def test_atomic_limits_and_free_hit(tmp_path, coach, monkeypatch, global_limit):
    (a, b), calls = coach
    if global_limit:
        monkeypatch.setenv("ZEQUANT_AI_GLOBAL_REQUESTS_30D", "1")
    else:
        monkeypatch.setattr(
            billing, "subscription", lambda *a, **kw: {"features": ["ai"], "ai": 1}
        )
    args = [(a, "one", "first-key"), (b if global_limit else a, "two", "second-key")]
    with TestClient(create_cloud(tmp_path)) as c, ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda x: post(c, *x), args))
        assert sorted(r.status_code for r in results) == [200, 429]
        h, m, k = args[next(i for i, r in enumerate(results) if r.is_success)]
        monkeypatch.delenv("VOD_DEEPSEEK_KEY")
        assert post(c, h, m, "another-key").json()["cache_hit"]
        ai = c.get("/usage", headers=h).json()["ai"]
        assert ai["requests"] == 1 and ai["budget_micro"] == 14
        assert len(calls) == 1


def test_unknown_usage_persists_and_slot_releases(tmp_path, coach, monkeypatch):
    (a, b), calls = coach
    monkeypatch.setenv("ZEQUANT_AI_SLOTS", "1")
    started = threading.Event()
    release = threading.Event()
    original = llm._cloud_text

    def failure(*args):
        started.set()
        release.wait(5)
        raise TimeoutError("private")

    monkeypatch.setattr(llm, "_cloud_text", failure)
    with TestClient(create_cloud(tmp_path)) as c, ThreadPoolExecutor(1) as pool:
        task = pool.submit(post, c, a)
        try:
            assert started.wait(4)
            assert post(c, b).status_code == 429
            assert post(c, a, key="second-key").status_code == 409
        finally:
            release.set()
        assert task.result().status_code == 502
        ai = c.get("/usage", headers=a).json()["ai"]
        assert ai["estimated_cost"] is None and ai["budget_micro"] > 260000
        monkeypatch.setattr(llm, "_cloud_text", original)
        assert post(c, b).status_code == 200
    with TestClient(create_cloud(tmp_path)) as c:
        assert post(c, a).status_code == 409
        assert post(c, b).json()["cache_hit"]
        assert len(calls) == 1


@pytest.mark.parametrize(
    "env,value,code",
    [
        ("VOD_INPUT_PER_MILLION", "NaN", 503),
        ("ZEQUANT_AI_PRICED_MODEL", "other", 503),
        ("ZEQUANT_AI_GLOBAL_MICRO_30D", "1", 429),
        ("ZEQUANT_AI_USER_TOKENS_30D", "1", 429),
    ],
)
def test_refuse_before_provider(tmp_path, coach, monkeypatch, env, value, code):
    (a, _), calls = coach
    monkeypatch.setenv(env, value)
    with TestClient(create_cloud(tmp_path)) as c:
        assert post(c, a).status_code == code
        assert not calls and c.get("/usage", headers=a).json()["ai"]["requests"] == 0


def test_db_failure_and_restart(tmp_path, coach):
    (a, b), calls = coach
    with TestClient(create_cloud(tmp_path)) as c, db(tmp_path) as con:
        con.execute(
            "CREATE TRIGGER stop BEFORE INSERT ON usage BEGIN SELECT RAISE(ABORT,'disk fault'); END"
        )
        assert post(c, a).status_code == 503 and not calls
        con.execute("DROP TRIGGER stop")
        con.execute(
            "CREATE TRIGGER stop BEFORE UPDATE ON usage BEGIN SELECT RAISE(ABORT,'disk fault'); END"
        )
        assert post(c, a).status_code == 503 and len(calls) == 1
        con.execute("DROP TRIGGER stop")
    with TestClient(create_cloud(tmp_path)) as c:
        assert post(c, a).status_code == 409
        assert post(c, b).status_code == 200 and len(calls) == 2


def test_prompt_change_after_reimport(tmp_path, coach):
    (a, _), calls = coach
    with TestClient(create_cloud(tmp_path)) as c:
        assert post(c, a).is_success
        save(tmp_path, "alpha", personal_stats={"adr": 80})
        assert post(c, a).status_code == 409
        assert not post(c, a, key="second-key").json()["cache_hit"]
        save(
            tmp_path,
            "alpha",
            personal_stats={"adr": 80},
            decisions=[{}] * 24 + [{"tick": 100}],
        )
        assert not post(c, a, key="third-key").json()["cache_hit"]
        save(tmp_path, "alpha", postplants=[{"comment": "x" * 300000}])
        assert post(c, a, key="fourth-key").status_code == 413
        assert len(calls) == 3


@pytest.mark.parametrize("usage", [None, {"prompt_tokens": 2, "completion_tokens": 5000}])
def test_unconfirmed_spend_is_never_zero(tmp_path, coach, monkeypatch, usage):
    (a, _), calls = coach

    def missing(*args):
        calls.append(1)
        llm.usage_data.set(usage)
        return '{"text":"mock","priorities":["cover"],"references":[0]}'

    monkeypatch.setattr(llm, "_cloud_text", missing)
    with TestClient(create_cloud(tmp_path)) as c:
        assert post(c, a).status_code == 502
        assert post(c, a, key="another-key").status_code == 409
        ai = c.get("/usage", headers=a).json()["ai"]
        assert ai["estimated_cost"] is None and ai["budget_tokens"] > 260000
        assert len(calls) == 1


def test_unanchored_or_partial_no_spend(tmp_path, coach):
    (a, _), calls = coach
    with TestClient(create_cloud(tmp_path)) as c:
        save(tmp_path, "alpha", warnings=["Не удалось загрузить телеметрию результата"])
        assert post(c, a).status_code == 409
        save(tmp_path, "alpha", warnings=[])
        assert post(c, a).is_success
        assert len(calls) == 1
