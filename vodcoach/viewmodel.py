"""Local CS2 first-person assets. Paths come only from the catalogue below."""

import hashlib
import json
import math
import re
import struct
import uuid
from pathlib import Path

from . import asset_limits

# model folder, model basename, animation folder, clip suffix
WEAPONS = {
    "c4": ("c4", "c4", "equipment/c4", "c4"),
    "knife": (
        "knife/knife_default_ct",
        "knife_default_ct",
        "knife/_default_knife",
        "knife",
    ),
    "zeus x27": ("taser", "pist_taser", "pistol/pistol_taser", "taser"),
    "dual berettas": ("elite", "pist_elite", "pistol/pistol_elite", "elite"),
    "ak-47": ("ak47", "rif_ak47", "rifle/rifle_ak", "ak"),
    "glock-18": ("glock18", "pist_glock18", "pistol/pistol_glock18", "glock"),
    "m4a1-s": ("m4a1_silencer", "rif_m4a1_silencer", "rifle/_default_rifle", "rifle"),
    "usp-s": ("usp_silencer", "pist_usp_silencer", "pistol/_default_pistol", "pistol"),
}
# The incendiary model basename differs from its folder and clip suffix.
GRENADES = {
    "smoke grenade": ("smokegrenade", "smokegrenade", "smoke"),
    "he grenade": ("hegrenade", "hegrenade", "hegrenade"),
    "flashbang": ("flashbang", "flashbang", "flashbang"),
    "incendiary grenade": ("incendiary", "incendiarygrenade", "incendiary"),
    "molotov": ("molotov", "molotov", "molotov"),
}
for label, (folder, model, suffix) in GRENADES.items():
    WEAPONS[label] = (f"grenade/{folder}", model, f"grenade/grenade_{folder}", suffix)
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


# Only actions for which the replay carries timing and the index has an exact clip.
LIMITS = {
    "dual berettas": "Сторона выстрела неизвестна. Два крепления не проверены.",
    "zeus x27": "Перезарядка не подтверждена.",
    **dict.fromkeys(GRENADES, "Только удержание и доставание. Тип броска неизвестен."),
    "c4": "Только удержание и доставание. Без анимации установки.",
    "knife": "Типовой нож CT, вариант и удар не определены.",
    "m4a1-s": "Состояние глушителя неизвестно. Показана основная анимация рук.",
    "usp-s": "Состояние глушителя неизвестно. Показана основная анимация рук.",
}
# Earlier caches reused M4A4 and P2000 clips for these models.
REQUIRE_CLIP_SOURCES = {"m4a1-s": "M4A1-S", "usp-s": "USP-S"}
ALIASES = {
    "m4a1": "m4a1-s",
    "m4a1_silencer": "m4a1-s",
    "usp_silencer": "usp-s",
    "elite": "dual berettas",
    "taser": "zeus x27",
    "zeus": "zeus x27",
    "he": "he grenade",
    "hegrenade": "he grenade",
    "flash": "flashbang",
    "incgrenade": "incendiary grenade",
    "incendiary": "incendiary grenade",
    "decoy": "decoy grenade",
    "smoke": "smoke grenade",
    "smokegrenade": "smoke grenade",
    "deagle": "desert eagle",
    "ak47": "ak-47",
    "glock": "glock-18",
    "galilar": "galil ar",
    "ssg08": "ssg 08",
    "fiveseven": "five-seven",
    "mac10": "mac-10",
    "mag7": "mag-7",
    "tec9": "tec-9",
    "scar20": "scar-20",
}


def canonical(value):
    name = value.strip().lower().removeprefix("weapon_")
    return ALIASES.get(name, name)


def clip_path(weapon, action):
    anim, suffix = WEAPONS[weapon][2:]
    if weapon == "g3sg1" and action == "idle":
        action = "idle1"
    return f"animation/anims/viewmodel/{anim}/{action}_{suffix}.vnmclip_c"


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


class LegacyClips(ValueError):
    """The cache predates verification of the weapon graph."""


def prepare(weapon, pak: Path, cache: Path, cli: Path, run):
    if weapon=="aug":
        raise ValueError("Основная модель AUG не подтверждена")
    folder, model = WEAPONS[weapon][:2]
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
        local_file(pak.parent if source == pak.parent / path else cache / "raw", path, 8 << 20)
        return invoke("-i", source, "--block", "DATA")

    for key, path in (
        ("arms", "shared/arms/weapon_arms"),
        (model, f"{folder}/weapon_{model}"),
    ):
        target = cache / (key + ".glb")
        if not target.is_file():
            path = "weapons/models/" + path + ".vmdl_c"
            source = pak.parent / path
            args = [local_file(pak.parent, path, 64 << 20)] if source.is_file() else [pak, "-f", path]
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
        for action in actions(weapon):
            path = clip_path(weapon,action)
            try:
                clips[action] = decode(dump(path), names)
            except (ValueError, IndexError):
                if action == "idle":
                    raise
                warnings.append(action)
        payload = {"names": names, "clips": clips, "model": model, "missing": warnings}
        if weapon in REQUIRE_CLIP_SOURCES or weapon == "glock-18":
            payload["clip_sources"] = {action: clip_path(weapon, action) for action in clips}
        content = json.dumps(payload, allow_nan=False)
        temp = manifest.with_suffix(".tmp")
        temp.write_text(content, encoding="utf-8")
        temp.replace(manifest)
    return read_manifest(cache, weapon)


def local_file(root, relative, limit):
    if Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("Недопустимый путь")
    path = root / relative
    if path.resolve() != root.resolve() / relative or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError(f"Недоступен или превышает лимит: {Path(relative).name}")
    return path


def geometry(folder, name):
    """Only embedded buffers and sibling PNGs can be served by our GLB route."""
    path = local_file(folder, name, 100 << 20)
    with path.open("rb") as stream:
        magic, version, size, length, kind = struct.unpack("<4sIIII", stream.read(20))
        if (magic != b"glTF" or version != 2 or size != path.stat().st_size
                or kind != 0x4E4F534A or length > 16 << 20):
            raise ValueError("Повреждён заголовок GLB")
        doc = json.loads(stream.read(length))
    if not doc.get("meshes") or any("uri" in b for b in doc.get("buffers", [])):
        raise ValueError("GLB без геометрии или с внешними данными")
    for image in doc.get("images", []):
        if "uri" not in image:
            continue
        uri = image["uri"]
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,240}\.png", uri):
            raise ValueError("Недопустимый адрес текстуры")
        with local_file(folder, uri, 64 << 20).open("rb") as f:
            if f.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError("Повреждена текстура")
    return [a.get("name", "") for a in doc.get("animations", []) if a.get("channels")]


def actions(weapon):
    if weapon in GRENADES or weapon in ("knife", "c4"):
        return ("idle", "draw")
    if weapon == "zeus x27":
        return ("idle", "draw", "shoot1")
    if weapon == "dual berettas":
        return ("idle", "draw", "reload")
    return ("idle", "draw", "shoot1", "reload")


def read_manifest(cache, weapon):
    model = WEAPONS[weapon][1]
    manifest = local_file(cache, model + ".v2.json", 24 << 20)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    names, clips = data["names"], data["clips"]
    if (data["model"] != model or not isinstance(names, list) or not 0 < len(names) <= 512
            or not all(isinstance(n, str) for n in names) or "idle" not in clips):
        raise ValueError("Повреждён манифест POV")
    for action, clip in clips.items():
        frames = clip["frames"]
        if (action not in actions(weapon) or not 0 <= clip["duration"] <= 120 or (clip["duration"] == 0 and len(frames) != 1) or not 1 <= len(frames) <= 1024
                or any(len(f) != 7 * len(names) or not all(math.isfinite(n) for n in f) for f in frames)):
            raise ValueError("Повреждён клип POV")
    data["missing"] = [a for a in actions(weapon) if a not in clips]
    geometry(cache, "arms.glb")
    geometry(cache, model + ".glb")
    if weapon in REQUIRE_CLIP_SOURCES:
        label = REQUIRE_CLIP_SOURCES[weapon]
        if "clip_sources" not in data:
            raise LegacyClips(f"Обновите клипы {label} в полном плане")
        if data.pop("clip_sources") != {action: clip_path(weapon, action) for action in clips}:
            raise ValueError(f"Несовместимые клипы {label}")
    if weapon == "glock-18":
        # Keep the desktop response and legacy cache contract unchanged.
        data.pop("clip_sources", None)
    return data


def asset_folder(data, key):
    if not re.fullmatch(r"v4-[0-9a-f]{20}|v[23]-[0-9]+-[0-9]+", key):
        raise ValueError("Недопустимый ключ")
    root = data.resolve() / "3d_agents" / key
    if root.resolve() != root:
        raise ValueError("Перенаправление каталога ресурсов")
    return root


def revision(data, cache, tag):
    marker = cache / (tag + ".current")
    if marker.is_file():
        key = local_file(cache, marker.name, 32).read_text(encoding="ascii")
        return asset_folder(data, key)
    return cache


def publish(cache, stage, tag, *, budget=None):
    """Only expose completed files. Keep the previous URL usable by open replays."""
    total = 0
    for p in stage.rglob("*"):
        if p.is_symlink() or p.resolve() != p.absolute():
            raise ValueError("Недопустимый путь экспорта")
        if p.is_file():
            total += p.stat().st_size
    if total > 256 << 20:
        raise ValueError("Экспорт превышает 256 МиБ")
    key = "v4-" + uuid.uuid4().hex[:20]
    if tag == "pist_glock18":
        # Bind the three staged inputs before the atomic marker switch.
        files = ("pist_glock18.glb", "arms.glb", "pist_glock18.v2.json")
        if all((stage / name).is_file() for name in files):
            hashes = []
            for name in files:
                with (stage / name).open("rb") as src:
                    digest = hashlib.sha256()
                    for chunk in iter(lambda: src.read(1 << 20), b""):
                        digest.update(chunk)
                    hashes.append(digest.hexdigest())
            proof = json.dumps([key, *hashes]).encode()
            if total + len(proof) <= 256 << 20:
                with (stage / "pist_glock18.binding").open("xb") as binding:
                    binding.write(proof)
                if budget is not None:
                    budget.finish()
    dest = cache.parent / key
    marker = cache / (tag + ".current")
    tmp = stage.parent / "revision.tmp"
    tmp.write_text(key, encoding="ascii")
    stage.rename(dest)
    try:
        tmp.replace(marker)
    except OSError:
        dest.rename(stage)
        raise
    return dest


def vpk_entries(cli, pak, paths, run):
    # Source2Viewer -l returns one "path CRC:... size:..." record per entry.
    result = run([str(cli), "-i", str(pak), "-l", "-f", ",".join(paths)], cwd=cli.parent, timeout=30)
    if result.returncode == 1 and "No files matched the given filters" in (result.stdout + result.stderr):
        return {}
    if result.returncode or len(result.stdout) > 4 << 20:
        raise ValueError("Не удалось получить ограниченный список VPK")
    entries = {}
    for line in result.stdout.splitlines():
        match = re.fullmatch(r"([a-zA-Z0-9_./+-]+) CRC:[0-9a-fA-F]+ size:([0-9]+)", line.strip())
        if match and all(seg not in ("", ".", "..") for seg in match[1].split("/")):
            entries[match[1]] = int(match[2])
    return entries


def inventory(cli, pak, weapon, run):
    paths = {
        "руки": "weapons/models/shared/arms/weapon_arms.vmdl_c",
        "скелет": "animation/skeletons/characters/viewmodel.vnmskel_c",
    }
    if weapon != "aug":
        folder, model = WEAPONS[weapon][:2]
        paths["модель"] = f"weapons/models/{folder}/weapon_{model}.vmdl_c"
    for action in actions(weapon):
        paths[action] = clip_path(weapon, action)
    entries = vpk_entries(cli, pak, paths.values(), run)
    found = {
        name: "файл" if (pak.parent / path).is_file() else "VPK" if path in entries else "не найден"
        for name, path in paths.items()
    }
    if "модель" not in paths:
        found["модель"] = "путь не подтверждён"
    return found


# Only event-specific game effects. No generic sound-bank export or user-supplied VPK filters.
# game_sounds_weapons (CRC 3629ddc2). Single and silenced events are
# separate choices. A PB weapon label cannot identify the actual shot variant.
EVENT_EFFECTS = {
    "glock": ("sounds/weapons/glock18/", "glock_02"),
    "galilar": ("sounds/weapons/galilar/", "galil_01"),
    "usp": ("sounds/weapons/usp/", "usp_unsilenced_0[123]"),
    "usps": ("sounds/weapons/usp/", "usp_0[123]"),
    "m4a4": ("sounds/weapons/m4a1/", "m4a1_0[12]"),
    "m4a1": ("sounds/weapons/m4a1/", "m4a1_0[1234]"),
    "m4a1s": ("sounds/weapons/m4a1/", "m4a1_silencer_01"),
    # Representative BaseGrenade.Explode sample for an explicit HE detonation.
    "hegrenade": ("sounds/weapons/hegrenade/", "hegrenade_detonate_0[23]"),
}
# No proven SmokeGrenade.Explode -> BaseSmokeEffect.Sound link.
EFFECTS = {
    **EVENT_EFFECTS,
    "step": ("sounds/player/footsteps/", r"(?:[a-z]+/)?(?:concrete|tile|dirt)(?:_?(?:walk|run|step))?[_0-9]+"),
    "flashbang": ("sounds/weapons/flashbang/", r"(?:flashbang_)?explode[_0-9]*"),
}
for gun in ("ak47", "awp", "deagle", "mp9", "mac10",
            "aug", "famas", "ssg08", "p250", "tec9", "mp7", "scar20", "mag7",
            "xm1014", "negev", "fiveseven", "elite"):
    EFFECTS[gun] = (f"sounds/weapons/{gun}/",
                    rf"(?:{gun}[_-][0-9]+|(?:{gun}[_-])?(?:fire|single|shot|shoot)(?:[_-](?:single|shot|fire|close|[0-9]+))*[0-9]*)")


def effect_filename(key):
    # Old broad filters could have cached a different event under the same key.
    if key not in EFFECTS:
        raise ValueError("Нет подтверждённого эффекта")
    return key + (".event1.wav" if key in EVENT_EFFECTS else ".wav")


def cached_pcm(folder, key):
    import io
    import wave

    file = local_file(folder, effect_filename(key), 4 << 20)
    with file.open("rb") as stream:
        data = stream.read((4 << 20) + 1)
    if len(data) > 4 << 20:
        raise ValueError("Превышен лимит WAV")
    with wave.open(io.BytesIO(data), "rb") as wav:
        n = wav.getnframes()
        width = wav.getsampwidth() * wav.getnchannels()
        if (wav.getnchannels() not in (1, 2) or not 8000 <= wav.getframerate() <= 96000 or
                not 0 < n <= 6 * wav.getframerate() or len(wav.readframes(n)) != n * width):
            raise ValueError("Неподдерживаемый WAV")
    return data


def _effect_record(key, revision, member, data):
    # Integrity record of the extractor input and output, not a signature or a DEM event.
    record = {"version": 1, "key": key, "revision": revision, "member": member,
              "wav_sha256": hashlib.sha256(data).hexdigest()}
    record["checksum"] = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    return json.dumps(record, sort_keys=True).encode()


def effect_source(cache, key, data):
    """Validate against the exact response bytes. Never return a path from local storage."""
    try:
        proof = local_file(cache, effect_filename(key) + ".source.json", 1024)
        with proof.open("rb") as stream:
            raw = stream.read(1025)
        member = json.loads(raw)["member"]
        prefix, pattern = EFFECTS[key]
        if (not re.fullmatch(r"v4-[0-9a-f]{20}", cache.name)
                or not isinstance(member, str) or len(member) > 256
                or not re.fullmatch(re.escape(prefix) + pattern + r"\.vsnd_c", member)
                or raw != _effect_record(key, cache.name, member, data)):
            return None
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError):
        return None
    if key in ("glock", "usp", "usps"):
        return member[len(prefix):-len(".vsnd_c")]
    return "representative"


def sound_sample(key, pak, cache, cli, run, shutdown=None, revision=None):
    import tempfile
    import wave

    prefix, pattern = EFFECTS[key]
    target = cache / effect_filename(key)

    if target.is_file():
        try:
            cached_pcm(cache, key)
            return target
        except (ValueError, wave.Error, EOFError):
            if target.is_symlink():
                raise ValueError("Недопустимый путь WAV") from None

    def check_revision():
        if revision and (not re.fullmatch(r"v4-[0-9a-f]{20}", cache.name) or revision(pak) != cache.name):
            raise ValueError("Изменилась установка CS2")

    check_revision()
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        folder = Path(tmp)
        budget = asset_limits.ExportBudget(cache, folder, asset_limits.EFFECT_BYTES, shutdown)
        entries = vpk_entries(cli, pak, [prefix], run)
        candidates = sorted(path for path, size in entries.items() if 0 < size <= 4 << 20
                            and re.fullmatch(re.escape(prefix) + pattern + r"\.vsnd_c", path))
        if not candidates:
            raise ValueError("Нет подходящего VSND в выбранной группе VPK")
        result = run([str(cli), "-i", str(pak), "-f", candidates[0], "-d", "-o", str(folder / target.name)],
                     cwd=cli.parent, timeout=30, check=budget.check)
        if result.returncode:
            raise ValueError("Не удалось извлечь VSND")
        data = cached_pcm(folder, key)
        marker = cache / (target.name + ".source.json")
        staged = folder / marker.name
        record_source = revision is not None and len(candidates[0]) <= 256
        if record_source:
            with staged.open("xb") as stream:
                stream.write(_effect_record(key, cache.name, candidates[0], data))
        budget.finish()
        check_revision()
        # Invalidate first, even for a replacement yielding identical PCM.
        # An interrupted publication leaves an unverified, still playable WAV.
        marker.unlink(missing_ok=True)
        (folder / target.name).replace(target)
        if record_source:
            staged.replace(marker)
    return target
