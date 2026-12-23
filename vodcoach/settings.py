"""User settings persisted between runs (settings.json). Atomic writes; a corrupt file is set aside, never crashes the app."""
from __future__ import annotations

import json
import logging
import base64
import ctypes
from ctypes import wintypes
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("vodcoach.settings")


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    """Encrypt/decrypt a small secret for the current Windows user with DPAPI."""
    if os.name != "nt":
        raise OSError("Windows DPAPI is available only on Windows")

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD),
                    ("pbData", ctypes.POINTER(ctypes.c_byte))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    source_buffer = ctypes.create_string_buffer(data)
    source = DATA_BLOB(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_byte)))
    entropy_bytes = b"VODCoachPRO:ai_api_key:v1"
    entropy_buffer = ctypes.create_string_buffer(entropy_bytes)
    entropy = DATA_BLOB(len(entropy_bytes), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_byte)))
    result = DATA_BLOB()
    flags = 0x1
    local_free = kernel32.LocalFree
    local_free.argtypes = [ctypes.c_void_p]
    local_free.restype = ctypes.c_void_p
    description = ctypes.c_wchar_p()
    try:
        if protect:
            fn = crypt32.CryptProtectData
            fn.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.c_wchar_p,
                           ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                           ctypes.c_uint32, ctypes.POINTER(DATA_BLOB)]
            fn.restype = ctypes.c_int
            ok = fn(ctypes.byref(source), "VOD Coach PRO API key", ctypes.byref(entropy),
                    None, None, flags, ctypes.byref(result))
        else:
            fn = crypt32.CryptUnprotectData
            fn.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.POINTER(ctypes.c_wchar_p),
                           ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p,
                           ctypes.c_uint32, ctypes.POINTER(DATA_BLOB)]
            fn.restype = ctypes.c_int
            ok = fn(ctypes.byref(source), ctypes.byref(description), ctypes.byref(entropy),
                    None, None, flags, ctypes.byref(result))
        if not ok:
            raise OSError(ctypes.get_last_error(), "Windows DPAPI operation failed")
        return ctypes.string_at(result.pbData, result.cbData)
    finally:
        if result.pbData:
            local_free(ctypes.cast(result.pbData, ctypes.c_void_p))
        if description:
            local_free(ctypes.cast(description, ctypes.c_void_p))


def _encode_secret(value: str) -> str:
    if os.name != "nt" or not value:
        return value
    encrypted = _dpapi(value.encode("utf-8"), protect=True)
    return "dpapi:v1:" + base64.b64encode(encrypted).decode("ascii")


def _decode_secret(value: str) -> str:
    if not value.startswith("dpapi:v1:"):
        return value
    if os.name != "nt":
        raise OSError("This API key is protected for its original Windows user")
    encrypted = base64.b64decode(value[len("dpapi:v1:"):], validate=True)
    return _dpapi(encrypted, protect=False).decode("utf-8")

DEFAULTS = {
    "schema": 1, "last_demo": "", "last_steamid": "", "role": "auto", "team_analysis": False,
    "ollama_url": "http://127.0.0.1:11434", "ollama_model": "qwen2.5:7b-instruct",
    "ai_provider": "deepseek", "ai_api_key": "", "faceit_api_key": "", "ai_model": "deepseek-flash",
    "window_width": 1280, "window_height": 820,
    "shared_knowledge_auto_sync": False,
    "shared_knowledge_url": "https://raw.githubusercontent.com/adrewgeroiv15888-dot/VOD-Coach-PRO/coach-knowledge/research-data/knowledge.json",
    "cs2_game_path": "", "database_mode": "local", "cloud_database_url": "",
}
LEGACY_SHARED_KNOWLEDGE_URL = "https://raw.githubusercontent.com/adrewgeroiv15888-dot/VOD-Coach-PRO/feature/cs2-replay-final-check/research-data/knowledge.json"
CHOICES = {"role": {"auto", "rifler", "awper"}, "ai_provider": {"deepseek", "ollama", "openai"}, "database_mode": {"local"}}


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
                raise TypeError("корень настроек должен быть объектом")
            cleaned = self._clean(raw)
            if raw.get("ai_provider") == "groq":
                # A stored Groq key is not valid for OpenAI or DeepSeek. Do not
                # silently send it to another provider; require a fresh key.
                cleaned["ai_provider"] = "deepseek"
                cleaned["ai_model"] = "deepseek-flash"
                cleaned["ai_api_key"] = ""
            for secret_name in ("ai_api_key", "faceit_api_key"):
                if secret_name in cleaned:
                    try:
                        cleaned[secret_name] = _decode_secret(cleaned[secret_name])
                    except Exception as secret_error:
                        log.warning("Не удалось расшифровать секрет %s: %s", secret_name, secret_error)
                        cleaned[secret_name] = ""
            self.data.update(cleaned)
            # Migrate plaintext keys from earlier builds to Windows DPAPI.
            if (os.name == "nt" and any(
                raw.get(name) and not str(raw.get(name)).startswith("dpapi:v1:")
                for name in ("ai_api_key", "faceit_api_key")
            )) or raw.get("cloud_database_url") or raw.get("ai_provider") == "groq" or raw.get("shared_knowledge_url") == LEGACY_SHARED_KNOWLEDGE_URL:
                self._write()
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
        # Groq was retired from the release UI. Keep old settings on the
        # OpenAI-compatible path rather than silently sending its key to DeepSeek.
        if raw.get("ai_provider") == "groq":
            out["ai_provider"] = "openai"
            out["ai_model"] = "gpt-6.2-sol"
        elif "ai_provider" in raw and out.get("ai_provider") not in CHOICES["ai_provider"]:
            out["ai_provider"] = "deepseek"

        # Cloud database storage has no adapter yet. Discard legacy URLs rather than
        # retaining unused connection strings (which may contain credentials).
        out["database_mode"] = "local"
        out["cloud_database_url"] = ""

        if out.get("shared_knowledge_url") == LEGACY_SHARED_KNOWLEDGE_URL:
            out["shared_knowledge_url"] = DEFAULTS["shared_knowledge_url"]

        provider = out.get("ai_provider", DEFAULTS["ai_provider"])
        # New installs and all DeepSeek settings use the selected Flash API ID.
        if provider == "deepseek":
            out["ai_model"] = "deepseek-flash"
        elif provider == "openai":
            model = str(out.get("ai_model") or "").strip()
            if model in {"", "gpt-6-luna", "openai/gpt-oss-120b", "deepseek-chat", "deepseek-reasoner", "deepseek-flash"}:
                out["ai_model"] = "gpt-6.2-sol"
        # Older builds stored the Ollama model in ai_model. Preserve custom local
        # model names while keeping the cloud model independently configured.
        if raw.get("ai_provider") == "ollama" and "ollama_model" not in raw:
            legacy_model = str(raw.get("ai_model") or "").strip()
            cloud_models = {"gpt-6-luna", "gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.3-astra", "deepseek-chat", "deepseek-reasoner", "deepseek-flash"}
            if legacy_model and legacy_model not in cloud_models:
                out["ollama_model"] = legacy_model
                out["ai_model"] = "gpt-6.2-sol"
        return out

    def get(self) -> dict:
        with self._lock:
            return dict(self.data)

    def update(self, patch: dict) -> dict:
        with self._lock:
            cleaned = self._clean({**self.data, **patch})
            if "ai_api_key" in cleaned and not cleaned["ai_api_key"].strip():
                cleaned.pop("ai_api_key")
            self.data.update(cleaned)
            self._write()
            return dict(self.data)

    def _write(self) -> None:
        persisted = dict(self.data)
        if os.name == "nt":
            for secret_name in ("ai_api_key", "faceit_api_key"):
                if persisted.get(secret_name):
                    persisted[secret_name] = _encode_secret(persisted[secret_name])
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(persisted, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
