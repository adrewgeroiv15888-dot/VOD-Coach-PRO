"""Exercise the portable EXE's browser command against a disposable synthetic profile."""
import ctypes
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile


def verify_ui(url):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(**(
            {"channel": "chrome"} if os.name == "nt" else {"executable_path": "/usr/bin/chromium"}
        ))
        for width, height in [(1366, 768), (1920, 1080)]:
            page = browser.new_page(viewport={"width": width, "height": height}, service_workers="block")
            page.set_default_timeout(30000)
            errors = []
            page.on("pageerror", lambda error, sink=errors: sink.append(str(error)))

            def local_only(route):
                request = route.request
                if not request.url.startswith(url) or request.method != "GET":
                    return route.abort()
                if request.url.startswith(url + "api/maps/"):
                    return route.fulfill(status=404, json={"detail": "No test radar"})
                return route.continue_()

            page.route("**/*", local_only)
            assert page.goto(url).ok
            assert page.evaluate("!window.pywebview")
            page.locator("#demoPath").fill("missing-browser-smoke.dem")
            page.locator("#browseBtn").click()
            page.locator(".picker-list [role=alert]").wait_for()
            page.locator(".picker [data-close]").click()
            revisions = {}
            for mid in ("0000000000000001", "0000000000000002", "0000000000000001"):
                page.locator('#nav [data-page="history"]').click()
                with page.expect_response(lambda r: "/api/analyses/" in r.url and "if-match" in r.request.headers) as saved:
                    page.locator(f'#historyList [data-match="{mid}"][data-player="1"]').click()
                response = saved.value
                tag = response.headers.get("etag")
                assert response.ok and tag and tag == response.request.headers["if-match"]
                assert revisions.setdefault(mid, tag) == tag
                page.wait_for_function(
                    """mid => analysis?.match_id === mid && selected === '1' &&
                    analysis.steamid === selected && analysis.personal_stats.deaths === 2 &&
                    reportContexts.has(analysis) && !document.querySelector('#page-review').classList.contains('hidden')""",
                    arg=mid,
                )
            assert not errors, errors
            page.close()
            print(width, "missing file, history A/B/A and revisions OK")
        browser.close()


def wait_for(get, proc, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and proc.poll() is None:
        value = get()
        if value:
            return value
        time.sleep(0.2)
    raise RuntimeError(f"Browser launch did not become ready, process status {proc.poll()}")


def portable(archive, root, command="browser"):
    from check_profile_upgrade import seed

    with ZipFile(archive) as bundle:
        if command == "replay":
            files = [f.filename for f in bundle.infolist() if not f.is_dir()]
            expected = ["zequant/" + n for n in ("zequant.exe", "portable.txt", "README_RU.txt",
                        "Aqviro-Browser.cmd", "Aqviro-Export.cmd", "Aqviro-Replay.cmd")]
            assert sorted(files) == sorted(expected), files
        bundle.extractall(root)
    folder = root / "zequant"
    assert (folder / "portable.txt").is_file()
    assert not (folder / "VODCoachData").exists()
    env = os.environ.copy()
    env.pop("VODCOACH_HOME", None)
    if command == "browser":
        assert 'start "" "%~dp0zequant.exe" browser' in (folder / "Aqviro-Browser.cmd").read_text("ascii")
        home = folder / "VODCoachData"
        os.environ["VODCOACH_HOME"] = str(home)
        seed(Path(__file__).resolve().parents[1])
    else:
        assert 'start "" "%~dp0zequant.exe" replay' in (folder / "Aqviro-Replay.cmd").read_text("ascii")
    env["PATH"] = r"{0}\System32;{0}".format(env["SYSTEMROOT"])
    # Python's standard browser preference passes the URL to a local stand-in.
    # The test driver opens that exact URL in Chrome, outside the app process.
    env["BROWSER"] = "cmd.exe /d /c capture.cmd %s"
    (folder / "capture.cmd").write_text("@>>opened.txt echo %1\n", encoding="ascii")
    opened = folder / "opened.txt"
    def launch(previous=None):
        opened.unlink(missing_ok=True)
        proc = subprocess.Popen([str(folder / "zequant.exe"), command], cwd=folder, env=env)
        try:
            url = wait_for(lambda: opened.read_text("ascii").strip() if opened.exists() else "", proc)
            pattern = r"http://127\.0\.0\.1:\d+/" + (r"Replay-Local\.html" if command == "replay" else "")
            assert re.fullmatch(pattern, url), url
            port = urlsplit(url).port
            user = ctypes.windll.user32
            user.FindWindowW.restype = wintypes.HWND
            user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            title = f"Aqviro · Браузер ({port})"
            dialog = wait_for(lambda: user.FindWindowW("#32770", title), proc)
            if command == "replay":
                from check_offline_replay import verify
                if previous:
                    assert url != previous
                verify(url, root, restore=bool(previous))
                assert not (folder / "VODCoachData").exists()
                assert user.PostMessageW(dialog, 0x0111, 1, 0)  # WM_COMMAND, IDOK
                # cmd.exe can preserve spaces before a redirect in echo output.
                captured = wait_for(lambda: lines if len(lines := opened.read_text("ascii").splitlines()) >= 2 else None, proc)
                assert [line.strip() for line in captured] == [url, url], captured
                print("Two launches on the same verified loopback URL")
                dialog = wait_for(lambda: user.FindWindowW("#32770", title), proc)
            else:
                verify_ui(url)
            assert proc.poll() is None
            assert user.PostMessageW(dialog, 0x0010, 0, 0)  # native Close, no server endpoint
            assert proc.wait(timeout=60) == 0
            with socket.socket() as sock:
                sock.settimeout(3)
                assert sock.connect_ex(("127.0.0.1", port)) != 0
            print("Portable browser controller exited cleanly and released its loopback port")
            return url
        finally:
            if proc.poll() is None:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], check=False)

    first = launch()
    if command == "replay":
        launch(first)
        print("Saved replay verified after full EXE and browser restart")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        portable(sys.argv[1], Path(directory), *sys.argv[2:])
