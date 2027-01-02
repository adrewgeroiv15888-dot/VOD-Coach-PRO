from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import socket
import sys
import threading
import time


def _free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def _browser_window(url: str, port: int) -> None:
    """Keep the local app under user control, independently of browser tabs."""
    import webbrowser

    while True:
        try:
            opened = webbrowser.open(url)
        except (OSError, webbrowser.Error):
            opened = False
        status = "Aqviro работает на этом компьютере." if opened else "Откройте этот адрес в браузере вручную."
        message = (f"{status}\n{url}\n\nОставьте это окно открытым, пока работаете в браузере. "
                   "Закрытие вкладки не завершает Aqviro.\n\n"
                   "ОК — открыть браузер ещё раз.\nОтмена или × — завершить Aqviro и остановить локальный сервер.")
        if sys.platform != "win32":
            try:
                action = input(f"{status} {url}\nВведите + для открытия или нажмите Enter для выхода: ")
            except EOFError:
                return
            if action != "+":
                return
            continue
        import ctypes

        # MB_OKCANCEL | MB_ICONINFORMATION. No HTTP control channel.
        result = ctypes.windll.user32.MessageBoxW(None, message, f"Aqviro · Браузер ({port})", 0x41)
        if not result:
            raise ctypes.WinError()
        if result != 1:
            return


def run_gui(*, browser: bool = False) -> int:
    import logging

    import uvicorn

    from . import __version__
    from .logging_setup import setup_logging, show_fatal
    from .paths import ensure_dirs
    from .settings import Settings
    dirs = ensure_dirs()
    log_path = setup_logging(dirs["logs"])
    log = logging.getLogger("vodcoach")
    try:
        log.info("Запуск zequant %s; home=%s; frozen=%s", __version__, dirs["home"], getattr(sys, "frozen", False))
        if dirs["fallback"]:
            log.warning("Основная папка недоступна, используется запасная: %s", dirs["home"])
        from .server import create_app
        port = _free_port()
        # log_config=None: uvicorn's default console logging crashes in a windowed EXE (sys.stdout is None)
        app = create_app()
        settings = Settings(dirs["home"] / "settings.json")
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
        server_thread = threading.Thread(target=server.run, daemon=True, name="uvicorn")
        server_thread.start()
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        if not server.started:
            raise RuntimeError("Локальный сервер интерфейса не запустился")
        url = f"http://127.0.0.1:{port}/"
        log.info("Сервер запущен: %s", url)
        if browser:
            try:
                _browser_window(url, port)
            finally:
                server.should_exit = True
                server_thread.join(timeout=30)
            if server_thread.is_alive():
                raise RuntimeError("Не удалось завершить локальный сервер за 30 секунд")
            log.info("Локальный режим браузера завершён")
            return 0
        try:
            import webview

            class Api:
                def pick_file(self):
                    r = webview.windows[0].create_file_dialog(
                        webview.OPEN_DIALOG, file_types=("CS2 demo (*.dem;*.gz;*.bz2;*.zst)", "All files (*.*)"))
                    return r[0] if r else None

            s = settings.get()
            webview.create_window("zequant", url, width=s["window_width"], height=s["window_height"],
                                  js_api=Api(), background_color="#0f1115")
            webview.start(private_mode=False, storage_path=str(dirs["home"] / "webview"))
            log.info("Окно закрыто пользователем")
            server.should_exit = True
            server_thread.join(timeout=10)
            if server_thread.is_alive():
                log.warning("Локальный сервер не завершился за 10 секунд после закрытия окна")
        except Exception:
            log.exception("Встроенное окно недоступно (нет WebView2?) — открываю в браузере")
            if os.environ.get("VODCOACH_REQUIRE_WEBVIEW") == "1":
                raise
            import webbrowser
            webbrowser.open(url)
            while True:
                time.sleep(1)  # keep serving until the process is closed/killed
        return 0
    except Exception as e:
        log.critical("Фатальная ошибка запуска", exc_info=True)
        show_fatal(f"Не удалось запустить программу: {e}", log_path)
        return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="vodcoach")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("gui")
    sub.add_parser("replay", help="Открыть автономный разбор DEM и ZQ2 в браузере")
    sub.add_parser("browser", help="Открыть локальное приложение в системном браузере")
    z = sub.add_parser("export-zqa", help="Сохранить подготовленную карту для личного просмотра")
    for flag in ("--map", "--map-key", "--agent-key", "--out"):
        z.add_argument(flag)
    z.add_argument("--quick", action="store_true")
    z.add_argument("--personal-use", action="store_true")
    a = sub.add_parser("players"); a.add_argument("demo")
    a = sub.add_parser("analyze"); a.add_argument("demo"); a.add_argument("--steamid", required=True)
    a.add_argument("--role", default="auto", choices=["auto", "rifler", "awper"]); a.add_argument("--team", action="store_true")
    a.add_argument("--json", action="store_true")
    a = sub.add_parser("plan"); a.add_argument("--steamid", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "export-zqa":
        from . import zqa
        return zqa.main(args)
    if args.cmd in ("browser", "replay"):
        if os.environ.get("VODCOACH_REQUIRE_WEBVIEW") == "1":
            ap.error("В этом режиме требуется встроенное окно")
        if args.cmd == "replay":
            from .offline_replay import serve
            try:
                serve(_browser_window)
            except (OSError, ValueError):
                message = "Не удалось открыть автономный повтор. Проверьте целостность сборки и доступность локального порта."
                if sys.platform == "win32":
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(None, message, "Aqviro", 0x10)
                else:
                    print(message, file=sys.stderr)
                return 1
            return 0
        return run_gui(browser=True)
    if args.cmd in (None, "gui"):
        return run_gui()
    from . import parser
    from .engine import analyze
    from .models import Role
    from .store import Store
    try:
        if args.cmd == "players":
            m = parser.load_demo(args.demo)
            for sid, p in m.players.items():
                print(sid, p["name"], p["team"] or "")
        elif args.cmd == "analyze":
            m = parser.load_demo(args.demo)
            res = analyze(m, args.steamid, Role(args.role), args.team).to_dict()
            Store().save(res, args.demo)
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                print(f"{res['map_name']} · {res['player_name']} · роль: {res['role_used']}")
                for f in res["findings"]:
                    print(f"[{f['level'].upper()} · {f['confidence_label']}] {f['title']}\n    {f['summary']}")
        elif args.cmd == "plan":
            from .recurring import recurring_patterns
            from .training import build_plan
            print(json.dumps(build_plan(recurring_patterns(Store(), args.steamid)), ensure_ascii=False, indent=2))
    except parser.DemoParseError as e:
        print(f"Ошибка: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    # Required for multiprocessing workers in the packaged Windows executable.
    # Without this, a spawned worker may re-enter the GUI entry point instead of
    # running multiprocessing.spawn_main, leaving analysis jobs and polling stuck.
    multiprocessing.freeze_support()
    sys.exit(main())
