"""Measure replay tick progression in a running local app, using an actual demo.

Requires Python Playwright and Chromium. Use an isolated app profile when
supplying --game because the application remembers the selected installation.
"""
import argparse
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

MEASURE = """async ({speed, start}) => {
  const slider = document.querySelector('#tick');
  const play = document.querySelector('#play');
  const rate = document.querySelector('#speed');
  slider.value = start;
  slider.dispatchEvent(new Event('input'));
  if (+slider.value !== start) throw Error('Start tick outside the current round');
  rate.value = String(speed);
  rate.dispatchEvent(new Event('change'));
  const before = performance.now();
  play.click();
  const after = performance.now();
  let stamp = after;
  do {
    stamp = await new Promise(requestAnimationFrame);
  } while (stamp - after < 400);
  const tick = +slider.value;
  if (play.textContent === '▶') throw Error('Replay ended before sampling');
  play.click();
  await new Promise(requestAnimationFrame);
  return {tick, paused: +slider.value, minMs: stamp-after, maxMs: stamp-before,
          selection: document.querySelector('#player').value};
}"""


def check(page, args):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    if args.game:
        def choose_game(dialog):
            if dialog.type == "prompt" and "CS2" in dialog.message:
                dialog.accept(str(args.game.resolve()))
            else:
                dialog.dismiss()

        page.on("dialog", choose_game)
    page.set_default_timeout(2_400_000)
    query = urlencode({"demo": str(args.demo.resolve(strict=True))})
    page.goto(f"http://127.0.0.1:{args.port}/3d-viewer/?{query}")
    page.wait_for_function(
        """() => document.querySelector('#loading .error') ||
            /Оригинальные модели CT|Модель (CT|T) подключена|Модели не подключены|Оригинальные агенты недоступны|Модели агентов не загружены/.test(
              document.querySelector('#status').textContent)""",
        polling=500,
    )
    if page.locator("#loading .error").count():
        raise AssertionError(page.inner_text("#loading .error"))
    status = page.inner_text("#status")
    if "Оригинальные модели CT/T загружены" not in status:
        raise AssertionError(status)
    page.locator(".hud-player[data-steamid]").first.dispatch_event("pointerdown")
    selection = page.input_value("#player")
    if not selection:
        raise AssertionError("HUD did not select a player")
    start = args.tick if args.tick is not None else int(page.input_value("#tick"))
    if args.camera_frames:
        args.camera_frames.mkdir(parents=True, exist_ok=True)
        end = int(page.locator("#tick").get_attribute("max"))
        later = min(start + round(args.tick_rate), end)
        if later <= start:
            raise AssertionError("Camera test requires a tick before the end of round one")
        for index, (mode, tick) in enumerate([
            ("follow", start), ("pov", start), ("follow", later), ("follow", start),
        ]):
            page.evaluate("""async ([mode,tick]) => {
                document.getElementById(mode).click();
                const slider = document.querySelector('#tick');
                slider.value = tick;
                slider.dispatchEvent(new Event('input'));
                await new Promise(requestAnimationFrame);
                await new Promise(requestAnimationFrame);
            }""", [mode, tick])
            if int(page.input_value("#tick")) != tick or page.input_value("#player") != selection:
                raise AssertionError(f"Lost player or tick in {mode} at {tick}")
            if not page.locator(f"#{mode}").evaluate("button => button.classList.contains('active')"):
                raise AssertionError(f"Could not switch camera to {mode}")
            if mode == "pov":
                for layout, teams in (("clean", False), ("cast", True), ("game", False)):
                    page.select_option("#pov-layout", layout)
                    if page.locator("#hud-ct-roster").is_visible() != teams:
                        raise AssertionError(f"Incorrect team visibility for {layout}")
                    if page.input_value("#player") != selection or int(page.input_value("#tick")) != tick:
                        raise AssertionError(f"Lost selection or tick switching to {layout}")
                page.wait_for_function("!document.body.innerText.includes('POV · загрузка')")
            elif page.locator("#pov-layout").is_visible() or page.locator("#pov-game").is_visible():
                raise AssertionError("POV overlay remained visible after leaving first person")
            page.screenshot(path=args.camera_frames / f"{index}-{mode}-{tick}.png")
    for speed in [1, 2, 4, 8]:
        result = page.evaluate(MEASURE, {"speed": speed, "start": start})
        per_ms = args.tick_rate * speed / 1000
        low = start + per_ms * result["minMs"]
        high = start + per_ms * result["maxMs"]
        tick = result["tick"]
        print(f"×{speed} {start} → {tick}, expected {low:.2f}–{high:.2f} before rounding")
        if not low - 1 <= tick <= high or tick <= start:
            raise AssertionError("Replay clock drifted or did not advance")
        if result["paused"] != tick or result["selection"] != selection:
            raise AssertionError("Pause or player selection changed")
    if errors:
        raise AssertionError(errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--demo", type=Path, required=True)
    parser.add_argument("--game", type=Path)
    parser.add_argument("--tick", type=int, help="Tick inside round one")
    parser.add_argument("--tick-rate", type=float, default=64)
    parser.add_argument("--camera-frames", type=Path, help="Verify POV and follow after seek, save screenshots here")
    parser.add_argument("--chromium")
    parser.add_argument("--software", action="store_true")
    options = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=options.chromium,
            args=["--enable-unsafe-swiftshader"] if options.software else [],
        )
        try:
            check(browser.new_page(), options)
        finally:
            browser.close()
