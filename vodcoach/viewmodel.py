"""Local CS2 first-person assets. Paths come only from the catalogue below."""

import json
import math
import re
import struct
from pathlib import Path

# model folder, model basename, animation folder, clip suffix
WEAPONS = {
    "smoke grenade": (
        "grenade/smokegrenade",
        "smokegrenade",
        "grenade/grenade_smokegrenade",
        "smoke",
    ),
    "knife": (
        "knife/knife_default_ct",
        "knife_default_ct",
        "knife/_default_knife",
        "knife",
    ),
    "ak-47": ("ak47", "rif_ak47", "rifle/rifle_ak", "ak"),
    "glock-18": ("glock18", "pist_glock18", "pistol/pistol_glock18", "glock"),
    "m4a1-s": ("m4a1_silencer", "rif_m4a1_silencer", "rifle/rifle_m4a4", "m4a4"),
    "usp-s": ("usp_silencer", "pist_usp_silencer", "pistol/pistol_hkp2000", "hkp"),
}
for label, name in (
    ("awp", "awp"),
    ("ssg 08", "ssg08"),
    ("m4a4", "m4a4"),
    ("aug", "aug"),
    ("galil ar", "galilar"),
    ("famas", "famas"),
    ("mp9", "mp9"),
    ("mac-10", "mac10"),
):
    kind = (
        "snip"
        if name in ("awp", "ssg08")
        else "smg"
        if name in ("mp9", "mac10")
        else "rif"
    )
    WEAPONS[label] = (name, f"{kind}_{name}", f"rifle/rifle_{name}", name)
for kind, group in {
    "smg": {
        "mp7": "mp7",
        "mp5-sd": "mp5sd",
        "p90": "p90",
        "pp-bizon": "bizon",
        "ump-45": "ump45",
    },
    "rif": {"sg 553": "sg556"},
    "snip": {"scar-20": "scar20", "g3sg1": "g3sg1"},
    "shot": {
        "nova": "nova",
        "xm1014": "xm1014",
        "sawed-off": "sawedoff",
        "mag-7": "mag7",
    },
    "mach": {"negev": "negev"},
}.items():
    for label, name in group.items():
        WEAPONS[label] = (name, f"{kind}_{name}", f"rifle/rifle_{name}", name)
for label, name in (
    ("desert eagle", "deagle"),
    ("p250", "p250"),
    ("p2000", "hkp2000"),
    ("tec-9", "tec9"),
    ("five-seven", "fiveseven"),
):
    WEAPONS[label] = (
        name,
        f"pist_{name}",
        f"pistol/pistol_{name}",
        "hkp" if name == "hkp2000" else name,
    )


def rotation(words):
    # NmClip stores three components and the omitted index in two high bits.
    index = (words[0] >> 15) * 2 + (words[1] >> 15)
    q = [((v & 32767) / 32767 - 0.5) * math.sqrt(2) for v in words]
    q.insert(index, math.sqrt(max(0, 1 - sum(x * x for x in q))))
    return q


def decode(data, names):
    main = data.split("m_secondaryAnimations")[0]
    raw = bytes.fromhex(
        main.split("m_compressedPoseData =")[1].split("[")[1].split("]")[0]
    )
    words = struct.unpack(f"<{len(raw) // 2}H", raw)
    offsets = [
        int(x)
        for x in re.findall(
            r"\d+", main.split("m_compressedPoseOffsets =")[1].split("]")[0]
        )
    ]
    tracks = main.split("m_translationRangeX =")[1:]
    if len(tracks) != len(names) or not offsets or len(offsets) > 1024:
        raise ValueError("Несовместимый скелет ViewModel")
    frames = [[] for _ in offsets]
    for track in tracks:
        ranges = [float(x) for x in re.findall(r"m_flRangeStart = (.*)", track)[:3]]
        spans = [float(x) for x in re.findall(r"m_flRangeLength = (.*)", track)[:3]]
        base = int(track.split("m_nTrackReadOffset = ")[1].splitlines()[0])
        constant = json.loads(track.split("m_constantRotation = ")[1].splitlines()[0])
        for frame, offset in zip(frames, offsets):
            pos = base + offset
            quat = constant
            if "m_bIsRotationStatic = false" in track:
                quat = rotation(words[pos : pos + 3])
                pos += 3
            xyz = ranges
            if "m_bIsTranslationStatic = false" in track:
                xyz = [ranges[i] + words[pos + i] * spans[i] / 65535 for i in range(3)]
            frame.extend(round(x, 6) for x in xyz + quat)
    return {
        "duration": float(main.split("m_flDuration = ")[1].splitlines()[0]),
        "frames": frames,
    }


def prepare(weapon, pak: Path, cache: Path, cli: Path, run):
    folder, model, anim, suffix = WEAPONS[weapon]
    cache.mkdir(parents=True, exist_ok=True)

    def invoke(*args):
        result = run([str(cli), *map(str, args)], cwd=cli.parent, timeout=90)
        if result.returncode:
            raise ValueError(
                "Source2Viewer не обработал " + str(args[1]).split("/")[-1]
            )
        return result.stdout

    def dump(path):
        source = pak.parent / path
        if not source.is_file():
            source = cache / "raw" / path
            if not source.is_file():
                invoke("-i", pak, "-f", path, "-o", cache / "raw")
        if not source.is_file():
            raise ValueError("Не найден " + path)
        return invoke("-i", source, "--block", "DATA")

    for key, path in (
        ("arms", "shared/arms/weapon_arms"),
        (model, f"{folder}/weapon_{model}"),
    ):
        target = cache / (key + ".glb")
        if not target.is_file():
            path = "weapons/models/" + path + ".vmdl_c"
            source = pak.parent / path
            args = [source] if source.is_file() else [pak, "-f", path]
            temp = cache / ("tmp_" + key + ".glb")
            temp.unlink(missing_ok=True)
            invoke(
                "-i",
                *args,
                "-o",
                temp,
                "-d",
                "--game",
                pak.parent,
                "--gltf_export_format",
                "glb",
                "--gltf_export_materials",
                "--gltf_textures_adapt",
            )
            if not temp.is_file() or temp.stat().st_size < 1000:
                raise ValueError("Нет геометрии " + path)
            temp.replace(target)
    manifest = cache / (model + ".v2.json")
    if not manifest.exists():
        sk = dump("animation/skeletons/characters/viewmodel.vnmskel_c")
        names = re.findall('"([^"]+)"', sk.split("m_boneIDs =")[1].split("]")[0])
        clips = {}
        warnings = []
        for action in (
            ("idle", "draw", "shoot1", "reload")
            if weapon not in ("knife", "smoke grenade")
            else ("idle", "draw")
        ):
            path = f"animation/anims/viewmodel/{anim}/{action}_{suffix}.vnmclip_c"
            try:
                clips[action] = decode(dump(path), names)
            except (ValueError, IndexError):
                if action == "idle":
                    raise
                warnings.append(action)
        content = json.dumps(
            {"names": names, "clips": clips, "model": model, "missing": warnings},
            allow_nan=False,
        )
        temp = manifest.with_suffix(".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(manifest)
    return json.loads(manifest.read_text(encoding="utf-8"))
