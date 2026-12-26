from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store


def test_agent_png_sidecars(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    key = "v4-" + "0" * 20
    folder = tmp_path / "data" / "3d_agents" / key
    folder.mkdir(parents=True)
    name = "ctm_sas_body_ao_psd_4476562_orm_3786509641.png"
    data = b"\x89PNG\r\n\x1a\n"
    (folder / name).write_bytes(data)
    (folder / "invalid.png").write_text("not a PNG")
    with TestClient(create_app(Store(tmp_path / "store.sqlite"))) as client:
        url = f"/api/3d-viewer/agents/{key}/"
        response = client.get(url + name)
        assert response.status_code == 200 and response.content == data
        assert response.headers["content-type"] == "image/png"
        assert client.get(url + "missing.png").status_code == 404
        assert client.get(url + "invalid.png").status_code == 404
        assert client.get(url + "config.json").status_code == 400
        assert client.get(url + "ct_physics.glb").status_code == 400
