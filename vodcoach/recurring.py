"""Cross-match recurring patterns. A pattern = same finding key flagged as an issue in several matches."""
from __future__ import annotations

from .store import Store

MIN_MATCHES_FOR_CONCLUSION = 3
MIN_SHARE_FOR_CONCLUSION = 0.5


def recurring_patterns(store: Store, steamid: str, last_n: int = 20, min_matches: int = 2) -> dict:
    total, issues = store.issue_findings(steamid, last_n)
    groups: dict[tuple, list] = {}
    for f in issues:
        groups.setdefault((f["key"], f["map_name"], f["role"], f.get("side")), []).append(f)
    patterns = []
    for (key, map_name, role, side), items in groups.items():
        matches = {i["match_id"] for i in items}
        if len(matches) < max(2, min_matches):
            continue
        eligible = items[0]["cohort_count"]
        share = len(matches) / eligible
        level = "conclusion" if (len(matches) >= MIN_MATCHES_FOR_CONCLUSION and share >= MIN_SHARE_FOR_CONCLUSION) else "hypothesis"
        patterns.append({
            "key": key, "title": items[0]["title"], "category": items[0]["category"], "side": side, "map_name": map_name, "role": role,
            "matches_with_issue": len(matches), "matches_total": eligible, "share": round(share, 3), "level": level,
            "mean_severity": round(sum(i["severity"] for i in items) / len(items), 3),
            "mean_confidence": (round(sum(c) / len(c), 3) if (c := [i["confidence"] for i in items if i["confidence"] is not None]) else None),
            "occurrences": [{"match_id": i["match_id"], "level": i["level"], "summary": i["summary"],
                             "episodes": i["evidence"], "revision": i["revision"],
                             "evidence_rounds": sorted({e["round"] for e in i["evidence"]})} for i in items],
            "metrics": items[0].get("metrics", {}),
            "note": ("Критерий: проблема отмечена минимум в 3 матчах и ≥50% матчей выборки → вывод; иначе — гипотеза. "
                     "Пороги — эвристика проекта, а не статистический тест."),
        })
    patterns.sort(key=lambda p: -(p["share"] * (0.3 + p["mean_severity"])))
    return {"steamid": steamid, "matches_total": total, "patterns": patterns}
