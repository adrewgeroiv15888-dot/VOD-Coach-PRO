"""Bounded HLTV demo research worker; extracts facts, never raw demo uploads."""
from __future__ import annotations
import argparse, json, re, shutil, subprocess, tempfile, time, urllib.request
from pathlib import Path
from vodcoach.parser import load_demo
from vodcoach.pro_knowledge import extract_episodes

BASE = "https://www.hltv.org"
UA = "VODCoachPRO-Research/1.0"
MAX_MATCHES = 2
MAX_BYTES = 500 * 1024 * 1024

def fetch(url: str, limit: int = 5_000_000) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": BASE + "/"})
    with urllib.request.urlopen(req, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("HLTV response exceeded safety limit")
    return data

def discover_matches(limit: int) -> list[str]:
    html = fetch(BASE + "/matches/").decode("utf-8", "replace")
    ids = list(dict.fromkeys(re.findall(r'href=["\']/matches/(\d+)/', html)))
    return ids[:max(10, min(int(limit) * 10, 20))]

def demo_urls(match_id: str) -> list[str]:
    html = fetch(f"{BASE}/matches/{match_id}/").decode("utf-8", "replace")
    ids = list(dict.fromkeys(re.findall(r'href=["\'](/download/demo/\d+)', html)))
    return [BASE + value for value in ids]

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
    unar = shutil.which("unar")
    seven = shutil.which("7z")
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
    processed, failures = [], []
    target = max(1, min(int(limit), MAX_MATCHES))
    output.parent.mkdir(parents=True, exist_ok=True)
    old = {"matches": []}
    if output.exists():
        try:
            old = json.loads(output.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            old = {"matches": []}
    known_ids = {str(x.get("source_match_id")) for x in old.get("matches", [])
                 if isinstance(x, dict) and x.get("source_match_id")}
    for match_id in discover_matches(target):
        if len(processed) >= target:
            break
        if str(match_id) in known_ids:
            continue
        try:
            urls = demo_urls(match_id)
            if urls:
                with tempfile.TemporaryDirectory(prefix="vodcoach-hltv-") as tmp:
                    root = Path(tmp)
                    archive = root / "match.archive"
                    download(urls[0], archive)
                    demo = extract_demo(archive, root / "extracted")
                    match = load_demo(demo)
                    rounds = [e for e in extract_episodes(match, f"HLTV:{match_id}") if e.get("kind") == "round_context"]
                    processed.append({
                        "source": "HLTV", "source_match_id": match_id, "match_id": match.match_id,
                        "map": match.map_name, "rounds": rounds, "processed_at": int(time.time()),
                        "quality": {"round_count": len(match.rounds),
                                    "position_samples": sum(int(e.get("position_samples", 0)) for e in rounds),
                                    "grenade_rounds": sum(bool(e.get("quality", {}).get("has_grenades")) for e in rounds)},
                        "evidence_note": "Измеренные события демо, не экспертная оценка решений."
                    })
        except Exception as exc:
            failures.append({"match_id": match_id, "error": str(exc)[:300]})
        time.sleep(3)
    merged = {str(x.get("source_match_id")): x for x in old.get("matches", [])
              if isinstance(x, dict) and x.get("source_match_id")}
    for item in processed: merged[str(item["source_match_id"])] = item
    result = {"schema_version": 1, "updated_at": int(time.time()), "matches": list(merged.values())[-500:],
              "last_run": {"processed": len(processed), "failed": failures},
              "limitations": ["Только матчи с доступными демками.", "POV, голос и намерения не выводятся из GOTV.", "Победа не доказывает правильность тактики."]}
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return result

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=MAX_MATCHES)
    p.add_argument("--output", type=Path, default=Path("research-data/knowledge.json"))
    a = p.parse_args()
    result = run(a.limit, a.output)
    print(json.dumps({"processed": result["last_run"]["processed"], "failures": len(result["last_run"]["failed"]), "corpus": len(result["matches"])}))
