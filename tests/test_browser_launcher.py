from types import SimpleNamespace

import pytest

from vodcoach import __main__ as launcher


def test_browser_is_opt_in_and_respects_required_webview(monkeypatch):
    monkeypatch.delenv("VODCOACH_REQUIRE_WEBVIEW", raising=False)
    calls = []
    monkeypatch.setattr(launcher, "run_gui", lambda **kwargs: calls.append(kwargs))
    launcher.main([])
    launcher.main(["gui"])
    launcher.main(["browser"])
    monkeypatch.setenv("VODCOACH_REQUIRE_WEBVIEW", "1")
    with pytest.raises(SystemExit):
        launcher.main(["browser"])
    assert calls == [{}, {}, {"browser": True}]


def test_browser_controller_keeps_same_address_until_closed(monkeypatch):
    import ctypes
    import webbrowser

    url = "http://127.0.0.1:17452/"
    opened, messages = [], []

    def launch(address):
        opened.append(address)
        if len(opened) == 1:
            raise OSError("no default browser")
        return True

    def message(parent, body, title, flags):
        messages.append(body)
        return 1 if len(messages) == 1 else 2

    monkeypatch.setattr(launcher, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(webbrowser, "open", launch)
    monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(MessageBoxW=message)), raising=False)
    launcher._browser_window(url, 17452)
    assert opened == [url, url]
    assert "вручную" in messages[0]
    assert all(url in text and "завершить" in text for text in messages)
