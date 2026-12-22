"""Versioned local export/import bundles. No cloud backend is implemented."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .store import Store

BUNDLE_VERSION = 1
MAX_BUNDLE_BYTES = 512 * 1024 * 1024
MAX_BUNDLE_ANALYSES = 100_000


def export_bundle(store: Store, path: str | Path) -> int:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    rows = store.export_rows()
    data = {"version": BUNDLE_VERSION, "analyses": rows}
    temporary = target.with_name(target.name + f".{os.getpid()}.tmp")
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return len(rows)


def import_bundle(store: Store, path: str | Path) -> int:
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError("Файл бандла не найден")
    if source.stat().st_size > MAX_BUNDLE_BYTES:
        raise ValueError("Файл бандла превышает лимит 512 MiB")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Файл бандла содержит некорректный JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Корень бандла должен быть JSON-объектом")
    if data.get("version") != BUNDLE_VERSION:
        raise ValueError(f"Неподдерживаемая версия бандла: {data.get('version')}")
    analyses = data.get("analyses")
    if not isinstance(analyses, list) or len(analyses) > MAX_BUNDLE_ANALYSES:
        raise ValueError(f"Поле analyses должно быть списком не более {MAX_BUNDLE_ANALYSES} записей")
    # Validate the entire bundle before writing anything, so malformed input cannot
    # leave a partially imported archive.
    validated = []
    for index, row in enumerate(analyses):
        if not isinstance(row, dict) or not isinstance(row.get("result"), dict):
            raise ValueError(f"Некорректная запись analyses[{index}]")
        result = row["result"]
        if not all(isinstance(result.get(key), str) and result.get(key) for key in ("match_id", "steamid", "map_name", "player_name", "role_used")):
            raise ValueError(f"В analyses[{index}].result отсутствуют обязательные строковые поля")
        source_path = row.get("source_path", "")
        if not isinstance(source_path, str):
            raise ValueError(f"В analyses[{index}].source_path должен быть строкой")
        validated.append((result, source_path))
    for result, source_path in validated:
        store.save(result, source_path)
    return len(validated)
