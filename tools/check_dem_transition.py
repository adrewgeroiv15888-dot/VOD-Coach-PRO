"""Local end-to-end check against a running VOD Coach PRO instance. No upload."""

import argparse
import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright


def check(page, url, mid, sid, round_no, kind, floor):
    page.goto(url)
    page.locator('#nav [data-page="history"]').click()
    page.locator(f'[data-match="{mid}"][data-player="{sid}"]').click()
    page.wait_for_function(
        "([m,s])=>analysis?.match_id===m && analysis.steamid===s && allSnapshots.length>0",
        arg=[mid, sid],
    )
    page.locator('#nav [data-page="tactical"]').click()
    e = page.evaluate(
        """([r,k])=>{let i=analysis.tactical_episodes.findIndex(e=>e.round===r&&e.kind===k);
        if(i<0)throw Error("Episode not found");return {i,...episodeWindow(analysis.tactical_episodes[i])}}""",
        [round_no, kind],
    )
    page.locator(
        f'#ti-evidence button[data-tactic="{e["i"]}"]:not([data-spatial])'
    ).click()
    ready = """([r,t,s])=>!document.querySelector("#page-replay").classList.contains("hidden") &&
        roundNum===r && replaySelected===s && Math.round(replayRoundStart+replaySeconds*replayTickRate)===t"""
    state = [round_no, e["start"], sid]
    page.wait_for_function(ready, arg=state)
    if floor:
        page.select_option("#floorMode", "auto")
        page.wait_for_function(
            """level=>replayFloor(currentFrame().find(p=>String(p.steamid)===replaySelected)?.z)===level &&
           !document.querySelector(level==="lower"?"#mapLowerPanel":"#mapUpperPanel").hidden""",
            arg=floor,
        )
    print("2D", round_no, e["start"], floor, flush=True)
    page.click("#resume3d")
    view = page.frame_locator("#viewerFrame")
    view.locator("#return2d").wait_for(state="visible")
    page.wait_for_function(
        """()=>{const doc=document.querySelector('#viewerFrame').contentDocument;
        return /Оригинальные модели CT|Модель (CT|T) подключена|Модели не подключены|Оригинальные агенты недоступны|Модели агентов не загружены/.test(doc?.querySelector('#status')?.textContent)}""",
        polling=500,
    )
    actual = [
        int(view.locator("#round").input_value()),
        int(view.locator("#tick").input_value()),
        view.locator("#player").input_value(),
    ]
    assert actual == state, (actual, state)
    print("3D", round_no, actual[1], flush=True)
    view.locator("#return2d").click()
    page.wait_for_function(ready, arg=state)
    print("2D return OK", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("url", "match", "player", "episode"):
        p.add_argument(name)
    args = p.parse_args()
    if urlparse(args.url).hostname != "127.0.0.1":
        p.error("Use local server only")
    with sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome")
            if os.name == "nt"
            else pw.chromium.launch(
                executable_path="/usr/bin/chromium",
                args=["--enable-unsafe-swiftshader"],
            )
        )
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(300000)
        for episode in args.episode.split(","):
            r, k, *floor = episode.split(":")
            check(
                page,
                args.url,
                args.match,
                args.player,
                int(r),
                k,
                floor[0] if floor else None,
            )
        browser.close()
