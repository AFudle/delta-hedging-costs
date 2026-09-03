"""Stage 07: the inference helpers, written by hand and checked against library versions.

Moving-block bootstrap over expiry clusters (prereg v2 F.5: clusters in expiry order, blocks
of 3 consecutive clusters with circular wrapping, B = 10,000, percentile intervals, the whole
statistic recomputed in every replicate), a wild cluster bootstrap as the small-cluster
sensitivity, Holm and Benjamini-Hochberg, and the Kelly fraction. self_test() is what
tests.py runs: BH and Holm against statsmodels on inputs with ties, the percentile interval
against numpy.percentile, block resampling checked on its edges, Kelly against a numerical
maximiser of expected log growth.
"""
from typing import Callable

import numpy as np

BLOCK = 3
B_DEFAULT = 10_000
SEED = 20260902


def block_indices(n: int, block: int, rng: np.random.Generator) -> np.ndarray:
    """One resample of n cluster indices from circular moving blocks of length `block`.
    Blocks start anywhere in 0..n-1 and wrap; the last block is cut to length."""
    starts = rng.integers(0, n, size=int(np.ceil(n / block)))
    idx = (starts[:, None] + np.arange(block)[None, :]) % n
    return idx.ravel()[:n]


def block_bootstrap(n_clusters: int, stat: Callable[[np.ndarray], float], block: int = BLOCK,
                    b: int = B_DEFAULT, seed: int = SEED) -> np.ndarray:
    """Replicates of `stat` (a function of the resampled cluster index array) over b
    moving-block resamples. The caller's stat recomputes everything, exclusions included."""
    rng = np.random.default_rng(seed)
    out = np.empty(b)
    for i in range(b):
        out[i] = stat(block_indices(n_clusters, block, rng))
    return out


def percentile_interval(reps: np.ndarray, level: float = 0.95) -> tuple[float, float]:
    """Percentile interval by linear interpolation between order statistics (the numpy
    default), written out so the test can compare the two."""
    x = np.sort(np.asarray(reps, dtype=float))
    n = len(x)
    bounds = []
    for q in ((1 - level) / 2, 1 - (1 - level) / 2):
        pos = q * (n - 1)
        lo = int(np.floor(pos))
        hi = min(lo + 1, n - 1)
        bounds.append(x[lo] + (pos - lo) * (x[hi] - x[lo]))
    return bounds[0], bounds[1]


def wild_cluster_interval(cluster_values: np.ndarray, b: int = B_DEFAULT, level: float = 0.95,
                          seed: int = SEED) -> tuple[float, float]:
    """Wild cluster bootstrap for a mean of cluster-level statistics: Rademacher weights on
    the residuals about the mean, percentile interval of the recentred means. Reported as
    the small-cluster sensitivity beside the block interval."""
    x = np.asarray(cluster_values, dtype=float)
    rng = np.random.default_rng(seed)
    resid = x - x.mean()
    w = rng.choice([-1.0, 1.0], size=(b, len(x)))
    reps = x.mean() + (w * resid).mean(axis=1)
    return percentile_interval(reps, level)


def holm(pvals: np.ndarray) -> np.ndarray:
    """Holm step-down adjusted p-values (family-wise error)."""
    p = np.asarray(pvals, dtype=float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p[i])
        adj[i] = min(1.0, running)
    return adj


def bh(pvals: np.ndarray) -> np.ndarray:
    """Benjamini-Hochberg adjusted p-values (false discovery rate). Ties share a rank
    through the cumulative minimum from the top."""
    p = np.asarray(pvals, dtype=float)
    m = len(p)
    order = np.argsort(p)
    ranked = p[order] * m / np.arange(1, m + 1)
    adj_sorted = np.minimum(1.0, np.minimum.accumulate(ranked[::-1])[::-1])
    adj = np.empty(m)
    adj[order] = adj_sorted
    return adj


def kelly_fraction(outcomes: np.ndarray, probs: np.ndarray) -> float:
    """Kelly fraction for a discrete return distribution: the f in [0, 1) that maximises
    E[log(1 + f R)], found by bisection on the first-order condition E[R / (1 + f R)] = 0
    (the objective is concave, so one root). Returns 0 when the edge is not positive."""
    r, p = np.asarray(outcomes, dtype=float), np.asarray(probs, dtype=float)
    if (p * r).sum() <= 0:
        return 0.0
    f_max = 1.0 if r.min() >= 0 else min(1.0, -1.0 / r.min()) - 1e-9
    lo, hi = 0.0, f_max
    for _ in range(200):
        mid = 0.5 * (lo + hi)
        if (p * r / (1 + mid * r)).sum() > 0:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def self_test() -> None:
    from scipy.optimize import minimize_scalar
    from statsmodels.stats.multitest import multipletests
    # Holm and BH against statsmodels, inputs with ties and a p of exactly 1
    p = np.array([0.01, 0.04, 0.04, 0.20, 0.03, 1.0, 0.0004, 0.04])
    assert np.allclose(holm(p), multipletests(p, method="holm")[1])
    assert np.allclose(bh(p), multipletests(p, method="fdr_bh")[1])
    # percentile interval against numpy on a small odd sample and on a sample with ties
    for x in (np.array([3.0, 1.0, 2.0, 5.0, 4.0, 9.0, 7.0]), np.array([1.0, 1.0, 1.0, 2.0, 2.0, 3.0])):
        lo, hi = percentile_interval(x, 0.90)
        assert np.isclose(lo, np.percentile(x, 5)) and np.isclose(hi, np.percentile(x, 95))
    # block resampling edges: n = 5, block 3, every triple consecutive with wrap, length n
    rng = np.random.default_rng(1)
    for _ in range(200):
        idx = block_indices(5, 3, rng)
        assert len(idx) == 5
        for start in range(0, 5, 3):
            chunk = idx[start:start + 3]
            assert np.all((chunk[1:] - chunk[:-1]) % 5 == 1)
    idx = block_indices(1, 3, rng)
    assert idx.tolist() == [0]
    # block bootstrap of a mean is centred on the sample mean with block 1
    x = np.array([1.0, 4.0, 2.0, 8.0, 5.0, 7.0, 3.0, 6.0])
    reps = block_bootstrap(len(x), lambda i: x[i].mean(), block=1, b=4000, seed=3)
    assert abs(reps.mean() - x.mean()) < 0.1
    # Kelly against numerical maximisation of expected log growth on a three-point return
    r, pr = np.array([-1.0, 0.5, 2.0]), np.array([0.3, 0.4, 0.3])
    num = minimize_scalar(lambda f: -(pr * np.log1p(f * r)).sum(), bounds=(0, 0.999), method="bounded").x
    assert abs(kelly_fraction(r, pr) - num) < 1e-5
    assert kelly_fraction(np.array([-1.0, 1.0]), np.array([0.6, 0.4])) == 0.0
    # even-money bet with p = 0.6: f* = 2p - 1 = 0.2
    assert abs(kelly_fraction(np.array([-1.0, 1.0]), np.array([0.4, 0.6])) - 0.2) < 1e-6
    print("  stats: Holm and BH match statsmodels with ties, percentile matches numpy, blocks wrap, Kelly matches the optimiser")


if __name__ == "__main__":
    self_test()
