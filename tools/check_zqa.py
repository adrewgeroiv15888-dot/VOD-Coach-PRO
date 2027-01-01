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
        struct.pack("<15f", -2, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0, 1, 0, 0, 1)
    )
    doc = dict(
        asset={"version": "2.0"},
        scenes=[{"nodes": [0]}],
        nodes=[{"mesh": 0}],
        buffers=[dict(uri="triangle.bin", byteLength=60)],
        bufferViews=[
            dict(buffer=0, byteLength=36),
            dict(buffer=0, byteOffset=36, byteLength=24),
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
        ],
        meshes=[
            dict(
                primitives=[dict(material=0, attributes=dict(POSITION=0, TEXCOORD_0=1))]
            )
        ],
        images=[dict(uri="pixel.png")],
        textures=[dict(source=0)],
        materials=[dict(pbrMetallicRoughness=dict(baseColorTexture=dict(index=0)))],
    )
    (folder / (MAP + ".gltf")).write_text(json.dumps(doc), encoding="utf-8")
    return folder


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
              let i=0
              for(const r of rounds)for(let t=r.Start;t<=r.End;t+=4)for(const id of [1,2]){
                view.setUint32(i,t,true);view.setFloat32(i+4,id*40,true)
                view.setUint8(i+16,id);view.setUint8(i+17,id+1);view.setUint8(i+18,1);view.setUint8(i+19,100);i+=20
              }
              this.onmessage({data:{meta:{Map:'de_demo',Rate:64,Players:[{Name:'A'},{Name:'B'}],Rounds:rounds,
                SmokeV1:[[205,206,90,30,55]]},
                frames,pose:new Float32Array(24*8)}})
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
        assert 'start "" "%~dp0zequant.exe" export-zqa' in (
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
    browser(out, root)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), sys.argv[1] if len(sys.argv) > 1 else None)
