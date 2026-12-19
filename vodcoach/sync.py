"""Cloud sync groundwork: a portable, versioned export/import bundle. No cloud backend is implemented;
any backend (S3, WebDAV, own server) can move this file. Importing merges by (match_id, steamid)."""
from __future__ import annotations

import json
from pathlib import Path

from .store import Store

BUNDLE_VERSION = 1


def export_bundle(store: Store, path: str | Path) -> int:
    rows = store.export_rows()
    data = {"version": BUNDLE_VERSION, "analyses": rows}
    Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return len(rows)


def import_bundle(store: Store, path: str | Path) -> int:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != BUNDLE_VERSION:
        raise ValueError(f"Неподдерживаемая версия бандла: {data.get('version')}")
    for a in data["analyses"]:
        store.save(a["result"], a.get("source_path", ""))
    return len(data["analyses"])
