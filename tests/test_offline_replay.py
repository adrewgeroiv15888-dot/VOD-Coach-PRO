import hashlib
import http.client
import socket
from urllib.parse import urlsplit

import pytest

from vodcoach import __main__ as launcher
from vodcoach import offline_replay as replay


def test_standalone_command_requires_allowed_browser(monkeypatch):
    calls = []
    monkeypatch.setattr(replay, "serve", calls.append)
    monkeypatch.delenv("VODCOACH_REQUIRE_WEBVIEW", raising=False)
    assert launcher.main(["replay"]) == 0
    monkeypatch.setenv("VODCOACH_REQUIRE_WEBVIEW", "1")
    with pytest.raises(SystemExit):
        launcher.main(["replay"])
    assert calls == [launcher._browser_window]


def test_serve_only_verified_bytes_and_release_on_exception(tmp_path, monkeypatch):
    monkeypatch.setattr(replay.sys, "frozen", True, raising=False)
    monkeypatch.setattr(replay.sys, "_MEIPASS", str(tmp_path), raising=False)
    folder = tmp_path / "offline"
    folder.mkdir()
    page = folder / replay.NAME
    data = b'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'">'
    monkeypatch.setattr(replay, "SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(replay, "SIZE", len(data))
    with pytest.raises(ValueError):
        replay.serve(None)
    page.write_bytes(data[:-1] + b"!")
    with pytest.raises(ValueError):
        replay.serve(None)
    page.write_bytes(data)
    (folder / "private.dem").write_bytes(b"private")
    ports = []

    def check(url, port):
        ports.append(port)
        page.write_bytes(b"changed")
        assert url == f"http://127.0.0.1:{port}/{replay.NAME}"
        for path, status in [(urlsplit(url).path, 200), ("/private.dem", 404), ("/", 404)]:
            with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
                sock.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
                response = http.client.HTTPResponse(sock)
                response.begin()
                assert response.status == status
                assert response.read() == (data if status == 200 else b"")
        raise RuntimeError("controller closed")

    with pytest.raises(RuntimeError, match="controller closed"):
        replay.serve(check)
    with socket.socket() as sock:
        sock.settimeout(3)
        assert sock.connect_ex(("127.0.0.1", ports[0])) != 0
