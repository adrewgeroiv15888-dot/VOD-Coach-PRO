"""Exercise the single-document launcher. Test inputs never enter the bundle."""
import hashlib
import http.client
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from vodcoach.offline_replay import NAME, SHA256


def verify_wait_states(page):
    """Hold Worker messages at phase boundaries after the real ZQ2 smoke."""
    page.evaluate("""() => {
      window.realWorker = Worker;
      window.tasks = [];
      window.Worker = class {
        postMessage(){tasks.push(this)}
        terminate(){this.closed=true}
        send(data){this.onmessage({data})}
      };
      window.changes = [];
      const status = document.getElementById('status');
      new MutationObserver(()=>changes.push(status.textContent)).observe(status,{childList:true});
    }""")
    sample = {"name": "demo.dem", "mimeType": "application/octet-stream", "buffer": b"synthetic"}
    for action in ("read", "assemble", "replace", "error"):
        page.set_input_files("#file", sample)
        page.click("#start")
        page.evaluate("""() => {
          const task=tasks.at(-1);
          changes.length=0;
          for(let percent=1;percent<=99;percent++)task.send({percent});
        }""")
        assert "Чтение и разбор DEM" in page.inner_text("#status")
        assert page.evaluate("!changes.length && progress.value===99 && readAmount.textContent.includes('99 %')")
        if action != "read":
            page.evaluate("""() => {
              const task=tasks.at(-1);
              task.send({percent:100});task.send({packing:true});task.send({percent:99});
            }""")
            assert page.evaluate("changes.length===1 && progress.position===-1 && !progress.hidden")
            assert "Собираем отчёт" in page.inner_text("#status") and "%" not in page.inner_text("#readAmount")
        if action == "replace":
            page.set_input_files("#file", {**sample, "name": "next.dem"})
            page.click("#start")
            page.evaluate("tasks.at(-2).send({packing:true})")
            assert page.evaluate("tasks.at(-2).closed && progress.position===0")
        if action == "error":
            page.evaluate("tasks.at(-1).send({code:'parse'})")
            assert "Не удалось разобрать" in page.inner_text("#status")
        else:
            page.locator("#stop").press("Enter")
            assert "отменён" in page.inner_text("#status")
        page.evaluate("tasks.at(-1).send({percent:100})")
        assert page.evaluate("tasks.at(-1).closed && progress.hidden && !progress.hasAttribute('value') && !readAmount.textContent")
        assert page.is_visible("#report") and "предыдущий отчёт" in page.inner_text("#status")
        assert [page.input_value("#" + key) for key in ("round", "who", "seek")] == ["1", "3", "145"]
    page.evaluate("() => { window.Worker = realWorker }")


def verify(url, folder=None, *, restore=False):
    host = urlsplit(url).netloc
    assert url == f"http://{host}/{NAME}"
    for method, path, authority, expected in [
        ("GET", "/", host, 404), ("GET", "/api/settings", host, 404),
        ("GET", "/portable.txt", host, 404), ("GET", "/../match.dem", host, 404),
        ("GET", "//" + NAME, host, 404), ("GET", "/" + NAME + "?x", host, 404),
        ("GET", "/" + NAME, "other.local", 403),
        ("POST", "/" + NAME, host, 501), ("OPTIONS", "/" + NAME, host, 501),
    ]:
        conn = http.client.HTTPConnection(host, timeout=5)
        conn.request(method, path, headers={"Host": authority})
        response = conn.getresponse()
        assert response.status == expected and not response.read()
        conn.close()

    fixture = subprocess.check_output(["node", str(ROOT / "tools/cs2-replay-viewer/local-import/launch-fixture.mjs")])
    if folder and not restore:
        (folder / "team.aqsummary").write_bytes(subprocess.check_output([
            "node", str(ROOT / "tools/cs2-replay-viewer/local-import/launch-fixture.mjs"), "--sheet"
        ]))
        (folder / "snapshot.aqreplay").write_bytes(subprocess.check_output([
            "node", str(ROOT / "tools/cs2-replay-viewer/local-import/launch-fixture.mjs"), "--snapshot"
        ]))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**(
            {"channel": "chrome"} if os.name == "nt" else {"executable_path": "/usr/bin/chromium"}
        ))
        for width, height in [(1366, 768), (1920, 1080)]:
            context = browser.new_context(viewport={"width": width, "height": height})
            requests, errors = [], []
            context.on("request", lambda r, seen=requests: seen.append(r.url) if not r.url.startswith("blob:") else None)
            page = context.new_page()
            page.on("websocket", lambda ws, seen=errors: seen.append("socket"))
            page.on("pageerror", lambda e, seen=errors: seen.append(str(e)))
            response = page.goto(url)
            assert response.ok and hashlib.sha256(response.body()).hexdigest() == SHA256
            assert response.headers["cache-control"] == "no-store"
            assert "access-control-allow-origin" not in response.headers
            policy = response.headers["content-security-policy"]
            assert "connect-src blob:;" in policy and "frame-ancestors 'none'" in policy
            context.set_offline(True)
            if restore:
                assert page.is_hidden("#report")
                page.click("#matchHistory summary")
                path = folder / f"saved-{width}.aqreplay"
                with page.expect_file_chooser() as chooser:
                    page.click("#historyOpen")
                chooser.value.set_files(path)
                page.locator("#viewer.watch").wait_for(timeout=15000)
                assert page.is_hidden("#space") and page.inner_text("#play") == "Пуск"
                assert page.input_value("#analysisPlayer") == "3"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.keyboard.press("Escape")
                assert "R2 · №3 · T" in page.text_content("#status"), page.text_content("#status")
                assert page.is_hidden("#save") and page.is_disabled("#historyAdd")
                page.click("#toHistory")
                bad = path.read_bytes()[:-1]
                page.set_input_files("#historyFile", dict(name="bad.aqreplay", mimeType="application/octet-stream", buffer=bad))
                page.locator("#historyRetry:visible").wait_for()
                page.click("#historyRetry")
                page.locator("#stop:disabled").wait_for()
                assert "предыдущий отчёт" in page.inner_text("#status")
                assert [page.input_value("#" + k) for k in ("round", "who", "seek")] == ["1", "3", "163"]
                page.set_input_files("#historyFile", folder / "snapshot.aqreplay")
                page.locator("#snapshot:visible").wait_for()
                assert "Снимок прошлого разбора" in page.inner_text("#snapshot")
                assert "ADR 50.0" in page.inner_text("#focusStats") and page.is_disabled("#historyAdd")
                assert page.input_value("#seek") == "163" and page.is_hidden("#save")
                page.locator("#snapshot button").first.click()
                assert page.input_value("#seek") == "180" and page.inner_text("#play") == "Пуск"
                page.click("#backToEvent")
                page.select_option("#analysisPlayer", "2")
                assert page.is_hidden("#snapshot") and "ADR 50.0" not in page.inner_text("#focusStats")
                page.click("#toHistory")
                messages, downloads = [], []
                page.on("download", lambda item: downloads.append(item.suggested_filename))
                page.once("dialog", lambda dialog: (messages.append(dialog.message), dialog.dismiss()))
                page.click("#historySave")
                assert not downloads and "только закладка" in messages[0] and "исходный файл" in messages[0]
                page.once("dialog", lambda dialog: (messages.append(dialog.message), dialog.accept()))
                with page.expect_download() as copy:
                    page.click("#historySave")
                name = "Aqviro-unknown-R2-P2-T-00m00.547s-bookmark.aqreplay"
                assert copy.value.suggested_filename == name and downloads == [name]
                assert name in messages[1] and "только закладка" in messages[1]
                saved = folder / name
                copy.value.save_as(saved)
                assert saved.read_bytes().startswith(b'["AQR1",') and saved.read_bytes()[224:] == fixture
                page.select_option("#analysisPlayer", "3")
                assert page.is_visible("#snapshot")
                print(width, "AQR2 selected snapshot and event restored after restart")
                page.set_input_files("#historyFile", folder / "team.aqsummary")
                page.locator("#sheetLabel:visible").wait_for()
                assert "не перепроверена по DEM" in page.inner_text("#sheetLabel")
                assert "ADR 50.0" in page.inner_text("#focusStats") and page.is_hidden("#snapshot")
                assert page.is_disabled("#historyAdd") and page.is_hidden("#saveSheet")
                assert page.input_value("#seek") == "163" and page.input_value("#who") == "3"
                page.select_option("#analysisPlayer", "7")
                assert "50.0%" in page.inner_text("#focusStats")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert requests == [url] and not errors, (requests, errors)
                context.close()
                print(width, "restored paused replay, damaged copy refused twice")
                continue
            for name, payload in [("bad.dem", b"invalid" * 100), ("test.zq2", fixture), ("bad.zq2", fixture[:-1])]:
                page.set_input_files("#file", {"name": name, "mimeType": "application/octet-stream", "buffer": payload})
                page.click("#start")
                page.locator("#stop:disabled").wait_for(timeout=60000)
                if name == "bad.dem":
                    assert page.is_hidden("#report") and "Source 2 DEM" in page.inner_text("#status")
                elif name == "test.zq2":
                    assert page.is_visible("#report")
                    assert page.is_hidden(".welcome")
                    assert page.locator("#focusStats b").count() == 3
                    assert page.inner_text("#score b") == "2 : 0" and page.text_content("#roundCount") == "Раундов · 2"
                    page.locator("#showCoach").press("Enter")
                    assert page.is_visible("#coachPanel") and "DEM" in page.inner_text("#coachPanel")
                    assert not page.locator("#coachPanel button").count()
                    page.locator("#showComparison").press("Enter")
                    assert page.is_hidden("#compareControls") and "DEM" in page.inner_text("#compareNote")
                    page.locator("#showTraining").press("Enter")
                    assert page.is_hidden("#trainingProgress") and page.is_hidden("#trainingGoal")
                    assert "DEM" in page.inner_text("#trainingNote")
                    page.locator("#toHistory").press("Enter")
                    assert page.is_hidden("#historyTools") and page.is_disabled("#historyAdd")
                    page.locator("#historyBack").press("Enter")
                    assert page.evaluate("!matchHistory.open && document.activeElement === showTraining")
                    page.focus("#showStats")
                    page.keyboard.press("Enter")
                    assert page.inner_text("#sectionTitle") == page.inner_text("#showStats")
                    assert page.evaluate("rail.scrollWidth <= rail.clientWidth && document.querySelector('main').scrollWidth <= innerWidth")
                    page.select_option("#analysisPlayer", "2")
                    assert page.input_value("#who") == "2"
                    assert page.locator('#standings [data-slot="2"]').get_attribute("aria-pressed") == "true"
                    assert page.evaluate("rail.scrollHeight <= rail.clientHeight && document.querySelector('.board').scrollWidth <= document.querySelector('.board').clientWidth")
                    page.focus("#openFlat")
                    page.keyboard.press("Enter")
                    assert page.is_visible("#viewer.watch")
                    page.keyboard.press("Escape")
                    assert page.evaluate("document.activeElement === document.getElementById('openFlat')")
                    page.locator("#outcomes button").nth(1).click()
                    assert page.evaluate("document.activeElement === document.getElementById('expandReplay')")
                    page.select_option("#who", "3")
                    assert page.input_value("#analysisPlayer") == "3"
                else:
                    assert "предыдущий отчёт" in page.inner_text("#status")
                if name != "bad.dem":
                    assert [page.input_value("#" + key) for key in ("round", "who", "seek")] == ["1", "3", "145"]
            verify_wait_states(page)
            if folder:
                page.locator("#seek").evaluate("s=>{s.value=163;s.dispatchEvent(new Event('input'))}")
                page.click("#toHistory")
                page.once("dialog", lambda dialog: dialog.accept())
                with page.expect_download() as download:
                    page.click("#historySave")
                path = folder / f"saved-{width}.aqreplay"
                assert download.value.suggested_filename == "Aqviro-unknown-R2-P3-T-00m00.281s-bookmark.aqreplay"
                download.value.save_as(path)
                assert path.read_bytes()[224:] == fixture
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert requests == [url] and not errors, (requests, errors)
            context.close()
            print(width, SHA256, "offline WASM rejection, ZQ2 selection and invalid copy OK")
        browser.close()
