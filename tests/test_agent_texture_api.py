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


def test_repaired_shared_materials_invalidate_export(tmp_path):
    from vodcoach.replay_cache import shared_vpk_identity

    (tmp_path / "pak01_dir.vpk").write_bytes(b"index")
    partial = shared_vpk_identity(tmp_path)
    (tmp_path / "match.dem").touch()
    assert shared_vpk_identity(tmp_path) == partial
    archive = tmp_path / "pak01_386.vpk"
    archive.write_bytes(b"materials")
    restored = shared_vpk_identity(tmp_path)
    assert restored != partial
    archive.write_bytes(b"updated materials")
    assert shared_vpk_identity(tmp_path) != restored


def test_onefile_extraction_directory_does_not_invalidate_local_exports(tmp_path, monkeypatch):
    from vodcoach import replay_cache

    pak = tmp_path / "Steam Library" / "game" / "csgo" / "pak01_dir.vpk"
    pak.parent.mkdir(parents=True)
    pak.write_bytes(b"index")
    monkeypatch.setattr(replay_cache.sys, "frozen", True, raising=False)

    def launch(tag, content):
        bundle = tmp_path / tag
        tool = bundle / "tools" / "source2viewer" / "Source2Viewer-CLI.exe"
        tool.parent.mkdir(parents=True)
        tool.write_bytes(content)
        monkeypatch.setattr(replay_cache.sys, "_MEIPASS", str(bundle), raising=False)
        return replay_cache.export_cache_key(pak)

    first = launch("_MEI001", b"extractor")
    assert launch("_MEI002", b"extractor") == first
    assert launch("_MEI003", b"new-build") != first
