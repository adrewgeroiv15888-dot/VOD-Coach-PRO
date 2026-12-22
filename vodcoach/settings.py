"""User settings persisted between runs (settings.json). Atomic writes; a corrupt file is set aside, never crashes the app."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("vodcoach.settings")

DEFAULTS = {
    "schema": 1, "last_demo": "", "last_steamid": "", "role": "auto", "team_analysis": False,
    "ollama_url": "http://127.0.0.1:11434", "ollama_model": "qwen2.5:7b-instruct",
    "ai_provider": "openai", "ai_api_key": "", "ai_model": "gpt-6-luna",
    "window_width": 1280, "window_height": 820,
    "shared_knowledge_auto_sync": True,
    "shared_knowledge_url": "https://raw.githubusercontent.com/adrewgeroiv15888-dot/VOD-Coach-PRO/coach-knowledge/research-data/knowledge.json",
    "cs2_game_path": "",
}
CHOICES = {"role": {"auto", "rifler", "awper"}, "ai_provider": {"openai", "ollama"}}


class Settings:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.data = dict(DEFAULTS)
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("корень не объект")
            self.data.update(self._clean(raw))
        except Exception as e:
            bad = self.path.with_suffix(f".corrupt-{int(time.time())}")
            try:
                os.replace(self.path, bad)
            except OSError:
                pass
            log.warning("settings.json повреждён (%s), использованы значения по умолчанию; копия: %s", e, bad)
            self.data = dict(DEFAULTS)

    @staticmethod
    def _clean(raw: dict) -> dict:
        out = {}
        for k, v in raw.items():
            if k not in DEFAULTS or isinstance(v, bool) != isinstance(DEFAULTS[k], bool):
                continue
            if not isinstance(v, type(DEFAULTS[k])):
                continue
            if k in CHOICES and v not in CHOICES[k]:
                continue
            out[k] = v
        # Migrate provider choices removed from the release UI.
        if "ai_provider" in raw and out.get("ai_provider") not in CHOICES["ai_provider"]:
            out["ai_provider"] = "openai"
            out["ai_model"] = "gpt-6-luna"
        return out

    def get(self) -> dict:
        with self._lock:
            return dict(self.data)

    def update(self, patch: dict) -> dict:
        with self._lock:
            cleaned = self._clean(patch)
            if "ai_api_key" in cleaned and not cleaned["ai_api_key"].strip():
                cleaned.pop("ai_api_key")
            self.data.update(cleaned)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
            return dict(self.data)
