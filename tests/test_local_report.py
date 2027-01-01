from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store


def test_browser_report_is_read_only_static_shell(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    with TestClient(create_app(Store(tmp_path / "local.db"))) as client:
        page = client.get("/local-report/")
        assert page.status_code == 200
        assert "connect-src 'none'" in page.headers["content-security-policy"]
        assert client.get("/Aqviro-logo.png").status_code == 200
        for name in ("", "report.css", "report.js"):
            path = "/local-report/" + name
            result = client.get(path)
            assert result.status_code == 200
            assert "no-store" in result.headers["cache-control"]
            for forbidden in ("/api/", "captain", "localStorage", "fetch("):
                assert forbidden not in result.text
            assert client.post(path).status_code in (403, 405)
        assert client.get("/local-report/other").status_code == 404
        monkeypatch.setattr("vodcoach.server.web_dir", lambda: tmp_path / "empty-web")
        assert client.get("/3d-viewer/").status_code == 503


def test_reader_bundle_is_closed_and_reproducible(tmp_path):
    import base64
    import hashlib

    import pytest

    from tools.local_report_bundle import INDEX, PINS, WEB, archive, assets, verify

    for name in PINS:
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes((WEB / name).read_bytes())
    (tmp_path / "local-report" / "private.aqreport").write_bytes(b"private")
    files = assets(tmp_path)
    assert len(files) == 4
    html = files[INDEX].decode()
    assert "connect-src 'none'" in html
    for name, data in files.items():
        if name == INDEX:
            continue
        sha = hashlib.sha256(data)
        assert sha.hexdigest() in name and sha.hexdigest() in html
        if not name.endswith(".png"):
            assert 'integrity="sha256-' + base64.b64encode(sha.digest()).decode() + '"' in html
    expected = archive(files)
    path = tmp_path / "reader.zip"
    path.write_bytes(archive(assets()))
    verify(path, expected)
    for bad in (expected + b"x", archive({**files, "extra": b"x"}), archive({**files, INDEX: b"old"})):
        path.write_bytes(bad)
        with pytest.raises(ValueError):
            verify(path, expected)
    (tmp_path / INDEX).write_bytes(b"unreviewed")
    with pytest.raises(ValueError):
        assets(tmp_path)
