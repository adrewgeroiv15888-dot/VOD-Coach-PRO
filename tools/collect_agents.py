"""Run with Python 3.10+ in game/csgo to collect local replay model dependencies."""

import argparse
import struct
import zlib
from pathlib import Path
from zipfile import ZipFile

ROOTS = (
    "agents/models/ctm_sas/ctm_sas_variantf.vmdl_c",
    "agents/models/ctm_sas/ctm_sas.vmdl_c",
    "agents/models/tm_leet/tm_leet_varianta.vmdl_c",
)


def directory(stream):
    def string():
        value = bytearray()
        while (byte := stream.read(1)) != b"\0":
            if not byte:
                raise ValueError("Incomplete VPK directory")
            value.extend(byte)
        return value.decode()

    magic, version, size = struct.unpack("<III", stream.read(12))
    if magic != 0x55AA1234 or version != 2:
        raise ValueError("Expected VPK v2")
    stream.seek(28)
    while ext := string():
        while folder := string():
            while stem := string():
                crc, preload, part, offset, length, end = struct.unpack(
                    "<IHHIIH", stream.read(18)
                )
                if end != 65535:
                    raise ValueError("Invalid VPK entry")
                if part == 32767:
                    offset += 28 + size
                name = (folder + "/" if folder != " " else "") + stem + "." + ext
                yield name, (part, offset, length, crc, stream.read(preload))


def references(data):
    def uint(pos):
        return struct.unpack_from("<I", data, pos)[0]

    for i in range(uint(12)):
        block = 8 + uint(8) + 12 * i
        if data[block : block + 4] != b"RERL":
            continue
        base = block + 4 + uint(block + 4)
        for j in range(uint(base + 4)):
            pos = base + uint(base) + 16 * j + 8
            start = pos + struct.unpack_from("<q", data, pos)[0]
            yield data[start : data.index(b"\0", start)].decode() + "_c"


def map_materials(path):
    """Read model and world references from a standalone CS2 map VPK."""
    materials = set()
    with path.open("rb") as stream:
        entries = dict(directory(stream))
        for name, (part, offset, length, crc, preload) in entries.items():
            if not name.endswith((".vmdl_c", ".vmap_c", ".vwrld_c", ".vwnod_c")):
                continue
            if part != 32767:
                raise ValueError(f"Expected standalone map: {path.name}")
            stream.seek(offset)
            data = preload + stream.read(length)
            if zlib.crc32(data) != crc:
                raise ValueError(f"CRC mismatch: {path.name}/{name}")
            materials.update(ref for ref in references(data) if ref.endswith(".vmat_c"))
    return materials - entries.keys()


def collect(folder, target, maps=()):
    index = folder / "pak01_dir.vpk"
    with index.open("rb") as stream:
        entries = dict(directory(stream))
    core_index = folder.parent / "core" / "pak01_dir.vpk"
    core_entries = {}
    if maps and core_index.is_file():
        with core_index.open("rb") as stream:
            core_entries = dict(directory(stream))
    pending = list(ROOTS)
    if maps:
        materials = set()
        for name in maps:
            path = folder / "maps" / (name + ".vpk")
            if not path.is_file():
                raise FileNotFoundError(path)
            materials.update(map_materials(path))
        if not materials:
            raise ValueError("No map materials found")
        print("Shared materials:", len(materials))
        pending = sorted(materials)
    seen, missing = set(), set()
    with ZipFile(target, "x") as archive:
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            if name not in entries and name not in core_entries:
                missing.add(name)
                continue
            source, record = (
                (index, entries[name])
                if name in entries
                else (core_index, core_entries[name])
            )
            part, offset, length, crc, preload = record
            path = source if part == 32767 else source.parent / f"pak01_{part:03}.vpk"
            if length and not path.is_file():
                missing.add(path.name)
                continue
            data = preload
            if length:
                with path.open("rb") as stream:
                    stream.seek(offset)
                    data += stream.read(length)
            if zlib.crc32(data) != crc:
                raise ValueError(f"CRC mismatch: {name}")
            if (
                any(x in ("", ".", "..") for x in name.split("/"))
                or ":" in name
                or "\\" in name
            ):
                raise ValueError("Unsafe resource name")
            archive.writestr(name, data)
            pending.extend(
                ref
                for ref in references(data)
                if not maps or ref.endswith((".vtex_c", ".vmat_c"))
            )
        print("Collected", len(archive.namelist()), "resources")
        archive.writestr("missing.txt", "\n".join(sorted(missing)))
    print("Missing:", len(missing), "See missing.txt in", target)
    return int(bool(missing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("VOD_agents.zip"))
    parser.add_argument("--portable", action="store_true")
    parser.add_argument(
        "--maps",
        nargs="+",
        default=[],
        choices=[
            "de_mirage",
            "de_nuke",
            "de_ancient",
            "de_anubis",
            "de_cache",
            "de_inferno",
            "de_dust2",
        ],
    )
    args = parser.parse_args()
    if args.portable:
        if not (args.folder / "pak01_dir.vpk").is_file() and not args.folder.is_file():
            print("Перетащите pak01_dir.vpk из game\\csgo в окно и нажмите Enter.")
            args.folder = Path(input().strip().strip('"'))
        if args.folder.is_file():
            args.folder = args.folder.parent
        if not (args.folder / "pak01_dir.vpk").is_file():
            parser.error("В указанной папке нет pak01_dir.vpk")
        filename = "VOD_map_materials.zip" if args.maps else "VOD_agents.zip"
        args.output = Path(__file__).resolve().parent / filename
        if args.output.exists():
            parser.error(f"Сохраните предыдущий {filename} под другим именем.")
        print("Собираю ресурсы…")
    raise SystemExit(collect(args.folder, args.output, args.maps))
