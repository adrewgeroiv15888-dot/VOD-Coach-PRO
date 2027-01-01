"""Valve-derived CS2 radar assets, cached locally and independent of demo parsers.

Metadata and radar images are maintained from the current CS2 game depot by
MurkyYT/cs2-map-icons. The cache keeps existing maps usable while offline.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
import uuid
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse
from urllib.request import Request, urlopen

MANIFEST_URL = "https://raw.githubusercontent.com/MurkyYT/cs2-map-icons/main/data/available.json"
CACHE_TTL = 24 * 60 * 60
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_RADAR_BYTES = 32 * 1024 * 1024
ASSET_HOST = "raw.githubusercontent.com"
ASSET_PATH_PREFIX = "/MurkyYT/cs2-map-icons/"
# Serialize cache publication within the local server, including on Windows.
_CACHE_WRITE_LOCK = Lock()


class MapAssetError(RuntimeError):
    pass


class MapAssetUnavailable(MapAssetError):
    pass


def _cache_root(cache_dir: str | Path | None = None) -> Path:
    if cache_dir is not None:
        root = Path(cache_dir)
    else:
        try:
            from .paths import ensure_dirs
            root = ensure_dirs()["data"] / "map_assets"
        except OSError:
            root = Path.home() / ".local" / "share" / "VOD Coach PRO" / "data" / "map_assets"
    root.mkdir(parents=True, exist_ok=True)
    return root

def _validate_asset_url(url: str) -> str:
    try:
        parsed = urlparse(str(url))
        valid = (
            parsed.scheme == "https"
            and parsed.hostname == ASSET_HOST
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and parsed.path.startswith(ASSET_PATH_PREFIX)
        )
    except ValueError:
        valid = False
    if not valid:
        raise MapAssetError("URL радарного ресурса не входит в разрешённый HTTPS-каталог")
    return str(url)


def _read_url(url: str, timeout: int = 20, max_bytes: int = MAX_RADAR_BYTES) -> bytes:
    safe_url = _validate_asset_url(url)
    request = Request(safe_url, headers={"User-Agent": "VODCoachPRO/1.0"})
    with urlopen(request, timeout=timeout) as response:
        final_url = getattr(response, "geturl", lambda: safe_url)()
        _validate_asset_url(final_url)
        payload = response.read(max_bytes + 1)
    if len(payload) > max_bytes:
        raise MapAssetError(f"Сетевой ресурс превышает допустимый размер ({max_bytes} байт)")
    return payload


def load_manifest(cache_dir: str | Path | None = None, *, force_refresh: bool = False) -> dict:
    root = _cache_root(cache_dir)
    path = root / "available.json"
    fresh = path.is_file() and time.time() - path.stat().st_mtime < CACHE_TTL
    if force_refresh or not fresh:
        try:
            payload = _read_url(MANIFEST_URL, timeout=15, max_bytes=MAX_MANIFEST_BYTES)
            parsed = json.loads(payload.decode("utf-8"))
            if not isinstance(parsed.get("maps"), dict):
                raise TypeError("manifest maps must be a dictionary")
            tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
            try:
                tmp.write_bytes(payload)
                with _CACHE_WRITE_LOCK:
                    tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
        except Exception as exc:
            if not path.is_file():
                raise MapAssetUnavailable(f"Не удалось получить каталог радаров CS2: {exc}") from exc
    return _read_manifest(path)


def _read_manifest(path: Path) -> dict:
    try:
        with path.open("rb") as stream:
            body = stream.read(MAX_MANIFEST_BYTES + 1)
        if len(body) > MAX_MANIFEST_BYTES:
            raise ValueError("слишком большой каталог")
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("maps"), dict):
            raise TypeError("нет списка карт")
        return data
    except (OSError, ValueError, TypeError) as exc:
        raise MapAssetError(f"Кэш каталога радаров повреждён: {exc}") from exc


def get_map_asset(map_name: str, *, lower: bool = False,
                  cache_dir: str | Path | None = None) -> dict:
    name = str(map_name or "").strip().lower()
    if not name or len(name) > 48 or not all(c.isalnum() or c == "_" for c in name):
        raise MapAssetError("Некорректное имя карты")
    root = _cache_root(cache_dir)
    # An expired index and its revision-specific image still form a local pair.
    # Only a miss needs the normal refresh/download path.
    index = root / "available.json"
    if index.is_file() and time.time() - index.stat().st_mtime >= CACHE_TTL:
        try:
            cached = _resolve(root, _read_manifest(index), name, lower)
        except MapAssetError:
            pass
        else:
            if cached["image_path"].is_file():
                return cached
    asset = _resolve(root, load_manifest(root), name, lower)
    target = asset["image_path"]
    if not target.is_file():
        try:
            payload = _read_url(asset["url"])
            if not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("downloaded radar is not PNG")
            tmp = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
            try:
                tmp.write_bytes(payload)
                with _CACHE_WRITE_LOCK:
                    # Another request may have published the same asset while we downloaded.
                    if not target.is_file():
                        tmp.replace(target)
            finally:
                tmp.unlink(missing_ok=True)
        except Exception as exc:
            raise MapAssetUnavailable(f"Не удалось загрузить радар {name}: {exc}") from exc
    return asset


def _resolve(root, manifest, name, lower):
    item = manifest["maps"].get(name)
    if not isinstance(item, dict):
        raise MapAssetError(f"Карта {name} отсутствует в каталоге CS2")
    info = item.get("radar_info")
    if not isinstance(info, dict):
        raise MapAssetError(f"Для карты {name} нет параметров радара")
    try:
        transform = {key: float(info[key]) for key in ("pos_x", "pos_y", "scale")}
        if not all(map(math.isfinite, transform.values())) or transform["scale"] <= 0:
            raise ValueError("scale must be positive")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise MapAssetError(f"Некорректные координаты радара {name}: {exc}") from exc
    transform.update({key: info[key] for key in ("rotate", "zoom") if key in info})
    vertical = info.get("verticalsections") or {}
    radar_paths = item.get("radar_paths") or []
    if not isinstance(radar_paths, list):
        raise MapAssetError("Неверный список радаров")
    candidates = [url for url in radar_paths if isinstance(url, str) and ("_lower_" in url.lower()) == bool(lower)]
    if not candidates:
        raise MapAssetError(f"{'Нижний уровень' if lower else 'Основной радар'} карты {name} отсутствует")
    url = candidates[0]
    suffix = ".png"
    asset_hash = str(item.get("hash") or "latest")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", asset_hash):
        raise MapAssetError("Некорректный идентификатор версии радарного ресурса")
    target = root / f"{name}{'_lower' if lower else ''}-{asset_hash}{suffix}"
    return {
        "map": name, "display_name": item.get("display_name", name),
        "image_path": target, "transform": transform, "url": url,
        "verticalsections": vertical, "has_lower_level": any(isinstance(u, str) and "_lower_" in u.lower() for u in radar_paths),
        "source": "cs2-map-icons",
    }


def read_radar_png(asset: dict) -> bytes:
    """Serve only the checked bytes from the matching local map entry."""
    name, path = asset["map"], asset["image_path"]
    url = _validate_asset_url(asset["url"])
    if not urlparse(url).path.rsplit("/", 1)[-1].startswith(name + "_") or path.is_symlink():
        raise MapAssetError("Источник радара не соответствует карте")
    with path.open("rb") as stream:
        body = stream.read(MAX_RADAR_BYTES + 1)
    if (len(body) > MAX_RADAR_BYTES or not body.startswith(b"\x89PNG\r\n\x1a\n")
            or body[12:16] != b"IHDR" or not body.endswith(b"IEND\xaeB\x60\x82")):
        raise MapAssetError("Некорректный PNG радара")
    # This specific cached revision is also pinned in the local report reader.
    if path.name == "de_mirage-0440429f.png":
        info = asset["transform"]
        if (hashlib.sha256(body).hexdigest() != "5de1cc16362e538dc5f4561a24661cb1fb1c15c77ec289e32b44c0fc07bfb85b"
                or (info["pos_x"], info["pos_y"], info["scale"]) != (-3230, 1713, 5)):
            raise MapAssetError("Радар или его калибровка не соответствует версии")
    return body


def project_world_to_radar(info: dict, x: float, y: float) -> tuple[float, float]:
    scale = float(info["scale"])
    return (float(x) - float(info["pos_x"])) / scale, (float(info["pos_y"]) - float(y)) / scale


def radar_level(info: dict, z: float) -> str:
    for name, section in (info.get("verticalsections") or {}).items():
        if float(section.get("AltitudeMin", -float("inf"))) <= float(z) < float(section.get("AltitudeMax", float("inf"))):
            return str(name)
    return "default"
