from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store


def test_pro_knowledge_api_and_dashboard(tmp_path):
    client = TestClient(create_app(Store(tmp_path / "store.sqlite"), captain_owner=True))
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="page-knowledge"' in page.text
    assert "/pro-knowledge.js" not in page.text
    script = client.get("/pro-knowledge.js")
    assert script.status_code == 200
    assert "Импортировать демки" in script.text
    status = client.get("/api/pro-knowledge")
    assert status.status_code == 200
    data = status.json()
    assert data["demos"] == 0
    assert data["episodes"] == 0
    assert data["demo_dir"].endswith("pro_demos")
    assert client.get("/api/pro-knowledge/episodes").json() == []
    assert client.post("/api/pro-knowledge/similar", json={"context": {"map": "de_mirage"}}).status_code == 200
    assert client.post("/api/pro-knowledge/import", json={}).status_code == 400
    assert client.post("/api/open-folder", json={"name": "pro_demos"}).status_code == 200


def test_pro_knowledge_javascript_syntax():
    import shutil
    import subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        return
    script = Path(__file__).parent.parent / "vodcoach" / "web" / "pro_knowledge.js"
    checked = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
    assert checked.returncode == 0, checked.stderr
