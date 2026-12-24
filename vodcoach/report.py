from __future__ import annotations

import re
import time
from html import escape
from pathlib import Path

LV = {"fact": "ФАКТ", "conclusion": "ВЫВОД", "hypothesis": "ГИПОТЕЗА"}


def _safe_markdown_text(value) -> str:
    text = escape(str(value or ""), quote=False)
    return re.sub(r"(?i)\b(javascript|data|vbscript)\s*:", r"\1-disabled:", text)


def build_markdown(res: dict) -> str:
    out = ["# VOD Coach PRO — отчёт", "",
           f"- Игрок: **{_safe_markdown_text(res['player_name'])}** ({_safe_markdown_text(res['steamid'])})", f"- Карта: {_safe_markdown_text(res['map_name'])}",
           f"- Роль: {_safe_markdown_text(res['role_used'])} (запрошено: {_safe_markdown_text(res['role_requested'])})",
           f"- Командный анализ: {'вкл' if res['team_analysis'] else 'выкл'}", ""]
    for w in res.get("warnings", []):
        out.append(f"> ⚠ {_safe_markdown_text(w)}")
    for lv, title in (("conclusion", "Выводы"), ("hypothesis", "Гипотезы (требуют проверки в VOD)"), ("fact", "Факты")):
        fs = [f for f in res["findings"] if f["level"] == lv]
        if not fs:
            continue
        out += ["", f"## {title}"]
        for f in fs:
            conf = f", {round(f['confidence'] * 100)}%" if (lv == "conclusion" and f["confidence"] is not None) else ""
            out += ["", f"### [{LV[lv]}] {_safe_markdown_text(f['title'])}", f"*Уверенность: {_safe_markdown_text(f['confidence_label'])}{conf}*", "", _safe_markdown_text(f["summary"])]
            if f["evidence"]:
                out += ["", "Доказательства:"] + [f"- {_safe_markdown_text(e['text'])} (раунд {e['round']}" + (f", тик {e['tick']}" if e.get("tick") else "") + ")" for e in f["evidence"]]
            if f["alternatives"]:
                out += ["", "Альтернативы:"] + [f"- {_safe_markdown_text(a)}" for a in f["alternatives"]]
            out.append(f"\n*Метод: {_safe_markdown_text(f['method'])}*")
    timeline = res.get("error_timeline") or []
    if timeline:
        out += ["", "## Моменты для Replay"]
        for moment in timeline:
            label = "Сигнал ошибки" if moment.get("is_error") else "Измеренный сигнал / эпизод"
            clock = (f", {float(moment['time_in_round']):.2f} с от начала раунда"
                     if moment.get("time_in_round") is not None else "")
            out.append(
                f"- **Раунд {int(moment.get('round') or 0)}, тик {int(moment.get('tick') or 0)}{clock}** "
                f"— {_safe_markdown_text(label)}: {_safe_markdown_text(moment.get('title'))}. "
                f"{_safe_markdown_text(moment.get('summary'))}"
            )
            position = moment.get("position") or {}
            if position.get("x") is not None and position.get("y") is not None:
                z = f", z={float(position['z']):.1f}" if position.get("z") is not None else ""
                out.append(
                    f"  - Координаты: x={float(position['x']):.1f}, y={float(position['y']):.1f}{z} "
                    f"(источник: {_safe_markdown_text(position.get('source'))}, "
                    f"кадр {int(position.get('source_tick') or 0)})."
                )
            replay = moment.get("replay") or {}
            if replay.get("match_id"):
                out.append(
                    f"  - Адрес эпизода: match_id={_safe_markdown_text(replay.get('match_id'))}, "
                    f"steamid={_safe_markdown_text(replay.get('steamid'))}."
                )
    return "\n".join(out) + "\n"


def save_report(res: dict, reports_dir: Path) -> Path:
    safe = lambda s: re.sub(r"[^\w.-]+", "_", str(s), flags=re.UNICODE)[:40]
    name = f"{safe(res['map_name'])}_{safe(res['player_name'])}_{res['match_id'][:8]}_{time.strftime('%Y%m%d-%H%M%S')}.md"
    p = reports_dir / name
    p.write_text(build_markdown(res), encoding="utf-8")
    return p
