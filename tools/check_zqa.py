"""Portable EXE smoke. Synthetic cache only, no game, disk inputs served or network."""

import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "tools/cs2-replay-viewer"
KEY = "v4-" + "a" * 20
MAP = "de_demo"


def fixture(data, key=KEY):
    root = data / "3d_maps" / MAP / key
    folder = root / "maps"
    folder.mkdir(parents=True)
    (root / ".extraction-complete").write_bytes(MAP.encode())

    def chunk(kind, payload):
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload))
        )

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\0\xff\x78\x2e\xff"))
        + chunk(b"IEND", b"")
    )
    (folder / "pixel.png").write_bytes(png)
    (folder / "triangle.bin").write_bytes(
        struct.pack("<15f", -2, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0, 1, 0, 0, 1) + bytes(12)
    )
    doc = dict(
        asset={"version": "2.0", "generator": "Source 2 Viewer 21.2.0.0 - https://valveresourceformat.github.io"},
        scenes=[{"nodes": [0]}],
        nodes=[{"mesh": 0}],
        buffers=[dict(uri="triangle.bin", byteLength=72)],
        bufferViews=[
            dict(buffer=0, byteLength=36),
            dict(buffer=0, byteOffset=36, byteLength=24),
            dict(buffer=0, byteOffset=60, byteLength=12),
        ],
        accessors=[
            dict(
                bufferView=0,
                componentType=5126,
                count=3,
                type="VEC3",
                min=[-2, 0, 0],
                max=[2, 2, 0],
            ),
            dict(bufferView=1, componentType=5126, count=3, type="VEC2"),
            dict(bufferView=2, componentType=5121, count=3, type="VEC4", normalized=True),
        ],
        meshes=[
            dict(
                primitives=[dict(material=0, attributes=dict(POSITION=0, TEXCOORD_0=1, COLOR_0=2))]
            )
        ],
        images=[dict(uri="pixel.png")],
        textures=[dict(source=0)],
        materials=[dict(
            pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)),
            extras=dict(vmat=dict(ShaderName="csgo_simple.vfx", IntParams=dict(F_PAINT_VERTEX_COLORS=0))),
        )],
    )
    (folder / (MAP + ".gltf")).write_text(json.dumps(doc), encoding="utf-8")
    return folder


def pov_fixture(data):
    # Flat coloured triangles, deliberately not game models.
    def triangle(node, colour):
        positions = struct.pack("<9f", 0, -.15, -.12, 0, .15, -.12, 0, 0, .12)
        doc = dict(
            asset={"version": "2.0"}, scene=0, scenes=[{"nodes": [0]}],
            nodes=[{"name": node, "children": [1]}, {
                "mesh": 0, "translation": [0, .34 if node == "wpn" else 0, 0]
            }],
            buffers=[{"byteLength": len(positions)}],
            bufferViews=[dict(buffer=0, byteLength=len(positions))],
            accessors=[dict(bufferView=0, componentType=5126, count=3, type="VEC3",
                            min=[0, -.15, -.12], max=[0, .15, .12])],
            meshes=[dict(primitives=[dict(material=0, attributes={"POSITION": 0})])],
            materials=[dict(doubleSided=True, emissiveFactor=colour,
                            pbrMetallicRoughness={"baseColorFactor": [0, 0, 0, 1]})],
        )
        head = json.dumps(doc).encode()
        head += b" " * (-len(head) % 4)
        return (struct.pack("<4sIII4s", b"glTF", 2, 28+len(head)+len(positions), len(head), b"JSON")
                + head + struct.pack("<I4s", len(positions), b"BIN\0") + positions)

    cache = data / "3d_agents" / KEY
    cache.mkdir(parents=True)
    for i, model in enumerate(("snip_awp", "pist_deagle", "pist_glock18", "pist_usp_silencer")):
        leaf = cache.parent / ("v4-" + str(i)*20)
        leaf.mkdir()
        (cache / (model + ".current")).write_bytes(leaf.name.encode())
        (leaf / "arms.glb").write_bytes(triangle("wpn", [0, 0, 0]))
        (leaf / (model + ".glb")).write_bytes(triangle("weapon", [i % 2, i // 2, 0]))
        motion = dict(model=model, names=["wpn"],
                      clips={"idle": dict(duration=0, frames=[[40, 0, 0, 0, 0, 0, 1]])})
        if model == "pist_usp_silencer":
            motion["clip_sources"] = {
                "idle": "animation/anims/viewmodel/pistol/_default_pistol/idle_pistol.vnmclip_c"
            }
        (leaf / (model + ".v2.json")).write_text(json.dumps(motion), encoding="utf8")
    return leaf / "arms.glb"


def step_fixture(data, *, glock=False):
    import io
    import wave

    cache = data / "3d_agents" / KEY
    cache.mkdir(parents=True, exist_ok=True)
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 48000, 0, "NONE", ""))
        # Deterministic non-musical test noise at a known peak.
        import random
        rng = random.Random(7)
        wav.writeframes(struct.pack("<24000h", *rng.choices([-4096, 4096] if glock else [-8192, 8192], k=24000)))
    raw = out.getvalue()
    name = "glock.event1.wav" if glock else "step.wav"
    (cache / name).write_bytes(raw)
    record = dict(version=1, key="glock" if glock else "step", revision=KEY,
                  member="sounds/weapons/glock18/glock_02.vsnd_c" if glock else "sounds/player/footsteps/concrete1.vsnd_c",
                  wav_sha256=hashlib.sha256(raw).hexdigest())
    record["checksum"] = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    proof = cache / (name + ".source.json")
    proof.write_bytes(json.dumps(record, sort_keys=True).encode())
    return proof


def browser(out, root):
    from playwright.sync_api import sync_playwright

    ui = VIEWER / "local-import"
    js = root / "app.js"
    subprocess.run(
        [
            "node",
            "-e",
            """require('esbuild').buildSync({entryPoints:['../local-import/app.js'],
        bundle:true,format:'esm',outfile:process.argv[1]})""",
            str(js),
        ],
        cwd=VIEWER / "frontend",
        check=True,
    )
    assets = {
        "/": ui / "index.html",
        "/app.js": js,
        "/local.css": ui / "local.css",
        "/review.css": VIEWER / "frontend/share/review.css",
        "/Aqviro-logo.png": ROOT / "vodcoach/web/Aqviro-logo.png",
    }
    origin = "http://127.0.0.1:8745"
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(
            args=[
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
                "--disable-background-networking",
            ],
            **(
                {"channel": "chrome"}
                if os.name == "nt"
                else {"executable_path": "/usr/bin/chromium"}
            ),
        )
        for width, height in [(1366, 768), (1920, 1080)]:
            page = chrome.new_page(
                viewport=dict(width=width, height=height), service_workers="block"
            )
            errors = []
            page.on("pageerror", lambda e, sink=errors: sink.append(str(e)))

            def serve(route):
                req = route.request
                path = assets.get(req.url.removeprefix(origin))
                if req.method == "GET" and req.url.startswith(origin + "/") and path:
                    return route.fulfill(
                        path=path,
                        content_type="text/html"
                        if path.name == "index.html"
                        else "text/javascript"
                        if path.suffix == ".js"
                        else "text/css"
                        if path.suffix == ".css"
                        else "image/png",
                    )
                errors.append("unexpected request")
                return route.abort()

            page.route("**/*", serve)
            # Only replace the DEM parser. The pack reader, SHA, GLTFLoader and WebGL are real.
            page.add_init_script("""window.Worker=class {terminate(){} postMessage(){
              const rounds=[1,2].map(Number=>({Number,Start:Number*100,Live:Number*100+4,End:Number*100+20,Winner:2}))
              const frames=new ArrayBuffer(24*20),view=new DataView(frames)
              const gear=new Uint8Array(24),pose=new Float32Array(24*8);let i=0
              for(const r of rounds)for(let t=r.Start;t<=r.End;t+=4)for(const id of [1,2]){
                view.setUint32(i,t,true);view.setFloat32(i+4,id*40,true)
                view.setUint8(i+16,id);view.setUint8(i+17,id+1);view.setUint8(i+18,+(id===1||t<216));view.setUint8(i+19,100)
                gear[i/20]=id===1?3:t===204?3:t===208?4:0
                pose[i/20*8+4]=64;pose[i/20*8+5]=1;i+=20
              }
              const events=new DataView(new ArrayBuffer(4*17));
              [[207,2,0],[208,1,900],[209,1,900],[212,1,-900]].forEach(([t,id,y],j)=>{
                const off=j*17;
                events.setUint32(off,t,true);events.setUint8(off+4,id);
                events.setFloat32(off+5,80,true);events.setFloat32(off+9,y,true);
              });
              const StepsV2=btoa(String.fromCharCode(...new Uint8Array(events.buffer)));
              this.onmessage({data:{meta:{Map:'de_demo',Rate:64,Players:[{Name:'A'},{Name:'B'}],Rounds:rounds,
                StepsV2,GlockV1:btoa(String.fromCharCode(206,0,0,0,2,208,0,0,0,1)),SmokeV1:[[205,206,90,30,55]]},
                frames,pose,gear}})
            }}""")
            page.goto(origin + "/")
            page.set_input_files(
                "#file",
                dict(
                    name="test.dem", mimeType="application/octet-stream", buffer=b"stub"
                ),
            )
            page.click("#start")
            page.select_option("#round", "1")
            page.select_option("#who", "2")
            slider = page.locator("#seek")
            slider.press("End")
            slider.press("Home")
            assert slider.input_value() == slider.get_attribute("min") == "204"
            assert page.inner_text("#fragmentTime") == "0:00,000"
            page.click("#allMarks")
            page.locator("#markList button").first.click()
            assert slider.input_value() == "204"
            slider.press("ArrowRight")
            page.click("#resource summary")

            def state():
                return page.evaluate(
                    "['round','who','seek'].map(k=>document.getElementById(k).value)"
                )

            assert state() == ["1", "2", "205"], state()
            bad = bytearray(out.read_bytes())
            bad[-1] ^= 1
            page.set_input_files(
                "#pack",
                dict(
                    name="bad.zqa",
                    mimeType="application/octet-stream",
                    buffer=bytes(bad),
                ),
            )
            page.locator("#assetState").filter(has_text="Не удалось").wait_for()
            assert state() == ["1", "2", "205"]
            page.set_input_files("#pack", out)
            page.locator("#assetState").filter(
                has_text="текстура и UV у 1 из 1"
            ).wait_for()
            page.click("#resource summary")
            assert page.get_attribute("#stepToggle", "aria-pressed") == "false"
            page.click("#stepToggle")
            page.locator('#stepToggle[aria-pressed="true"]').wait_for(timeout=5000)
            page.click("#stepToggle")
            # Render the actual gain graph off the speakers. Supply only a
            # controlled animation frame and an offline Web Audio destination.
            peaks = page.evaluate("""async()=>{
              const Native=window.AudioContext, raf=window.requestAnimationFrame;
              let ctx, frame;
              window.AudioContext=class extends OfflineAudioContext{
                constructor(){super(2,1024,48000);ctx=this}
                get state(){return 'running'}
                async resume(){}
                async close(){}
              };
              const peaks=[];
              try{
                for(const [t,value] of [[207,0],[207,50],[207,100],[208,100],[209,100],[212,100],[206,0],[206,50],[206,100],[213,100]]){
                  seek.value=t-1;seek.dispatchEvent(new Event('input'));
                  stepVolume.value=value;stepVolume.dispatchEvent(new Event('input'));
                  await stepToggle.onclick();
                  window.requestAnimationFrame=fn=>{frame=fn;return -1};
                  const start=performance.now();play.click();frame(start+21);
                  window.requestAnimationFrame=raf;
                  const signal=await ctx.startRendering();
                  peaks.push([0,1].map(c=>Math.max(...signal.getChannelData(c).map(Math.abs))));
                  seek.value=205;seek.dispatchEvent(new Event('input'));
                  stepToggle.click();
                }
              }finally{window.AudioContext=Native;window.requestAnimationFrame=raf}
              return peaks
            }""")
            assert peaks[:3] == [[0, 0], [.125, .125], [.25, .25]], peaks
            assert abs(peaks[3][0]-.125) < .0001 and peaks[3][1] < .0001, peaks
            assert peaks[4] == [0, 0], peaks  # no exact listener frame
            assert abs(peaks[5][1]-.125) < .0001 and peaks[5][0] < .0001, peaks
            assert peaks[6:] == [[0, 0], [.0625, .0625], [.125, .125], [0, 0]], peaks
            page.select_option("#speed", "2")
            page.select_option("#camera", "pov")
            toggle = page.locator("#expandReplay")
            for hidden in [False, True]:
                page.click("#mode")
                assert page.is_hidden("#space") == hidden and state() == [
                    "1",
                    "2",
                    "205",
                ]
                if not hidden:
                    assert not page.is_checked("#mapShadows")
                    page.locator("#mapShadows").press("Space")
                    assert "тени карты приблизительные" in page.inner_text("#notice")
                    assert state() == ["1", "2", "205"]
                    # Look at the front face of the test triangle.
                    page.locator("#orbit").press("End")
                canvas = page.locator("#stage canvas:visible").last
                original = canvas.element_handle()
                before = canvas.bounding_box()
                toggle.press("Enter")
                page.wait_for_function(
                    """c => c.isConnected && c.offsetWidth > 0 &&
                      c.width === Math.round(c.clientWidth * (c.id === 'space' ? 1 : devicePixelRatio))""",
                    arg=original,
                )
                after = canvas.bounding_box()
                assert after["width"] * after["height"] > (
                    before["width"] * before["height"]
                )
                assert after["y"] + after["height"] <= height
                assert page.evaluate("""() => {
                    const viewer = document.getElementById('viewer');
                    return viewer.scrollWidth <= viewer.clientWidth &&
                      ['ctScore','tScore','beforeRound','time','ctRoster','tRoster']
                        .every(id => document.getElementById(id).offsetWidth > 0);
                }""")
                assert state() == ["1", "2", "205"]
                assert "только центр" in page.inner_text("#smokeState")
                slider.press("ArrowRight")
                assert "нет активных" in page.inner_text("#smokeState")
                slider.press("ArrowLeft")
                assert "только центр" in page.inner_text("#smokeState")
                page.click("#allMarks")
                page.keyboard.press("Escape")
                assert page.is_hidden("#markPanel")
                assert toggle.get_attribute("aria-pressed") == "true"
                page.keyboard.press("Escape")
                assert toggle.get_attribute("aria-pressed") == "false"
                assert toggle.evaluate("el => el === document.activeElement")
                assert page.input_value("#speed") == "2"
                assert page.input_value("#camera") == "pov"
                assert page.input_value("#orbit") == "180"
                assert page.is_hidden("#space") == hidden
                assert state() == ["1", "2", "205"]
            page.click("#mode")
            for tick, expected in [(204, "Glock-18"), (208, "USP-S"), (212, "без рук"),
                                   (216, "Нет активной позиции"), (208, "USP-S")]:
                slider.evaluate("""(s,t)=>{s.value=t;s.dispatchEvent(new Event('input'))}""", tick)
                label = page.inner_text("#notice")
                assert expected in label, label
                assert ("статичная поза" in label) == (tick in (204, 208))
                assert state() == ["1", "2", str(tick)]
                assert page.inner_text("#play") == "Пуск"
            page.select_option("#who", "1")
            assert "Glock-18" in page.inner_text("#notice")
            assert "одиночный выстрел" in page.inner_text("#notice")
            slider.evaluate("""s=>{s.value=216;s.dispatchEvent(new Event('input'))}""")
            assert "статичная поза" in page.inner_text("#notice")
            slider.evaluate("""s=>{s.value=208;s.dispatchEvent(new Event('input'))}""")
            assert "одиночный выстрел" in page.inner_text("#notice")
            page.select_option("#who", "2")
            assert "USP-S" in page.inner_text("#notice")
            page.click("#mode")
            page.click("#mode")
            assert "USP-S" in page.inner_text("#notice")
            page.click("#start")
            assert not page.is_checked("#mapShadows")
            assert page.is_hidden("#camera") and "статичная поза" not in page.inner_text("#notice")
            assert not errors, errors
            print(width, "bad SHA refused, map loaded, 2D/3D/2D OK")
            page.close()
        chrome.close()


def check(root, archive):
    env = os.environ.copy()
    if archive:
        with ZipFile(archive) as bundle:
            bundle.extractall(root)
        folder = root / "zequant"
        assert (folder / "portable.txt").exists()
        assert 'start "" "%~dp0zequant.exe" export-zqa --quick' in (
            folder / "Aqviro-Export.cmd"
        ).read_text("ascii")
        env.pop("VODCOACH_HOME", None)
        env["PATH"] = r"{0}\System32;{0}".format(env["SYSTEMROOT"])
        assert not shutil.which("python", path=env["PATH"])
        command = [str(folder / "zequant.exe")]
        home = folder / "VODCoachData"
    else:
        command = [sys.executable, str(ROOT / "run_app.py")]
        home = root / "profile"
        env["VODCOACH_HOME"] = str(home)
    data = home / "data"
    out = root / "Личная карта.zqa"

    def quick(answer, expected):
        # Exercise the shortcut's real EXE arguments and native dialogs.
        test_env = dict(env, LOCALAPPDATA=str(root))
        argv = [*command, "export-zqa", "--quick"]
        if not archive:
            result = subprocess.run(argv, env=test_env, cwd=root, timeout=55,
                                    input=b"1\n\n" if answer else b"\n")
            assert result.returncode == expected
            return
        import ctypes
        import time
        from ctypes import wintypes

        user = ctypes.windll.user32
        user.FindWindowW.restype = wintypes.HWND
        user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
        user.GetDlgItem.restype = wintypes.HWND
        user.IsWindowEnabled.argtypes = [wintypes.HWND]
        proc = subprocess.Popen(argv, env=test_env, cwd=root)
        try:
            prompts = [("Карта недоступна", None)] if expected == 1 else [
                ("Карта для браузера", 6 if answer else 7)]
            if expected == 0:
                prompts.append(("Карта готова", 7))
            for title, button in prompts:
                deadline = time.monotonic() + 55
                caption = "Aqviro · " + title
                while not (hwnd := user.FindWindowW("#32770", caption)):
                    assert proc.poll() is None and time.monotonic() < deadline, title
                    time.sleep(.1)
                if button is None:
                    # An informational MB_OK can expose IDCANCEL as its only button.
                    assert user.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                else:
                    while not (control := user.GetDlgItem(hwnd, button)):
                        assert time.monotonic() < deadline, (title, button)
                        time.sleep(.1)
                    assert user.IsWindowEnabled(control)
                    assert user.PostMessageW(control, 0x00F5, 0, 0)  # BM_CLICK on Yes or No
                while user.FindWindowW("#32770", caption):
                    assert time.monotonic() < deadline, title
                    time.sleep(.1)
            assert proc.wait(timeout=15) == expected
        finally:
            if proc.poll() is None:
                # One-file PyInstaller owns a child that still holds the EXE.
                subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"], check=False)
                proc.wait(timeout=10)

    quick(False, 1)
    automatic = root / "Aqviro Replay"
    folder = fixture(data)
    quick(False, 2)
    assert not automatic.exists()
    quick(True, 0)
    first = automatic / "Aqviro - Demo.zqa"
    original = first.read_bytes()
    quick(True, 0)
    assert first.read_bytes() == (automatic / "Aqviro - Demo (2).zqa").read_bytes() == original
    other = fixture(data, "v4-" + "b" * 20)
    quick(False, 1)
    assert len(list(automatic.iterdir())) == 2
    shutil.rmtree(other.parent)  # disposable test fixture only
    shutil.rmtree(folder.parent)

    def run(expected):
        p = subprocess.run(
            [
                *command,
                "export-zqa",
                "--map",
                MAP,
                "--map-key",
                KEY,
                "--personal-use",
                "--out",
                str(out),
            ],
            env=env,
            cwd=root,
            timeout=55,
        )
        assert p.returncode == expected, (p.returncode, expected)

    fixture(data, KEY + "-r1")
    run(1)  # never substitute another ready revision
    assert not out.exists()
    folder = fixture(data)
    png = folder / "pixel.png"
    good = png.read_bytes()
    png.unlink()
    run(1)
    assert not out.exists()
    png.write_bytes(b"not PNG")
    run(1)
    assert not out.exists()
    png.write_bytes(good)
    run(0)
    contents = out.read_bytes()
    assert json.loads(contents[:4096]) == [
        1,
        MAP,
        [["map", len(contents) - 4096, hashlib.sha256(contents[4096:]).hexdigest()]],
    ]
    run(1)
    assert out.read_bytes() == contents
    arms = pov_fixture(data)
    good_arms = arms.read_bytes()
    arms.unlink()
    out = root / "POV.zqa"
    run(1)  # a published revision cannot borrow another leaf's arms
    assert not out.exists()
    arms.write_bytes(good_arms)
    proof = step_fixture(data)
    valid = proof.read_bytes()
    proof.write_bytes(valid.replace(b"concrete1", b"concrete2"))
    run(0)
    assert len(json.loads(out.read_bytes()[:4096])[2]) == 13
    proof.write_bytes(valid)
    out = root / "Steps.zqa"
    run(0)
    contents = out.read_bytes()
    version, name, parts = json.loads(contents[:4096])
    assert (version, name, len(parts)) == (1, MAP, 14)
    assert parts[-1][0] == "step_pcm_v1"
    step_fixture(data, glock=True)
    out = root / "Glock.zqa"
    run(0)
    contents = out.read_bytes()
    version, name, combined = json.loads(contents[:4096])
    assert (version, name) == (1, MAP) and combined[:-1] == parts
    assert combined[-1][0] == "glock02_pcm_v1"
    offset = 4096
    for role, size, sha in combined:
        assert hashlib.sha256(contents[offset:offset+size]).hexdigest() == sha
        offset += size
    assert offset == len(contents)
    # Synthetic staged inputs. No real animation, VPK or player data.
    leaf = data / "3d_agents" / ("v4-" + "2"*20)
    names = ["pist_glock18.glb", "arms.glb", "pist_glock18.v2.json"]
    manifest = leaf / names[-1]
    motion = json.loads(manifest.read_bytes())
    motion["clips"]["shoot1"] = dict(duration=.125, frames=[[i, 0, 0, 0, 0, 0, 1] for i in (42, 46, 40)])
    motion["clip_sources"] = {
        k: f"animation/anims/viewmodel/pistol/pistol_glock18/{k}_glock.vnmclip_c" for k in motion["clips"]
    }
    manifest.write_text(json.dumps(motion), encoding="ascii")
    hashes = [hashlib.sha256((leaf / n).read_bytes()).hexdigest() for n in names]
    (leaf / "pist_glock18.binding").write_text(json.dumps([leaf.name, *hashes]), encoding="ascii")
    out = root / "Animation.zqa"
    run(0)
    assert json.loads(out.read_bytes()[:4096])[2][-1][0] == "glock_shoot1_v1"
    # Open the automatically named file, not the explicit CLI reference.
    shutil.rmtree(data / "3d_maps" / MAP / (KEY + "-r1"))
    quick(True, 0)
    latest = automatic / "Aqviro - Demo (3).zqa"
    assert latest.read_bytes() == out.read_bytes()
    raw = latest.read_bytes()
    size = struct.unpack_from("<I", raw, 4096 + 12)[0]
    model = json.loads(raw[4116:4116 + size])
    assert model["meshes"][0]["primitives"][0]["attributes"] == {"POSITION": 0, "TEXCOORD_0": 1}
    assert "extras" not in model["materials"][0]
    browser(latest, root)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), sys.argv[1] if len(sys.argv) > 1 else None)
