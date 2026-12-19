"""Small, dependency-free Bayesian helpers (uniform Beta(1,1) prior)."""
from __future__ import annotations

import random
from math import comb


def prob_rate_below(k: int, n: int, p0: float) -> float:
    """P(true rate < p0 | k successes in n), uniform prior.
    Uses I_p0(k+1, n-k+1) = P(Bin(n+1, p0) >= k+1)."""
    if n <= 0:
        return 0.5
    m = n + 1
    return sum(comb(m, j) * p0**j * (1 - p0) ** (m - j) for j in range(k + 1, m + 1))


def prob_a_greater_b(k1: int, n1: int, k2: int, n2: int, draws: int = 4000, seed: int = 7) -> float:
    """P(rate_a > rate_b) by Monte-Carlo over the two Beta posteriors (fixed seed -> deterministic)."""
    if n1 <= 0 or n2 <= 0:
        return 0.5
    rnd = random.Random(seed)
    wins = 0
    for _ in range(draws):
        a = rnd.betavariate(k1 + 1, n1 - k1 + 1)
        b = rnd.betavariate(k2 + 1, n2 - k2 + 1)
        wins += a > b
    return wins / draws


def pct(k: int, n: int) -> str:
    return f"{(100.0 * k / n):.0f}%" if n else "—"
