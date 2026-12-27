import math

import pytest
from fastapi.testclient import TestClient

from vodcoach.server import create_app
from vodcoach.store import Store
from vodcoach.viewmodel import decode, rotation


@pytest.mark.parametrize("index", range(4))
def test_largest_component(index):
    q = rotation([16384 | ((index >> 1) << 15), 16384 | ((index & 1) << 15), 16384])
    assert q[index] > 0.9999
    assert math.isclose(sum(v * v for v in q), 1)


def test_clip_offsets_are_words_and_ignore_secondary_skeleton():
    data = """m_flDuration = 1.0
m_compressedPoseData = #[ 00 00 00 00 00 00 ff ff 00 00 ff ff ]
m_compressedPoseOffsets = [ 0, 3, ]
m_translationRangeX =
m_flRangeStart = 0
m_flRangeLength = 1
m_flRangeStart = 2
m_flRangeLength = 1
m_flRangeStart = 3
m_flRangeLength = 4
m_nTrackReadOffset = 0
m_constantRotation = [0,0,0,1]
m_bIsTranslationStatic = false
m_secondaryAnimations = [ m_translationRangeX = 0 ]
"""
    result = decode(data, ["wpn"])
    assert result["frames"] == [[0, 2, 3, 0, 0, 0, 1], [1, 2, 7, 0, 0, 0, 1]]
    with pytest.raises(ValueError):
        decode(data, ["wpn", "another"])


def test_viewmodel_paths_are_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("VODCOACH_HOME", str(tmp_path))
    with TestClient(create_app(Store(tmp_path / "store.sqlite"))) as client:
        for weapon in ("../../secrets", "*", "ct.glb"):
            response = client.post(
                "/api/3d-viewer/viewmodel",
                json={"weapon": weapon, "map_name": "de_nuke"},
            )
            assert response.status_code == 400
        base = "/api/3d-viewer/agents/v4-" + "0" * 20 + "/"
        assert client.get(base + "rif_arbitrary.glb").status_code == 400
        assert client.get(base + "arms.glb").status_code == 404
