"""Local, opt-in export of one committed desktop map revision. No server."""

import ctypes
import io
import json
import os
import re
import struct
import sys
import wave
from pathlib import Path

from . import paths, replay_cache, viewmodel

if getattr(sys, "frozen", False):
    import pack_assets as pack  # collected from local-import by vodcoach.spec
else:
    from importlib import import_module

    pack = import_module("tools.cs2-replay-viewer.local-import.pack_assets")

MAP = r"de_[a-z0-9_]{2,40}"
REV = r"v4-[0-9a-f]{20}(?:-r[1-4])?"
INVALID = (
    OSError,
    ValueError,
    KeyError,
    IndexError,
    TypeError,
    AttributeError,
    OverflowError,
    RecursionError,
    struct.error,
)


def prepared(data, name, key):
    pack.require(re.fullmatch(MAP, name) and re.fullmatch(REV, key))
    root = data / "3d_maps" / name / key
    pack.require(pack.read(root / ".extraction-complete", 64) == name.encode())
    scene = root / "maps" / (name + ".gltf")
    doc = replay_cache._decode_scene(pack.read(scene, 8 * pack.MIB))
    pack.require(
        doc["scenes"][doc.get("scene", 0)]["nodes"]
        and replay_cache._map_has_color_texture(doc)
    )
    pack.require(doc["asset"]["version"] == "2.0" and len(doc["buffers"]) == 1)
    pack.check_texture_tables(doc)
    binary = doc["buffers"][0]
    size = pack.plain(pack.dependency(scene, binary["uri"], ".bin")).st_size
    pack.require(0 < size == binary["byteLength"] <= 256 * pack.MIB)
    for image in doc["images"]:
        if "uri" in image:
            pack.require(
                0
                < pack.plain(pack.dependency(scene, image["uri"], ".png")).st_size
                <= 24 * pack.MIB
            )


def revisions(data):
    for folder in pack.candidates(data / "3d_maps", MAP):
        for root in pack.candidates(folder, REV):
            try:
                prepared(data, folder.name, root.name)
            except INVALID:
                continue
            yield folder.name, root.name


def local(path):
    pack.require(path.is_absolute() and ".." not in path.parts)
    if os.name == "nt":
        pack.require(re.fullmatch("[a-zA-Z]:", path.drive) and ":" not in str(path)[2:])
        pack.require(
            ctypes.windll.kernel32.GetDriveTypeW(path.anchor) == 3
        )  # fixed local drive
        pack.require(
            all(
                not part.endswith((" ", "."))
                and not re.fullmatch(
                    r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]",
                    part.split(".")[0].rstrip(),
                    re.IGNORECASE,
                )
                for part in path.parts[1:]
            )
        )
        for key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial", "Dropbox", "GoogleDrive"):
            if os.environ.get(key):
                pack.require(not path.is_relative_to(Path(os.environ[key])))


def verified_step(cache):
    return verified_pcm(cache, "step")


def verified_pcm(cache, key):
    """Only the selected desktop revision. Never export paths or ancillary chunks."""
    try:
        if not cache or not re.fullmatch(r"v4-[0-9a-f]{20}", cache.name):
            return None
        expected = {"step": "representative", "glock": "glock_02"}.get(key)
        if not expected:
            return None
        name = viewmodel.effect_filename(key)
        pack.plain(cache / (name + ".source.json"))
        raw = pack.read(cache / name, 4 * pack.MIB)
        if viewmodel.effect_source(cache, key, raw) != expected:
            return None
        with wave.open(io.BytesIO(raw), "rb") as wav:
            rate, channels, frames = wav.getframerate(), wav.getnchannels(), wav.getnframes()
            if (channels not in (1, 2) or wav.getsampwidth() != 2
                    or not 8000 <= rate <= 96000 or not 0 < frames <= rate * (1 if key == "step" else 6)
                    or frames * channels * 2 > 384000):
                return None
            samples = wav.readframes(frames)
            if len(samples) != frames * 2 * channels:
                return None
        out = io.BytesIO()
        with wave.open(out, "wb") as clean:
            clean.setparams((channels, 2, rate, frames, "NONE", ""))
            clean.writeframes(samples)
        return out.getvalue()
    except INVALID + (wave.Error, EOFError, RuntimeError):
        return None


def save(data, name, key, agent, output):
    local(data)
    local(output)
    pack.require(not output.is_relative_to(data.parent))
    prepared(data, name, key)
    pack.require(not agent or re.fullmatch(pack.KEY, agent))
    cache = pack.choose(pack.agent_candidates(data, agent), agent)
    return pack.export(data, name, output, key, cache.name if cache else agent, strict_markers=True,
                       step=verified_step(cache), glock=verified_pcm(cache, "glock"))


def ask(message):
    print(message, end="", flush=True)
    line = sys.stdin.readline()
    if not line:
        raise EOFError
    return line.strip()


def choose(title, rows):
    print(title)
    for i, row in enumerate(rows, 1):
        print(i, *row)
    value = ask("Номер (Enter — отмена): ")
    if not value:
        raise EOFError
    i = int(value)
    pack.require(1 <= i <= len(rows))
    return rows[i - 1]


def interactive(data):
    rows = list(revisions(data))
    if not rows:
        print(
            "Нет подготовленных карт с текстурами. Сначала откройте карту в 3D в Aqviro."
        )
        return 1
    name, key = choose("Карта и версия из локального кэша", rows)
    agents = pack.agent_candidates(data)
    agent = choose("Версия моделей и звука", [(p.name,) for p in agents])[0] if agents else None
    print("При наличии добавятся анимация Glock и типовые звуки шага и одиночного выстрела Glock из выбранной версии. Только для личного просмотра на этом ПК. Не отправляйте пакет другим людям.")
    print("Укажите полный путь к новому файлу .zqa вне профиля и облачных папок.")
    out = ask("Например D:\\Replay\\" + name + ".zqa (Enter — отмена): ").strip('"')
    if (
        not out
        or ask("Сохранить для личного использования? Введите 1 для подтверждения: ")
        != "1"
    ):
        return 2
    save(data, name, key, agent, Path(out))
    print("Готово. В браузере откройте «Локальные ресурсы 3D» и выберите", out)
    return 0


def dialog(title, text, question=False):
    if os.name == "nt" and getattr(sys, "frozen", False):
        # Default to No. Closing the window never grants permission.
        flags = 0x124 if question else 0x40
        return ctypes.windll.user32.MessageBoxW(None, text, "Aqviro · " + title, flags) == 6
    print(text)
    return question and ask("1 — да, Enter — нет: ") == "1"


def select_map(names):
    if len(names) == 1:
        return names[0]
    labels = [(label(n),) for n in names]
    title = "Выберите карту для браузера"
    if os.name == "nt" and getattr(sys, "frozen", False):
        kernel = ctypes.windll.kernel32
        pack.require(kernel.AllocConsole())
        try:
            with open("CONIN$", encoding="utf-8") as src, open("CONOUT$", "w", encoding="utf-8") as dst:
                old = sys.stdin, sys.stdout
                try:
                    sys.stdin, sys.stdout = src, dst
                    choice = choose(title, labels)
                finally:
                    sys.stdin, sys.stdout = old
        finally:
            kernel.FreeConsole()
    else:
        choice = choose(title, labels)
    return names[labels.index(choice)]


def label(name):
    return name[3:].replace("_", " ").title()


def current(data, name):
    """Use the same installation identity as desktop, never directory age."""
    settings = data.parent / "settings.json"
    game = ""
    if os.path.lexists(settings):
        game = json.loads(pack.read(settings, 1024 * 1024)).get("cs2_game_path", "")
        pack.require(isinstance(game, str))
    root = data / "3d_maps" / name
    agents = pack.agent_candidates(data)
    if game:
        base = Path(game) / "game" / "csgo"
        local(base)
        vpk = base / "maps" / (name + ".vpk")
        pack.plain(vpk)
        # shared_vpk_identity stats these siblings. Reject redirects first.
        for sibling in base.glob("pak01_*.vpk"):
            pack.plain(sibling)
        key = replay_cache.export_cache_key(vpk)
        keys = [p.name for p in replay_cache.map_revisions(root / key) if os.path.lexists(p)]
        if agents:
            agent = replay_cache.export_cache_key(base / "pak01_dir.vpk")
            agents = [p for p in agents if p.name == agent]
            pack.require(len(agents) == 1)
    else:
        # Without an installation binding only an unambiguous local copy is eligible.
        keys = [p.name for p in pack.candidates(root, REV)]
    pack.require(len(keys) == 1 and len(agents) <= 1)
    prepared(data, name, keys[0])
    return keys[0], agents[0].name if agents else None


def destination(data, name):
    base = Path(os.environ.get("LOCALAPPDATA", ""))
    local(base)
    pack.plain(base, True)
    folder = base / "Aqviro Replay"
    local(folder)
    pack.require(not folder.is_relative_to(data.parent))
    if os.path.lexists(folder):
        pack.plain(folder, True)
    for i in range(1, 1001):
        suffix = "" if i == 1 else f" ({i})"
        out = folder / ("Aqviro - " + label(name) + suffix + ".zqa")
        if not os.path.lexists(out):
            return out
    raise ValueError


def quick():
    hint = "Откройте нужную карту в 3D в настольном Aqviro и дождитесь окончания подготовки."
    try:
        data = paths.home_candidates()[0].absolute() / "data"
        local(data)
        pack.plain(data, True)
        names = [p.name for p in pack.candidates(data / "3d_maps", MAP)]
        pack.require(names)
        hint = "Выберите номер карты из списка."
        name = select_map(names)
        hint = "Откройте " + label(name) + " в 3D в настольном Aqviro и дождитесь окончания подготовки."
        key, agent = current(data, name)
        hint = "Проверьте доступ к локальной папке AppData и свободное место на диске."
        out = destination(data, name)
        if not dialog("Карта для браузера",
                      f"{label(name)} · " + ("карта и доступные модели или звуки" if agent else "только карта") +
                      f"\n\n{out}\n\nВерсия карты в записи может отличаться. Не передавайте файл другим. "
                      "Если папка синхронизируется, выберите «Нет».\n\nСохранить только для личного просмотра на этом ПК?", True):
            return 2
        hint = "Откройте " + label(name) + " в 3D в настольном Aqviro и дождитесь окончания подготовки."
        pack.require(current(data, name) == (key, agent))
        hint = "Проверьте доступ к локальной папке и свободное место на диске."
        out.parent.mkdir(exist_ok=True)
        pack.plain(out.parent, True)
        hint = "Проверьте готовность ресурсов в настольном Aqviro и свободное место на диске."
        save(data, name, key, agent, out)
    except (EOFError, KeyboardInterrupt):
        return 2
    except INVALID:
        dialog("Карта недоступна", "Пакет не создан.\n\n" + hint)
        return 1
    try:
        if dialog("Карта готова", f"{out}\n\nВ браузере откройте «Локальные ресурсы 3D» и выберите этот файл. "
                  "Открыть папку?", True) and os.name == "nt":
            os.startfile(out.parent)
    except (OSError, EOFError, KeyboardInterrupt):
        pass
    return 0


def main(args):
    prompt = not any(
        (args.map, args.map_key, args.agent_key, args.out, args.personal_use)
    )
    if args.quick:
        return quick() if prompt else 2
    if prompt and os.name == "nt" and getattr(sys, "frozen", False):
        # The one-file GUI has no standard handles. Use the Windows console only here.
        if not ctypes.windll.kernel32.AllocConsole():
            return 1
        with (
            open("CONIN$", encoding="utf-8") as source,
            open("CONOUT$", "w", encoding="utf-8", buffering=1) as sink,
        ):
            previous = sys.stdin, sys.stdout, sys.stderr
            try:
                sys.stdin, sys.stdout, sys.stderr = source, sink, sink
                return run(args, prompt)
            finally:
                sys.stdin, sys.stdout, sys.stderr = previous
    return run(args, prompt)


def run(args, prompt):
    try:
        # Never create a profile or search another installation for a missing revision.
        data = paths.home_candidates()[0].absolute() / "data"
        local(data)
        if prompt and not data.exists():
            print("В этом профиле нет кэша. Сначала подготовьте карту в Aqviro.")
            return 1
        pack.plain(data, True)
        if prompt:
            return interactive(data)
        if not (args.map and args.map_key and args.out and args.personal_use):
            return 2
        save(data, args.map, args.map_key, args.agent_key, Path(args.out))
        return 0
    except (EOFError, KeyboardInterrupt):
        return 2
    except INVALID:
        if prompt:
            print(
                "Пакет не создан. Проверьте готовность кэша, лимиты и свободное место. Выберите новое имя на локальном диске NTFS."
            )
        return 1
    finally:
        if prompt and sys.stdin is not None and sys.stdin.isatty():
            try:
                ask("Enter — закрыть")
            except (EOFError, KeyboardInterrupt):
                pass
