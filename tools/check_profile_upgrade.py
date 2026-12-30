"""Installer CI only. Build a deterministic offline profile using the previous release's Store."""

import os
import sys
from pathlib import Path


def seed(source):
    sys.path[:0] = [str(source), str(source / "tests")]
    from conftest import kill, make, tick

    from vodcoach.engine import analyze
    from vodcoach.paths import ensure_dirs
    from vodcoach.pro_knowledge import ProKnowledge
    from vodcoach.settings import Settings
    from vodcoach.store import Store

    dirs = ensure_dirs()
    data = dirs["data"]
    if (data / "vodcoach.sqlite").exists():
        raise RuntimeError("Expected an empty CI profile")
    Settings(dirs["home"] / "settings.json").update(
        {"last_steamid": "1", "role": "awper"}
    )
    store = Store(data / "vodcoach.sqlite")
    knowledge = ProKnowledge(data / "pro_knowledge.sqlite3", data / "pro_demos")
    for n in (1, 2):
        m = make(
            2,
            [kill(r, 5, "6", "1", side_att="CT") for r in (1, 2)],
            {1: "CT", 2: "CT"},
            mid=f"{n:016x}",
        )
        m.map_name = "de_mirage"
        m.map_snapshots = [
            {
                "round": r,
                "tick": t,
                "steamid": str(s),
                "name": f"P{s}",
                "side": "T" if s <= 5 else "CT",
                "x": t % 1000 - 1100 + s * 30,
                "y": 300 + s * 10,
                "z": 0,
                "yaw": 0,
                "pitch": 0,
                "health": 100,
                "is_alive": True,
            }
            for r in (1, 2)
            for t in range(tick(r, 0), tick(r, 10), 8)
            for s in range(1, 11)
        ]
        report = analyze(m, "1").to_dict()
        assert report["tactical_episodes"] and report["personal_stats"]["deaths"] == 2
        demo = data / f"offline-{n}.dem"
        store.save(report, str(demo))
        demo.touch()
        knowledge.learn_file(str(demo), match=m)
        demo.unlink()
    episode = knowledge.list_episodes()[0]["episode_id"]
    knowledge.annotate(episode, "observation", "Проверка обновления")
    store.db.close()


def verify(url, mid, sid, stat, value, kind, round_number, note="Проверка обновления", *, upgraded=False):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome")
            if os.name == "nt"
            else pw.chromium.launch(executable_path="/usr/bin/chromium")
        )
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(90000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url)
        assert len(page.request.get(url + "api/analyses").json()) >= 2
        response = page.request.get(url + "api/pro-knowledge/notes")
        if upgraded:
            # The ordinary EXE must preserve owner data without serving it.
            import sqlite3
            from contextlib import closing

            assert response.status == 404
            assert page.request.get(url + "knowledge").status == 404
            page.wait_for_function("!!window.tactical")
            assert page.locator('#nav [data-page="knowledge"]').count() == 0
            path = Path(os.environ["VODCOACH_HOME"]) / "data/pro_knowledge.sqlite3"
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                assert db.execute("SELECT 1 FROM private_notes WHERE note=?", (note,)).fetchone()
        else:
            assert response.ok
            assert any(n["note"] == note for n in response.json().values())
        page.locator('#nav [data-page="history"]').click()
        page.locator(f'[data-match="{mid}"][data-player="{sid}"]').click()
        page.wait_for_function(
            "analysis?.map_name==='de_mirage' && allSnapshots.length>0"
        )
        assert page.evaluate(
            "[analysis.match_id,analysis.steamid,analysis.personal_stats["
            + repr(stat)
            + "]]"
        ) == [mid, sid, value]
        page.locator('#nav [data-page="tactical"]').click()
        index = page.evaluate(
            "([kind,r])=>analysis.tactical_episodes.findIndex(e=>e.kind===kind && e.round===r)",
            [kind, round_number],
        )
        assert index >= 0
        page.locator(
            f'#ti-evidence button[data-tactic="{index}"]:not([data-spatial])'
        ).click()
        page.wait_for_function(
            '!document.querySelector("#page-replay").classList.contains("hidden") && replaySelected===analysis.steamid'
        )
        assert page.evaluate("roundNum") == round_number
        assert not errors, errors
        print(
            "History, player, statistics, private note and offline 2D round verified",
            round_number,
        )
        browser.close()


if __name__ == "__main__":
    if sys.argv[1] == "seed":
        seed(Path(sys.argv[2]).resolve())
    elif sys.argv[1] == "backup":
        import gzip
        import json
        import sqlite3
        from contextlib import closing

        folder = Path(sys.argv[2])
        assert (
            json.loads((folder / "settings.json").read_text(encoding="utf-8"))["role"]
            == "awper"
        )
        with closing(
            sqlite3.connect(
                (folder / "data/vodcoach.sqlite").as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            rows = db.execute("select payload from analyses").fetchall()
            assert len(rows) == 2
            for (raw,) in rows:
                with gzip.open(
                    folder
                    / "data/vodcoach.sqlite.telemetry"
                    / json.loads(raw)["_telemetry_file"],
                    "rt",
                    encoding="utf-8",
                ) as f:
                    assert len(json.load(f)["map_snapshots"]) == 1600
        with closing(
            sqlite3.connect(
                (folder / "data/pro_knowledge.sqlite3").as_uri() + "?mode=ro", uri=True
            )
        ) as db:
            assert (
                db.execute("select note from private_notes").fetchone()[0]
                == "Проверка обновления"
            )
    else:
        assert sys.argv[1] in ("verify", "verify-upgraded")
        verify(sys.argv[2], "0000000000000001", "1", "deaths", 2, "support", 1,
               upgraded=sys.argv[1] == "verify-upgraded")
