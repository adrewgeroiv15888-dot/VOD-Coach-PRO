"""Offline, read-only CS2 replay asset collection. Run with python -m tools.collect_universal."""

import hashlib
import json
import re
import sys
import zlib
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from .collect_agents import ROOTS, directory, references
else:
    # Embedded Windows Python runs with an isolated module search path.
    import runpy

    helpers = runpy.run_path(str(Path(__file__).with_name("collect_agents.py")))
    ROOTS, directory, references = (
        helpers[k] for k in ("ROOTS", "directory", "references")
    )

POOL = [
    "de_mirage",
    "de_nuke",
    "de_ancient",
    "de_anubis",
    "de_cache",
    "de_inferno",
    "de_dust2",
]
VISUAL = tuple(
    "." + t + "_c"
    for t in [
        "vmdl",
        "vtex",
        "vmat",
        "vpcf",
        "vsnap",
        "vnmclip",
        "vnmgraph",
        "vnmskel",
        "vcompmat",
        "vpost",
        "vmesh",
        "vanim",
        "vagrp",
        "vskel",
        "vphys",
        "vsurf",
        "vmap",
        "vwrld",
        "vwnod",
        "vents",
        "vlight",
        "vseq",
        "vsmart",
    ]
)
FX = re.compile(
    "smoke|grenade|molotov|incend|explos|bomb|flashbang|fire|c4_|muzzle|tracer|impact"
)
SHADER = re.compile(
    "csgo|character|weapon|complex|lightmap|particle|sky|water|glass|foliage|decal|terrain"
)


def safe(name):
    return all(
        part not in ("", ".", "..") and not part.endswith((" ", "."))
        for part in name.split("/")
    ) and not re.search(r'[\\:*?"<>|\x00-\x1f]', name)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def read(index, record):
    part, offset, length, crc, data = record
    if length:
        path = (
            index
            if part == 32767
            else index.with_name(f"{index.stem.removesuffix('_dir')}_{part:03}.vpk")
        )
        if not path.is_file():
            raise ValueError(f"missing pack {index.parent.name}/{path.name}")
        with path.open("rb") as stream:
            stream.seek(offset)
            data += stream.read(length)
    if zlib.crc32(data) != crc:
        raise ValueError("CRC mismatch")
    return data


def roots(name):
    return (
        name.startswith(("weapons/models/", "models/weapons/"))
        and name.endswith(".vmdl_c")
        or name.endswith((".vnmgraph_c", ".vnmclip_c", ".vnmskel_c", ".vsurf_c"))
        or name.endswith(".vpcf_c")
        and FX.search(name)
        or name.endswith(".vcs")
        and SHADER.search(name)
    )


def dependencies(data):
    return {ref.lower() for ref in references(data) if ref.lower().endswith(VISUAL)}


def collect(folder, target, known):
    index = folder / "pak01_dir.vpk"
    if not index.is_file():
        raise ValueError("Не найден game/csgo/pak01_dir.vpk")
    entries, errors, maps, packs = {}, set(), {}, []
    pending = set(ROOTS)
    for base in (folder, folder.parent / "csgo_core", folder.parent / "core"):
        for pack in [base / "pak01_dir.vpk", *sorted(base.glob("shaders*_dir.vpk"))]:
            if not pack.is_file():
                continue
            print("Индекс", base.name, pack.name, flush=True)
            packs.append(base.name + "/" + pack.name)
            with pack.open("rb") as stream:
                for name, record in directory(stream):
                    name = name.lower()
                    if name.endswith((*VISUAL, ".vcs")):
                        entries.setdefault(name, (pack, record))
                        if roots(name):
                            pending.add(name)
    if not any(n.endswith(".vcs") for n in pending):
        errors.add("No matching compiled shader variants in indexed VPKs")
    stats = {"added": 0, "reused": 0, "bytes": 0, "maps": maps, "packs": packs}
    partial = target.with_suffix(".partial")
    if target.exists():
        raise FileExistsError(target)
    with ZipFile(partial, "x") as out:
        for level in POOL:
            path = folder / "maps" / (level + ".vpk")
            print("Карта", level, flush=True)
            if not path.is_file():
                errors.add(path.name + ": missing map")
                continue
            sha = digest(path)
            maps[level] = sha
            with path.open("rb") as stream:
                embedded = {n.lower(): r for n, r in directory(stream)}
            external = set()
            for name, record in embedded.items():
                if name.endswith(VISUAL) and not name.endswith(".vtex_c"):
                    try:
                        external.update(dependencies(read(path, record)))
                    except ValueError as exc:
                        errors.add(f"{level}/{name}: {exc}")
            pending.update(external - embedded.keys())
            if sha != known.get(path.name):
                out.write(path, "maps/" + path.name)
                stats["bytes"] += path.stat().st_size
        seen = set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            if not safe(name):
                raise ValueError("Unsafe resource path")
            if name not in entries:
                errors.add(name + ": absent from indexes")
                continue
            source, record = entries[name]
            same = known.get(name) == [record[3], record[2] + len(record[4])]
            leaf = name.endswith((".vtex_c", ".vcs"))
            try:
                if not same or not leaf:
                    data = read(source, record)
                if same:
                    stats["reused"] += 1
                else:
                    out.writestr(name, data)
                    stats["added"] += 1
                    stats["bytes"] += len(data)
                if not leaf:
                    pending.update(dependencies(data) - seen)
            except ValueError as exc:
                errors.add(f"{name}: {exc}")
            if len(seen) % 500 == 0:
                print(
                    "Проверено", len(seen), "МБ", stats["bytes"] // 1048576, flush=True
                )
        stats["issues"] = len(errors)
        out.writestr("missing.txt", "\n".join(sorted(errors)))
        out.writestr("report.json", json.dumps(stats, indent=2))
    print("Проверка ZIP…", flush=True)
    with ZipFile(partial) as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError("ZIP CRC mismatch: " + bad)
    partial.rename(target)
    print(
        "Добавлено ресурсов",
        stats["added"],
        "Уже есть",
        stats["reused"],
        "Замечаний",
        len(errors),
    )
    print("Отправьте файл", target)
    return int(bool(errors))


if __name__ == "__main__":
    home = Path(__file__).resolve().parent
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    folder = Path(
        (arg or input("Перетащите game\\csgo\\pak01_dir.vpk сюда и нажмите Enter\n"))
        .strip()
        .strip('"')
    )
    if folder.is_file():
        folder = folder.parent
    if (folder / "game/csgo").is_dir():
        folder = folder / "game/csgo"
    manifest = home / "known.json"
    known = json.loads(manifest.read_text("utf8")) if manifest.exists() else {}
    output = home / "VOD_resources.zip"
    i = 1
    while output.exists() or output.with_suffix(".partial").exists():
        i += 1
        output = home / f"VOD_resources_{i}.zip"
    sys.exit(collect(folder, output, known))
