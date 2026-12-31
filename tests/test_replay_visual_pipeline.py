from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT / "tools" / "cs2-replay-viewer" / "src" / "lib" / "renderer" / "ReplayScene.ts"
FRONTEND = ROOT / "tools" / "cs2-replay-viewer" / "frontend" / "src" / "main.ts"
SERVER = ROOT / "vodcoach" / "server.py"


def test_replay_opens_with_original_pbr_materials_and_lighting():
    source = SCENE.read_text(encoding="utf-8")
    assert "private analysisMode = false;" in source
    assert "ACESFilmicToneMapping" in source
    assert "HemisphereLight" in source
    assert "this.renderer.shadowMap.enabled = true;" in source
    assert "object.receiveShadow = true;" in source
    assert "const baseOnly = this.analysisMode;" in source
    assert "if (baseOnly) loader.register(skipLightingTextures);" in source


def test_grenade_effects_are_present_even_when_trajectory_is_available():
    source = SCENE.read_text(encoding="utf-8")
    assert "const effect = this.createUtilityEffect(nade);" in source
    assert "utilityEffectTexture('smoke')" in source
    assert "softenSmoke(material);" in source
    assert "smokeSurface(canvas.width)" in source
    assert "utilityEffectTexture('fire')" in source
    assert "const cloud = smokeEnvelope(age);" in source
    assert "effect.material.opacity = cloud.opacity;" in source
    assert "effect.scale.setScalar(cloud.scale);" in source


def test_weapon_fire_events_create_tick_synchronized_muzzle_flashes():
    source = SCENE.read_text(encoding="utf-8")
    assert "noise.noiseType !== 'shooting'" in source
    assert "this.createMuzzleFlashVisuals(replay.noises);" in source
    assert "this.updateMuzzleFlashes();" in source
    assert "if (flash.startTick > this.tick) break;" in source


def test_partial_local_agent_exports_are_supported():
    source = SCENE.read_text(encoding="utf-8")
    frontend = FRONTEND.read_text(encoding="utf-8")
    assert "ctUrl: string | null, tUrl: string | null" in source
    assert "if (ctTemplate) {" in source
    assert "this.agentTemplates.set(3, ctTemplate);" in source
    assert "if (tTemplate) {" in source
    assert "this.agentTemplates.set(2, tTemplate);" in source
    assert "agents.models.ct || agents.models.t" in frontend
    assert "agents.models.ct || null, agents.models.t || null" in frontend


def test_embedded_viewer_has_user_selectable_cs2_visual_mode():
    html = (ROOT / "tools" / "cs2-replay-viewer" / "frontend" / "index.html").read_text(encoding="utf-8")
    frontend = FRONTEND.read_text(encoding="utf-8")
    assert 'id="render-mode"' in html
    assert "Режим CS2" in frontend
    assert "Аналитический режим" in frontend


def test_source2_export_resolves_external_cs2_dependencies():
    server = SERVER.read_text(encoding="utf-8")
    assert '"--game", str(vpk.parents[1])' in server
    assert '"--game", str(pak.parent)' in server
    assert '"--gltf_export_animations"' in server
    assert '"--gltf_textures_adapt"' in server


def test_replay_viewer_does_not_launch_external_cs2_client():
    server = SERVER.read_text(encoding="utf-8")
    frontend = FRONTEND.read_text(encoding="utf-8")
    assert "subprocess.Popen" not in server[server.find('def prepare_3d_map'):server.find('@app.get("/api/3d-viewer/maps')]
    assert "window.open(" not in frontend


def test_agent_export_filters_first_person_meshes_and_validates_glb():
    server = SERVER.read_text(encoding="utf-8")
    assert '"--gltf_mesh_list"' in server
    assert 'thirdperson_body,thirdperson_default_gloves' in server
    assert "def glb_has_meshes" in server
    assert 'chunk_type != 0x4E4F534A' in server


def test_source2_asset_cache_is_versioned_after_export_pipeline_change():
    cache = SERVER.with_name("replay_cache.py").read_text(encoding="utf-8")
    assert 'return "v4-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]' in cache
    assert 'str(asset_stat.st_size), str(asset_stat.st_mtime_ns)' in cache
    assert 'str(extractor_stat.st_size), str(extractor_stat.st_mtime_ns)' in cache


def test_clean_visual_mode_hides_tactical_labels_until_enabled():
    source = SCENE.read_text(encoding="utf-8")
    html = (ROOT / "tools" / "cs2-replay-viewer" / "frontend" / "index.html").read_text(encoding="utf-8")
    frontend = FRONTEND.read_text(encoding="utf-8")
    assert "private showAnalysisOverlays = false;" in source
    assert "setAnalysisOverlays(enabled: boolean)" in source
    assert "teamTags = false;" in source
    assert "this.teamTags && this.cameraMode==='player' && this.selectedPlayer && round" in source
    assert "const teammate = teamTag(ownView,pov,a.team);" in source
    assert "const showLabels = !ownView && (this.showAnalysisOverlays || teammate);" in source
    assert """scene.teamTags=$<HTMLSelectElement>('pov-layout').value==='game';""" in frontend
    for overlay in ("healthBar", "nameLabel", "weaponLabel", "inventory"):
        assert f"visual.{overlay}.visible = alive && showLabels" in source
    assert 'id="analysis-overlays"' in html
    assert "scene.setAnalysisOverlays((e.target as HTMLInputElement).checked);" in frontend


def test_agent_glb_accepts_static_geometry_when_animation_export_is_unavailable():
    server = SERVER.read_text(encoding="utf-8")
    assert "def glb_has_agent_animations" in server
    assert "any(re.search(r\"idle|stand\", name)" in server
    assert "any(re.search(r\"walk|run|move\", name)" in server
    assert "glb_has_meshes(output)" in server
    assert '(animation_filter == "disabled" or glb_has_agent_animations(output))' in server
    cache = SERVER.with_name("replay_cache.py").read_text(encoding="utf-8")
    assert 'return "v4-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]' in cache

def test_3d_viewer_persists_and_reopens_replay_using_match_id():
    frontend = FRONTEND.read_text(encoding="utf-8")
    server = SERVER.read_text(encoding="utf-8")
    assert "X-VOD-Match-ID" in frontend
    assert "url.searchParams.set('match_id', resolvedMatchId)" in frontend
    assert "params.get('match_id')" in frontend
    assert '@app.get("/api/3d-viewer/replay/{match_id}")' in server
    assert 'f"replay-{match_id}-v14.pb"' in server
    assert 'headers={"Cache-Control": "no-store", "X-VOD-Replay-Cache": "HIT",' in server




def test_3d_navigation_and_key_moment_links_open_cached_match_without_source_demo():
    html = (ROOT / "vodcoach" / "web" / "index.html").read_text(encoding="utf-8")
    assert 'data-page="3d"' in html
    assert 'function openReplayAtTick(tick)' in html
    assert 'page("3d","episode",query)' in html
    assert 'new URLSearchParams({...episodeWindow({round:rd.round,tick}),match_id:analysis.match_id,speed:replay2dSpeed})' in html
    assert 'frame.src=base+"&session="+s.session' in html
    assert '$("#viewerFrame").src="/3d-viewer/' not in html
    assert '"/3d-viewer/?demo="+encodeURIComponent(demo)' in html


def test_export_paths_keep_texture_binding_and_reject_missing_resource(tmp_path):
    import json

    import pytest

    from vodcoach.replay_cache import normalize_export_paths
    scene = tmp_path / "maps" / "de_test.gltf"
    scene.parent.mkdir()
    texture = tmp_path / "materials" / "tile #1.png"
    texture.parent.mkdir()
    texture.write_bytes(b"fixture")
    scene.write_text(json.dumps({"images": [{"uri": r"materials\tile #1.png"}],
                                 "textures": [{"source": 0}]}))
    normalize_export_paths(scene)
    doc = json.loads(scene.read_bytes())
    assert doc["images"][doc["textures"][0]["source"]]["uri"] == "../materials/tile%20%231.png"
    texture.unlink()
    with pytest.raises(ValueError, match="tile"):
        normalize_export_paths(scene)


def test_map_cache_requires_bound_color_texture_and_uv(tmp_path):
    import json

    from vodcoach.replay_cache import scene_valid

    scene = tmp_path / "maps" / "de_test.gltf"
    scene.parent.mkdir()
    marker = tmp_path / ".extraction-complete"
    marker.write_text(scene.stem)
    primitive = {"attributes": {"POSITION": 0}}
    doc = {"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0}], "meshes": [{"primitives": [primitive]}]}

    def ready():
        scene.write_text(json.dumps(doc))
        return scene_valid(scene, marker)

    assert not ready()
    (scene.parent / "tile.png").write_bytes(b"fixture")
    doc.update(images=[{"uri": "tile.png"}], textures=[{"source": 0}],
               materials=[{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}])
    assert not ready()
    primitive["material"] = 0
    assert not ready()
    primitive["attributes"]["TEXCOORD_0"] = 1
    assert ready()
    for invalid in (-1, 1, None):
        doc["textures"][0]["source"] = invalid
        assert not ready()
