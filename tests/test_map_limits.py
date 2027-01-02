import io
import threading
import time
from pathlib import Path

import pytest
import test_tactical_refresh
from test_tactical_refresh import export

from vodcoach import asset_limits as limits
from vodcoach import replay_cache, server

local = test_tactical_refresh.local
API = "/api/3d-viewer/map"
BODY = {"map_name": "de_nuke"}


def wait(client, job, name="de_nuke"):
    for _ in range(150):
        status = client.get(f"{API}/{name}/{job}").json()
        if status["status"] != "preparing":
            return status
        time.sleep(0.01)
    pytest.fail("map worker did not finish")


class Process:
    def __init__(self, args, **kwargs):
        self.stage = Path(args[args.index("-o") + 1])
        self.stdout, self.stderr = io.BytesIO(), io.BytesIO()
        self.returncode = 0

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9

    terminate = kill

    def wait(self, timeout):
        return self.returncode


@pytest.mark.parametrize(
    "mode,detail",
    [
        ("stdout", "stdout"),
        ("stderr", "stderr"),
        ("disk", "места"),
        ("size", "2 ГиБ"),
        ("files", "файлов"),
        ("json", "glTF"),
        ("broken", "glTF"),
        ("partial", "tile.png"),
        ("normalize", "места"),
        ("timeout", "время"),
        ("cache", "Кэш карт"),
        ("publish", "места"),
    ],
)
def test_export_failure_keeps_previous_url_and_retries(
    local, monkeypatch, mode, detail
):
    _, client, root, vpk = local
    key = replay_cache.export_cache_key(vpk)
    old = export(root, key)
    cached = client.post(API, json=BODY).json()
    before = old.read_bytes()
    vpk.write_bytes(b"updated")
    calls = []

    def launch(args, **kw):
        child = Process(args, **kw)
        calls.append(child)
        stage = child.stage
        scene = stage / "maps/de_nuke.gltf"
        scene.parent.mkdir()
        scene.write_bytes(before.replace(b"tile.png", b"materials/tile.png"))
        (stage / "materials").mkdir()
        if mode != "partial":
            (stage / "materials/tile.png").write_bytes(b"fixture")
        if mode in ("stdout", "stderr"):
            setattr(child, mode, io.BytesIO(bytes(1025)))
        if mode == "broken":
            scene.write_bytes(b"{")
        if mode == "timeout":
            child.returncode = None
        return child

    def disk(temp, incoming):
        if (
            (mode == "disk" and calls)
            or (mode == "normalize" and incoming == limits.GLTF_BYTES)
            or (mode == "publish" and (temp / "export/.extraction-complete").exists())
        ):
            raise OSError("no space")

    monkeypatch.setattr(server.subprocess, "Popen", launch)
    monkeypatch.setattr(limits, "require_disk", disk)
    with monkeypatch.context() as patch:
        patch.setattr(limits, "LOG_BYTES", 1024)
        if mode == "timeout":
            collect = limits.collect
            patch.setattr(
                limits, "collect", lambda p, a, t, s, c: collect(p, a, 0, s, c)
            )
        if mode == "size":
            patch.setattr(limits, "MAP_BYTES", 32)
        if mode == "files":
            patch.setattr(limits, "MAP_ENTRIES", 2)
        if mode == "json":
            patch.setattr(limits, "GLTF_BYTES", 16)
        if mode == "cache":
            patch.setattr(limits, "MAP_CACHE_BYTES", 1)
        job = client.post(API, json=BODY).json()["job_id"]
        failure = wait(client, job)
        assert failure["status"] == "error" and detail in failure["error"]
        assert len(calls) == int(mode != "cache")
        assert all(
            p.poll() is not None and p.stdout.closed and p.stderr.closed for p in calls
        )
    assert list(root.iterdir()) == [old.parents[1]]
    assert client.get(cached["url"]).content == before
    assert client.post(API + "?status_only=true", json=BODY).json()["status"] == "error"
    mode = "retry"
    assert client.post(API, json=BODY).json()["job_id"] == job
    ready = wait(client, job)
    assert ready["status"] == "ready"
    assert (
        client.get(ready["url"]).json()["images"][0]["uri"] == "../materials/tile.png"
    )
    assert client.get(cached["url"]).content == before
    assert client.post(API, json=BODY).json() == ready


def test_queue_dedup_shutdown_and_unpublished_files(local, monkeypatch):
    _, client, root, vpk = local
    for name in ("de_test", "de_other"):
        (vpk.parent / f"{name}.vpk").touch()
    started = threading.Event()
    calls = []

    def launch(args, **kw):
        child = Process(args, **kw)
        calls.append(child)
        child.returncode = None
        (child.stage / "private").write_bytes(b"not published")
        started.set()
        return child

    monkeypatch.setattr(server.subprocess, "Popen", launch)
    with client:
        first = client.post(API, json=BODY).json()
        assert started.wait(2)
        assert client.post(API, json=BODY).json() == first
        assert (
            client.post(API, json={"map_name": "de_test"}).json()["status"]
            == "preparing"
        )
        assert client.post(API, json={"map_name": "de_other"}).status_code == 429
        assert (
            client.get(f"{API}s/de_nuke/{first['job_id']}/private").status_code == 404
        )
        assert (
            client.get(
                f"{API}s/de_nuke/{calls[0].stage.parent.name}/export/private"
            ).status_code
            == 400
        )
    assert len(calls) == 1 and calls[0].poll() is not None
    assert not list(root.glob(".map-*"))


def test_uncommitted_and_redirected_assets(local, tmp_path):
    _, client, root, vpk = local
    key = replay_cache.export_cache_key(vpk)
    scene = export(root, key)
    marker = root / key / ".extraction-complete"
    marker.unlink()
    url = f"{API}s/de_nuke/{key}/maps/tile.png"
    assert client.get(url).status_code == 404
    marker.write_text("de_nuke")
    target = scene.parent / "tile.png"
    target.unlink()
    try:
        target.symlink_to(vpk)
    except OSError:
        pytest.skip("symlinks unavailable")
    assert client.get(url).status_code == 404
    assert replay_cache.current_scene("de_nuke") is None
    assert vpk.exists()


def test_existing_scene_limit_before_json_and_after_normalization(local, monkeypatch):
    _, client, root, vpk = local
    key = replay_cache.export_cache_key(vpk)
    scene = export(root, key)
    before = scene.read_bytes()
    monkeypatch.setattr(limits, "GLTF_BYTES", len(before) - 1)
    assert client.post(API + "?status_only=true", json=BODY).json()["status"] == "error"
    with pytest.raises(ValueError, match="лимит"):
        replay_cache.normalize_export_paths(scene)
    assert scene.read_bytes() == before
    resource = "a " * 25 + ".png"
    (scene.parent / resource).touch()
    scene.write_bytes(b'{"images":[{"uri":"' + resource.encode() + b'"}]}')
    original = scene.read_bytes()
    monkeypatch.setattr(limits, "GLTF_BYTES", len(original) + 1)
    with pytest.raises(ValueError, match="лимит"):
        replay_cache.normalize_export_paths(scene)
    assert scene.read_bytes() == original
