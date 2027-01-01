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
