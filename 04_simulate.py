"""Stage 04: path generators and the discrete hedging loop used by the simulation leg.

Conventions (same as 03_pricer): one unit of the option is sold at the model premium, the
hedge is held in the underlying, cash earns r continuously, and the terminal P&L is the
self-financing residual
    P&L_T = cash_T + pos_T * S_T - payoff_T
in the same currency as S. The simulation leg is a linear-underlying world by design; the
native-BTC ledger of the empirical leg lives in 06_ledger.

Costs are proportional to value traded: k * S * |d pos|, charged on the opening trade, on
every rebalance and on closing the hedge at expiry. Leland's k is a round trip, so the
adjusted vol below uses 2k.

Path grids. GBM and Merton are exact on the hedge grid (no discretisation error to confuse
with hedging error). Heston is Euler with full truncation on an hourly grid and sampled onto
the hedge grid, so hedge grids must divide the hourly count: with T = 28 days that is
N in {28, 168, 672} (daily, 4-hourly, hourly). Preregistration v2 section F.1 fixes the
parameter sets and the seed rule (20260902 + model index).
"""
import importlib

import numpy as np

pricer = importlib.import_module("03_pricer")

SEED_BASE = 20260902
MODEL_INDEX = {"gbm": 0, "heston": 1, "merton": 2}
T_SIM = 28 / 365                 # matches the empirical 4-week horizon
HOURS = 28 * 24                  # Heston fine grid
R = 0.0

# Section F.1 parameter sets. The BTC-like sets are round-number defaults, not calibrations.
HESTON = {
    "equity": dict(v0=0.04, theta=0.04, kappa=2.0, xi=0.4, rho=-0.7),
    "btc": dict(v0=0.3025, theta=0.3025, kappa=2.0, xi=1.2, rho=-0.2),
}
MERTON = {
    "equity": dict(sigma=0.20, lam=0.5, mu_j=-0.05, sigma_j=0.10),
    "btc": dict(sigma=0.55, lam=4.0, mu_j=0.0, sigma_j=0.08),
}


def rng_for(model, offset=0):
    return np.random.default_rng(SEED_BASE + MODEL_INDEX[model] + offset)


def gbm_paths(S0, sigma, T, n_steps, n_paths, r=R, rng=None):
    """Exact log-Euler: log S_{i+1} = log S_i + (r - sigma^2/2) dt + sigma sqrt(dt) Z."""
    rng = rng or rng_for("gbm")
    dt = T / n_steps
    z = rng.standard_normal((n_paths, n_steps))
    steps = (r - 0.5 * sigma ** 2) * dt + sigma * np.sqrt(dt) * z
    logS = np.cumsum(np.concatenate([np.full((n_paths, 1), np.log(S0)), steps], axis=1), axis=1)
    return np.exp(logS)


def merton_paths(S0, p, T, n_steps, n_paths, r=R, rng=None):
    """Exact compound Poisson in log space. Given n jumps in a step the jump sum is
    N(n mu_j, n sigma_j^2), so one normal per step does it. The drift carries the
    compensator lam * kappa_j so the discounted price is still a martingale."""
    rng = rng or rng_for("merton")
    dt = T / n_steps
    kappa_j = np.exp(p["mu_j"] + 0.5 * p["sigma_j"] ** 2) - 1
    z = rng.standard_normal((n_paths, n_steps))
    n_jumps = rng.poisson(p["lam"] * dt, (n_paths, n_steps))
    jumps = n_jumps * p["mu_j"] + np.sqrt(n_jumps) * p["sigma_j"] * rng.standard_normal((n_paths, n_steps))
    steps = (r - 0.5 * p["sigma"] ** 2 - p["lam"] * kappa_j) * dt + p["sigma"] * np.sqrt(dt) * z + jumps
    logS = np.cumsum(np.concatenate([np.full((n_paths, 1), np.log(S0)), steps], axis=1), axis=1)
    return np.exp(logS)


def merton_total_vol(p):
    """What a hedger who knows the model would plug into Black-Scholes: the total
    variance rate of log returns, diffusion plus jumps."""
    return np.sqrt(p["sigma"] ** 2 + p["lam"] * (p["mu_j"] ** 2 + p["sigma_j"] ** 2))


def heston_paths(S0, p, T, n_steps, n_paths, r=R, rng=None):
    """Full-truncation Euler (Lord, Koekkoek and van Dijk 2010) on the hourly grid, returning
    S and the instantaneous vol sqrt(v) sampled on the hedge grid of n_steps."""
    rng = rng or rng_for("heston")
    fine = int(round(T * 365 * 24))
    assert fine % n_steps == 0, "hedge grid must divide the hourly grid"
    every = fine // n_steps
    dt = T / fine
    logS = np.full(n_paths, np.log(S0))
    v = np.full(n_paths, p["v0"])
    S_out = np.empty((n_paths, n_steps + 1))
    vol_out = np.empty((n_paths, n_steps + 1))
    S_out[:, 0], vol_out[:, 0] = S0, np.sqrt(p["v0"])
    for i in range(1, fine + 1):
        z1 = rng.standard_normal(n_paths)
        z2 = p["rho"] * z1 + np.sqrt(1 - p["rho"] ** 2) * rng.standard_normal(n_paths)
        vp = np.maximum(v, 0.0)
        logS += (r - 0.5 * vp) * dt + np.sqrt(vp * dt) * z1
        v = v + p["kappa"] * (p["theta"] - vp) * dt + p["xi"] * np.sqrt(vp * dt) * z2
        if i % every == 0:
            S_out[:, i // every] = np.exp(logS)
            vol_out[:, i // every] = np.sqrt(np.maximum(v, 0.0))
    return S_out, vol_out


def leland_vol(sigma, k, dt):
    """Leland (1985): sigma_hat^2 = sigma^2 (1 + sqrt(2 / (pi dt)) * K / sigma) with K the
    round-trip cost, i.e. 2k for a one-way cost k."""
    return sigma * np.sqrt(1 + np.sqrt(2 / (np.pi * dt)) * 2 * k / sigma)


def new_position(target, pos, half_width, to_target):
    """Band rule. With half_width = 0 every changed delta trades and lands exactly on the
    target, so a zero band reproduces fixed-interval rehedging bit for bit (test 6)."""
    diff = target - pos
    trade = np.abs(diff) > half_width
    landing = target if to_target else target - np.sign(diff) * half_width
    return np.where(trade, landing, pos)


def hedge_paths(S, vol, K, T, is_call, k, r=R, coef=(0.0, 0.0, 0.0), band=None,
                to_target=False, hedge_at=None):
    """Discrete hedge of one short option along each path, vectorised across paths.
    S, vol: (n_paths, N+1). vol is what the hedger sees at each step (true sigma under GBM,
    sqrt(v_t) under Heston). coef: Hull-White (a, b, c); zeros give the BS delta. band:
    None or the risk aversion for the Whalley-Wilmott half-width. hedge_at: steps at which
    trading is allowed (default all); used for the static-delta baseline."""
    n_paths, n1 = S.shape
    N = n1 - 1
    dt = T / N
    premium = pricer.bs_price(S[:, 0], K, T, vol[:, 0], r, is_call)
    cash = premium.copy()
    pos = np.zeros(n_paths)
    cost = np.zeros(n_paths)
    cost_rebal = np.zeros(n_paths)          # rebalances only: what Leland's sigma_hat prices
    trades = np.zeros(n_paths)
    for i in range(N):                      # the for is over rehedge times, as promised
        if hedge_at is not None and i not in hedge_at:
            cash *= np.exp(r * dt)
            continue
        s, tau, sig = S[:, i], T - i * dt, vol[:, i]
        target = pricer.hw_delta(s, K, tau, sig, r, is_call, coef)
        if band is None:
            half_width = 0.0
        else:
            gamma = pricer.bs_gamma(s, K, tau, sig, r)
            half_width = pricer.ww_halfwidth(s, tau, sig, r, gamma, k, band)
        pos_new = new_position(target, pos, half_width, to_target)
        traded = pos_new - pos
        cash -= traded * s + k * np.abs(traded) * s
        cost += k * np.abs(traded) * s
        if i > 0:
            cost_rebal += k * np.abs(traded) * s
        trades += traded != 0
        pos = pos_new
        cash *= np.exp(r * dt)
    s_T = S[:, N]
    payoff = np.where(is_call, np.maximum(s_T - K, 0), np.maximum(K - s_T, 0))
    cash += pos * s_T - k * np.abs(pos) * s_T
    cost += k * np.abs(pos) * s_T
    return {"pnl": cash - payoff, "cost": cost, "cost_rebal": cost_rebal, "trades": trades,
            "premium": premium}


def fit_hw_coef(S, vol, K, T, is_call, r=R, max_age_steps=1):
    """OLS for Hull-White (a, b, c) on simulated steps: regress the delta-hedged price change
    (df - delta_BS dS) on vega / (S sqrt(tau)) * {1, delta, delta^2} * dS. Marks are BS at the
    vol the hedger sees, the same convention as the hedging loop. Returns (a, b, c)."""
    N = S.shape[1] - 1
    dt = T / N
    ys, xs = [], []
    for i in range(N - 1):
        s0, s1, tau = S[:, i], S[:, i + 1], T - i * dt
        f0 = pricer.bs_price(s0, K, tau, vol[:, i], r, is_call)
        f1 = pricer.bs_price(s1, K, tau - dt, vol[:, i + 1], r, is_call)
        d = pricer.bs_delta(s0, K, tau, vol[:, i], r, is_call)
        scale = pricer.bs_vega(s0, K, tau, vol[:, i], r) / (s0 * np.sqrt(tau)) * (s1 - s0)
        ys.append(f1 - f0 - d * (s1 - s0))
        xs.append(np.column_stack([scale, scale * d, scale * d ** 2]))
    y, X = np.concatenate(ys), np.concatenate(xs)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return tuple(coef)
