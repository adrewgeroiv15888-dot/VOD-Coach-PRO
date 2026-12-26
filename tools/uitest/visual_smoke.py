"""Run against a local app with a full Mirage analysis first in history.

Install playwright and its Chromium, then run python tools/uitest/visual_smoke.py PORT.
Uses an ephemeral browser profile and blocks outbound requests.
"""

import argparse
from pathlib import Path
from shutil import which

from playwright.sync_api import expect, sync_playwright


def verify(port, scaling=False):
    origin = f"http://127.0.0.1:{port}"
    cover = Path(__file__).resolve().parents[2] / "vodcoach/web/mirage.webp"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(120000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(origin + "/")
                else route.abort()
            ),
        )
        page.goto(origin)
        page.locator('#nav [data-page="history"]').click()
        page.locator("[data-match]").first.click()
        page.wait_for_function(
            'analysis?.map_name==="de_mirage" && allSnapshots.length>0', timeout=120000
        )
        sizes = [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440)]
        if scaling:
            sizes = [(1536, 864), (1280, 720)]
            cdp = page.context.new_cdp_session(page)
        for width, height in sizes:
            page.set_viewport_size({"width": width, "height": height})
            if scaling:
                scale = 1920 / width
                cdp.send("Emulation.setDeviceMetricsOverride", {
                    "width": width, "height": height, "deviceScaleFactor": scale, "mobile": False
                })
                assert page.evaluate("devicePixelRatio") == scale
            print(f"Testing {width}x{height}", flush=True)
            for name in [
                "review",
                "profile",
                "demo", "economy", "performance", "settings",
                "weapons",
                "utility",
                "tactical",
                "episodes",
                "coach",
                "compare",
                "history",
                "training",
                "goals",
                "knowledge",
                "replay",
                "3d",
            ]:
                print(name, flush=True)
                page.locator(f'#nav [data-page="{name}"]').click()
                pane = page.locator("#page-" + name)
                expect(pane).to_be_visible()
                if name == "review":
                    expect(pane.locator(".match-stats .ti-chart")).to_be_visible()
                    slot = pane.locator(".match-cover.mirage .art-slot").first
                    slot.locator("input").set_input_files(cover)
                    expect(slot.locator("img")).to_be_visible()
                    page.locator('#nav [data-page="profile"]').click()
                    page.locator('#nav [data-page="review"]').click()
                    expect(slot.locator("img")).to_be_visible()
                    slot.locator(".reset-art").click()
                    expect(slot.locator("img")).to_have_count(0)
                if name in ("weapons", "utility"):
                    breakdown = pane.locator(".breakdown")
                    expect(breakdown).to_be_visible()
                    values = breakdown.locator(".legend b").all_text_contents()
                    assert int(breakdown.locator(".wheel strong").inner_text()) == sum(map(int, values))
                if name == "tactical":
                    known = page.evaluate("""analysis.rounds.filter(
                        r => ["CT","T"].includes(r.player_side) && r.won != null).length""")
                    if page.evaluate("analysis.postplants?.length"):
                        expect(pane.locator("#postplants tbody tr")).to_have_count(
                            page.evaluate("analysis.postplants.length")
                        )
                        with page.expect_response("**/api/pro-knowledge/similar") as response:
                            pane.locator("[data-plant]").first.click()
                        assert response.value.ok
                        expect(pane.locator("#plant-examples button")).to_be_visible()
                    assert known > 0
                    expect(pane.locator(".side-rounds button")).to_have_count(known)
                if name == "replay":
                    expect(pane.locator("#replayRounds [aria-current=step]")).to_have_count(1)
                if name in ("replay", "3d"):
                    assert pane.evaluate("s=>s.scrollHeight<=s.clientHeight+1"), (name,width,"vertical")
                if name == "replay":
                    expect(pane.locator(".map-hud-roster-player .life").first).to_be_visible()
                if name == "history":
                    expect(pane.locator(".archive-summary")).to_be_visible()
                if name == "coach":
                    expect(pane.locator(".brief .ti-ring")).to_be_visible()
                    page.select_option('[data-assignment="CT"]', value="anchor")
                    page.locator('#round-roles summary').click()
                    inherited = page.evaluate('window.tactical.roundRoles()[1] || null')
                    page.select_option('[data-assignment="R1"]', value="awper")
                    assert page.evaluate('window.tactical.roundRoles()[1]') == "awper"
                    page.select_option('[data-assignment="R1"]', value="")
                    assert page.evaluate('window.tactical.roundRoles()[1] || null') == inherited
                    page.select_option('[data-assignment="CT"]', value="")
                if name == "episodes":
                    picker = pane.locator("#ti-categories select")
                    picker.select_option(index=1)
                    chosen = picker.input_value()
                    visible = pane.locator(".ti-moment:visible [data-key-moment-tick]")
                    assert visible.count() and visible.evaluate_all("(a,n)=>a.every(b=>b.dataset.round===n)", chosen)
                    picker.select_option(index=0)
                    expect(
                        pane.locator(".ti-preview svg circle").first
                    ).to_be_attached()
                if name == "compare":
                    before = page.locator("#compareResult h2").first.inner_text()
                    current = page.input_value("#compareA")
                    other = page.input_value("#compareB")
                    target = page.locator("#compareA option").evaluate_all(
                        "(opts,exclude)=>opts.find(o=>!exclude.includes(o.value))?.value",
                        [current, other],
                    )
                    assert target and target not in (current, other)
                    page.select_option("#compareA", value=target)
                    assert page.input_value("#compareA") == target
                    assert (
                        page.locator("#compareResult h2").first.inner_text() != before
                    )
                    page.click('#nav [data-page="episodes"]')
                    page.click('#nav [data-page="compare"]')
                    assert (
                        page.input_value("#compareA") == target
                        and page.input_value("#compareB") == other
                    )
                    expect(pane.locator(".duel-chart")).to_have_count(2)
                assert pane.evaluate("""s => s.scrollWidth === s.clientWidth &&
                    document.documentElement.scrollWidth === innerWidth"""), (
                    name,
                    width,
                )
        page.click('#nav [data-page="settings"]')
        page.select_option("#ti-lang", "en")
        page.select_option("#ti-theme", "contrast")
        page.select_option("#ti-speed", "2")
        page.click("#ti-fold")
        page.reload()
        expect(page.locator("#ti-fold")).to_have_attribute("aria-expanded", "false")
        expect(page.locator("#ti")).to_have_attribute("data-theme", "contrast")
        expect(page.locator('#nav [data-page="review"]')).to_have_attribute("aria-label", "Match Overview")
        assert page.evaluate("replay2dSpeed") == 2
        browser.close()
        assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--scaling", action="store_true", help="Emulate 125%% and 150%% at Full HD")
    args = parser.parse_args()
    verify(args.port, args.scaling)
