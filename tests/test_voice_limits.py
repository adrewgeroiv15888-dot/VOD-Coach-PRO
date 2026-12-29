import hashlib
import io
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vodcoach import asset_limits, server, voice_cache
from vodcoach.store import Store

API = "/api/3d-viewer/voice"
MID = hashlib.sha1(b"fixture").hexdigest()[:16]
SID = "76561198000000000"
TRACK = f"{API}/{MID}/{SID}"


def silent():
    data = io.BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, 48000, 0, "NONE", "NONE"))
        stream.writeframes(bytes(48))
    return data.getvalue()


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.delenv("VODCOACH_CSGOVE", raising=False)
    source = tmp_path / "input.dem"
    source.write_bytes(b"fixture")
    exe = tmp_path / "data/voice-extractor/csgove.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    with TestClient(server.create_app(Store(tmp_path / "db.sqlite"))) as c:
        yield (
            c,
            tmp_path / "data/3d_voice" / MID,
            {"path": str(source), "match_id": MID},
        )


@pytest.mark.parametrize(
    "mode,code",
    [
        ("stdout", 413),
        ("stderr", 413),
        ("timeout", 504),
        ("shutdown", 503),
        ("disk", 507),
        ("truncated", 422),
        ("duplicate", 422),
        ("malformed", 422),
        ("count", 413),
        ("size", 413),
        ("total", 413),
        ("ambiguous", 422),
        ("publish", 507),
        ("failure", 422),
    ],
)
def test_failure_preserves_private_files_and_allows_retry(
    local, monkeypatch, mode, code
):
    client, root, body = local
    before = Path(body["path"]).read_bytes()
    foreign = root.parent / "unrelated"
    foreign.mkdir(parents=True)
    (foreign / "keep").touch()
    popen = subprocess.Popen
    collect = asset_limits.collect
    children = []
    stops = []

    def launch(args, **kw):
        assert args[1:4] == ["-mode", "split-full", "-output"]
        stage = Path(args[4])
        wav = stage / f"player_{SID}.wav"
        wav.write_bytes(silent())
        if mode == "truncated":
            wav.write_bytes(silent()[:-1])
        if mode == "malformed":
            wav.write_bytes(b"RIFF" + bytes(44))
        if mode == "ambiguous":
            wav.rename(stage / f"{SID}_{SID}.wav")
        if mode == "duplicate":
            (stage / f"{SID}.wav").write_bytes(silent())
        script = {
            "stdout": "import os,time;os.write(1,bytes(4096));time.sleep(6)",
            "stderr": "import os,time;os.write(2,bytes(4096));time.sleep(6)",
            "timeout": "import time;time.sleep(6)",
            "shutdown": "import time;time.sleep(6)",
            "failure": "raise SystemExit(1)",
        }.get(mode, "pass")
        child = popen([sys.executable, "-c", script], **kw)
        children.append(child)
        return child

    def bounded(proc, args, timeout, shutdown, check):
        assert timeout == 900
        if mode == "shutdown":
            stops.append(shutdown)
            shutdown.set()
        return collect(proc, args, 0.05 if mode == "timeout" else 3, shutdown, check)

    def disk(*args):
        if mode == "disk" and children:
            raise OSError("full")

    monkeypatch.setattr(server.subprocess, "Popen", launch)
    monkeypatch.setattr(asset_limits, "collect", bounded)
    monkeypatch.setattr(asset_limits, "LOG_BYTES", 1024)
    monkeypatch.setattr(voice_cache, "require_disk", disk)
    with monkeypatch.context() as patch:
        for name, attr in [
            ("count", "MAX_TRACKS"),
            ("size", "TRACK_BYTES"),
            ("total", "SET_BYTES"),
        ]:
            if mode == name:
                patch.setattr(voice_cache, attr, 0)
        if mode == "publish":
            rename = Path.rename

            def fail(path, dest):
                if dest == root:
                    assert (path / "complete.json").exists()
                    raise OSError("publish")
                return rename(path, dest)

            patch.setattr(Path, "rename", fail)
        result = client.post(API, json=body)
        for stop in stops:
            stop.clear()
        assert result.status_code == code, result.text
    assert all(
        p.poll() is not None and p.stdout.closed and p.stderr.closed for p in children
    )
    assert list(root.parent.iterdir()) == [foreign]
    assert (foreign / "keep").is_file() and Path(body["path"]).read_bytes() == before
    assert client.get(TRACK).status_code == 404
    mode = "retry"
    assert client.post(API, json=body).json()["status"] == "ready"
    assert client.get(TRACK).content == silent()
    assert client.post(API, json=body).json()["match_id"] == MID
    assert len(children) == 2


@pytest.mark.parametrize(
    "bad",
    ["size", "manifest", "hardlink", "duplicate", "truncated", "redirect", "directory"],
)
def test_cache_fail_closed(local, monkeypatch, bad):
    client, root, body = local
    root.mkdir(parents=True)
    marker = root / "complete.json"
    marker.write_text(json.dumps([SID]))
    wav = root / f"{SID}.wav"
    wav.write_bytes(silent())
    other = root.parent / "private"
    other.write_bytes(silent())
    if bad == "manifest":
        marker.write_bytes(b" " * 4097)
    if bad == "duplicate":
        marker.write_text(json.dumps([SID, SID]))
    if bad == "size":
        monkeypatch.setattr(voice_cache, "SET_BYTES", len(silent()))
    if bad == "hardlink":
        wav.unlink()
        os.link(other, wav)
    if bad == "truncated":
        wav.write_bytes(silent()[:-2])
    if bad in ("redirect", "directory"):
        target = wav if bad == "redirect" else root
        saved = root.parent / "saved"
        target.rename(saved)
        try:
            target.symlink_to(
                other if bad == "redirect" else saved,
                target_is_directory=bad == "directory",
            )
        except OSError:
            pytest.skip("symlinks unavailable")
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected CLI")
    )
    assert client.post(API, json=body).status_code == 409
    assert client.get(TRACK).status_code == 404
    assert other.read_bytes() == silent()


def test_no_implicit_download_or_remote_access(local, monkeypatch):
    client, root, body = local
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected CLI")
    )
    assert client.post(API, json={**body, "match_id": "0" * 16}).status_code == 409
    for route in [
        client.post(API, json=body, headers={"Sec-Fetch-Site": "cross-site"}),
        client.get(TRACK, headers={"Sec-Fetch-Site": "cross-site"}),
    ]:
        assert route.status_code == 403
    (root.parents[1] / "voice-extractor/csgove.exe").unlink()
    assert client.post(API, json=body).json()["status"] == "extractor_missing"
    assert not root.exists()


def test_empty_result_is_committed_once(local, monkeypatch):
    client, root, body = local
    popen = subprocess.Popen
    calls = []

    def launch(args, **kw):
        calls.append(args[2])
        return popen([sys.executable, "-c", "pass"], **kw)

    monkeypatch.setattr(subprocess, "Popen", launch)
    result = client.post(API, json=body)
    assert result.json() == {"match_id": MID, "status": "no_voice", "tracks": []}
    assert result.headers["cache-control"] == "no-store"
    assert (root / "complete.json").read_bytes() == b"[]"
    assert client.post(API, json=body).json() == result.json()
    assert calls == ["split-full"]
