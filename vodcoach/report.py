from __future__ import annotations

import re
import time
from pathlib import Path

LV = {"fact": "ФАКТ", "conclusion": "ВЫВОД", "hypothesis": "ГИПОТЕЗА"}


def build_markdown(res: dict) -> str:
    out = [f"# VOD Coach PRO — отчёт", "",
           f"- Игрок: **{res['player_name']}** ({res['steamid']})", f"- Карта: {res['map_name']}",
           f"- Роль: {res['role_used']} (запрошено: {res['role_requested']})",
           f"- Командный анализ: {'вкл' if res['team_analysis'] else 'выкл'}", ""]
    for w in res.get("warnings", []):
        out.append(f"> ⚠ {w}")
    for lv, title in (("conclusion", "Выводы"), ("hypothesis", "Гипотезы (требуют проверки в VOD)"), ("fact", "Факты")):
        fs = [f for f in res["findings"] if f["level"] == lv]
        if not fs:
            continue
        out += ["", f"## {title}"]
        for f in fs:
            conf = f", {round(f['confidence'] * 100)}%" if (lv == "conclusion" and f["confidence"] is not None) else ""
            out += ["", f"### [{LV[lv]}] {f['title']}", f"*Уверенность: {f['confidence_label']}{conf}*", "", f["summary"]]
            if f["evidence"]:
                out += ["", "Доказательства:"] + [f"- {e['text']} (раунд {e['round']}" + (f", тик {e['tick']}" if e.get("tick") else "") + ")" for e in f["evidence"]]
            if f["alternatives"]:
                out += ["", "Альтернативы:"] + [f"- {a}" for a in f["alternatives"]]
            out.append(f"\n*Метод: {f['method']}*")
    return "\n".join(out) + "\n"


def save_report(res: dict, reports_dir: Path) -> Path:
    safe = lambda s: re.sub(r"[^\w.-]+", "_", str(s), flags=re.UNICODE)[:40]
    name = f"{safe(res['map_name'])}_{safe(res['player_name'])}_{res['match_id'][:8]}_{time.strftime('%Y%m%d-%H%M%S')}.md"
    p = reports_dir / name
    p.write_text(build_markdown(res), encoding="utf-8")
    return p
