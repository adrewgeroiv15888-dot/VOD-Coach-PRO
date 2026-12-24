"""Deterministic routing for DeepSeek reasoning effort (no extra API calls)."""


def choose_effort(task: str, facts: dict | None = None) -> str:
    """Prefer high for coaching decisions; low for straightforward summaries.

    Unknown tasks default to high. Missing evidence is not evidence of simplicity.
    """
    facts = facts or {}
    if task in {"summary", "statistics"}:
        return "low"
    if task == "moment":
        # A short, well-evidenced sequence can be summarized cheaply. Complex
        # multi-event situations or missing context deserve deeper review.
        kills = facts.get("round_kills")
        evidence = facts.get("evidence")
        if (isinstance(kills, list) and 1 <= len(kills) <= 2
                and isinstance(evidence, list) and evidence
                and not facts.get("grenade_events")
                and not facts.get("position_samples")):
            return "low"
    return "high"
