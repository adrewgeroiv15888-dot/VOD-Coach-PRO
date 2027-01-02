"""Check Mirage R4 in a local test instance with the 910 match first in history.

Use an already populated cache without provider credentials by default.
--live permits a paid first request on a fresh instance. Never run in CI.
"""
import argparse
from shutil import which

from playwright.sync_api import sync_playwright


def check(port, live):
    errors = []
    previous = None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=which("chromium"))
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        if not live:
            status = page.request.get(f"http://127.0.0.1:{port}/api/system")
            if not status.ok or status.json()["ai_configured"]:
                raise RuntimeError("Run cached checks on a test server without API keys")
        for attempt in range(2):
            page.goto(f"http://127.0.0.1:{port}")
            page.click('#nav [data-page="history"]')
            page.locator("[data-match]").first.click()
            page.wait_for_function(
                'analysis?.map_name==="de_mirage" && allSnapshots.length>0',
                timeout=120000,
            )
            card = page.locator(".ti-moment").filter(
                has=page.locator('[data-key-moment-tick="32998"][data-round="4"]')
            )
            page.click('#nav [data-page="episodes"]')
            assert card.count() == 1
            with page.expect_response("**/api/explain-moment", timeout=120000) as event:
                card.locator("[data-review]").click()
            response = event.value
            assert response.ok, response.status
            finding = response.request.post_data_json["finding"]
            metrics = finding["metrics"]
            window = metrics["episode"]
            assert finding["map_name"] == "de_mirage" and finding["round"] == 4
            assert metrics["tick"] == 32998 and window["start"] < 32998 < window["end"]
            assert window["player"] == page.evaluate("String(selected)")
            assert finding["position_samples"]
            assert any(s["tick"] == 32998 for s in metrics["shots"])
            result = response.json()
            assert result["cache_hit"] == (attempt > 0 or not live)
            answer = result["text"]
            assert answer.strip() and (previous is None or previous == answer)
            previous = answer
            card.locator("output button").click()
            coach = page.locator("#coachEpisodes")
            assert coach.is_visible() and answer in coach.text_content()
            print("R4 OK, cache hit", result["cache_hit"])
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    check(args.port, args.live)
