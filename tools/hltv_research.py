"""Top-30-only HLTV demo research worker.

The worker fails closed: it only downloads a match when both teams are present in
the current HLTV top-30 ranking snapshot. Demo-derived facts are stored; they are
not mislabeled as expert judgments or model fine-tuning.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

BASE = "https://www.hltv.org"
UA = "VODCoachPRO-Research/2.0 (+https://github.com/adrewgeroiv15888-dot/VOD-Coach-PRO)"
MAX_MATCHES = 20
MAX_BYTES = 500 * 1024 * 1024
MAX_RESPONSE = 8_000_000


def fetch(url: str, limit: int = MAX_RESPONSE) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE + "/"})
    with urllib.request.urlopen(req, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("HLTV response exceeded safety limit")
    return data


def _team_ids(html: str) -> list[str]:
    """Extract unique HLTV team IDs from ranking/match HTML."""
    found = re.findall(r'href=["\']/team/(\d+)(?:/[^"\']*)?["\']', html, re.I)
    return list(dict.fromkeys(found))


def discover_top30_teams() -> list[str]:
    """Read the current ranking page; do not silently fall back to unranked teams."""
    html = fetch(BASE + "/ranking/").decode("utf-8", "replace")
    ids = _team_ids(html)
    if len(ids) < 30:
        raise RuntimeError(
            f"HLTV ranking snapshot exposed only {len(ids)} team IDs; "
            "refusing to infer a top-30 list from match popularity."
        )
    return ids[:30]


def _match_team_ids(html: str) -> list[str]:
    return _team_ids(html)


def discover_matches(limit: int, top30_ids: list[str]) -> list[dict]:
    """Return candidate match pages only when both teams are in the top-30 snapshot."""
    html = fetch(BASE + "/matches/").decode("utf-8", "replace")
    ids = list(dict.fromkeys(re.findall(r'href=["\']/matches/(\d+)/', html, re.I)))
    ranked = set(top30_ids)
    matches = []
    for match_id in ids[:max(60, min(int(limit) * 40, 400))]:
        try:
            page = fetch(f"{BASE}/matches/{match_id}/").decode("utf-8", "replace")
            teams = _match_team_ids(page)
            qualified = [team_id for team_id in teams if team_id in ranked]
            if len(set(qualified)) >= 2:
                urls = list(dict.fromkeys(re.findall(r'href=["\'](/download/demo/\d+)', page, re.I)))
                matches.append({
                    "match_id": str(match_id),
                    "team_ids": list(dict.fromkeys(qualified))[:2],
                    "demo_urls": [BASE + value for value in urls],
                })
            time.sleep(1.0)
        except Exception:
            # A single inaccessible match must not stop the rest of the ranking scan.
            continue
        if len(matches) >= max(1, min(int(limit) * 4, MAX_MATCHES * 4)):
            break
    return matches


def download(url: str, path: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE + "/"})
    with urllib.request.urlopen(req, timeout=45) as response, path.open("wb") as out:
        total = 0
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_BYTES:
                raise ValueError("Demo archive exceeds 500 MiB safety limit")
            out.write(chunk)


def extract_demo(archive: Path, folder: Path) -> Path:
    unar, seven = shutil.which("unar"), shutil.which("7z")
    if unar:
        subprocess.run([unar, "-quiet", "-o", str(folder), str(archive)], check=True, timeout=180)
    elif seven:
        subprocess.run([seven, "x", "-y", f"-o{folder}", str(archive)], check=True, timeout=180)
    else:
        raise RuntimeError("unar or 7z is required to extract the HLTV archive")
    demos = sorted(folder.rglob("*.dem"))
    if not demos:
        raise RuntimeError("Archive contains no .dem file")
    return demos[0]


def run(limit: int, output: Path) -> dict:
    from vodcoach.parser import load_demo
    from vodcoach.pro_knowledge import extract_episodes

    target = max(1, min(int(limit), MAX_MATCHES))
    output.parent.mkdir(parents=True, exist_ok=True)
    old = {"matches": []}
    if output.exists():
        try:
            old = json.loads(output.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            old = {"matches": []}
    merged = {
        str(x.get("source_match_id")): x for x in old.get("matches", [])
        if isinstance(x, dict) and x.get("source_match_id")
    }
    processed, failures = [], []
    try:
        ranking = discover_top30_teams()
    except Exception as exc:
        result = {
            "schema_version": 1, "updated_at": int(time.time()),
            "matches": list(merged.values())[-500:],
            "ranking_snapshot": None,
            "last_run": {"requested": target, "qualified_candidates": 0, "processed": 0,
                         "failed": [{"stage": "ranking_snapshot", "error": str(exc)[:300]}]},
            "limitations": [
                "HLTV ranking snapshot could not be verified; no new match was accepted.",
                "The existing corpus was preserved without adding unverified teams.",
            ],
        }
        output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return result
    try:
        candidates = discover_matches(target, ranking)
    except Exception as exc:
        candidates = []
        failures.append({"stage": "match_discovery", "error": str(exc)[:300]})
    for candidate in candidates:
        if len(processed) >= target:
            break
        match_id = candidate["match_id"]
        if match_id in merged or not candidate["demo_urls"]:
            continue
        try:
            with tempfile.TemporaryDirectory(prefix="vodcoach-hltv-") as tmp:
                root = Path(tmp)
                archive = root / "match.archive"
                download(candidate["demo_urls"][0], archive)
                demo = extract_demo(archive, root / "extracted")
                match = load_demo(demo)
                episodes = [
                    ep for ep in extract_episodes(match, f"HLTV:{match_id}")
                    if ep.get("kind") == "round_context"
                ]
                if not episodes:
                    raise RuntimeError("Parsed demo produced no round-context episodes")
                item = {
                    "source": "HLTV", "source_match_id": match_id,
                    "match_id": match.match_id, "map": match.map_name,
                    "rounds": episodes, "processed_at": int(time.time()),
                    "ranking_snapshot": {"source": BASE + "/ranking/", "captured_at": int(time.time()),
                                         "top30_team_ids": ranking, "match_team_ids": candidate["team_ids"]},
                    "quality": {
                        "round_count": len(match.rounds),
                        "position_samples": sum(int(ep.get("position_samples", 0)) for ep in episodes),
                        "grenade_rounds": sum(bool(ep.get("quality", {}).get("has_grenades")) for ep in episodes),
                    },
                    "evidence_note": "Измеренные события демо; не экспертная оценка решений и не fine-tuning модели.",
                }
                merged[match_id] = item
                processed.append(match_id)
        except Exception as exc:
            failures.append({"match_id": match_id, "error": str(exc)[:300]})
        time.sleep(3)
    result = {
        "schema_version": 1, "updated_at": int(time.time()),
        "matches": list(merged.values())[-500:],
        "ranking_snapshot": {"source": BASE + "/ranking/", "captured_at": int(time.time()),
                             "top30_team_ids": ranking},
        "last_run": {"requested": target, "qualified_candidates": len(candidates),
                     "processed": len(processed), "failed": failures},
        "limitations": [
            "В корпус попадают только матчи, где обе команды присутствуют в текущем снимке HLTV Top 30.",
            "Обрабатываются только матчи с доступными скачиваемыми демками.",
            "GOTV не раскрывает POV, голос, коммуникацию и намерения игроков.",
            "Факты демки не являются экспертной оценкой и не обучают веса LLM.",
        ],
    }
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--output", type=Path, default=Path("research-data/knowledge.json"))
    args = parser.parse_args()
    result = run(args.limit, args.output)
    print(json.dumps({
        "processed": result["last_run"]["processed"],
        "qualified_candidates": result["last_run"]["qualified_candidates"],
        "failures": len(result["last_run"]["failed"]),
        "corpus": len(result["matches"]),
    }))
