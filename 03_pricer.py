"""Stage 03: Black-Scholes pricer and Greeks, vectorised over numpy arrays.

Everything downstream (simulation, the empirical loop, the Hull-White delta) imports from here,
so the conventions are fixed once:
  S, K in USD; T in years; sigma annualised as a fraction (0.55 not 55); r continuously
  compounded. Deribit reports iv in percent on the tape, so the loader divides by 100 before
  anything reaches these functions.
  Arrays broadcast, so one call prices 100k paths at one strike or one path at many strikes.
  At T <= 0 the functions return intrinsic value and the corresponding step-function delta,
  which is what the terminal step of a hedging loop needs.
"""
import numpy as np
from scipy.special import ndtr

SQRT_2PI = np.sqrt(2 * np.pi)
T_FLOOR = 1e-12       # keeps d1 finite on the expiry step; intrinsic is used below this


def _d1_d2(S, K, T, sigma, r):
    T = np.maximum(T, T_FLOOR)
    # Heston with full truncation can hand over sigma = 0 on a step; the floor keeps d1
    # finite there (delta then sits at 0 or 1 by the sign of log(S / K), as it should).
    vol = np.maximum(sigma * np.sqrt(T), T_FLOOR)
    d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / vol
    return d1, d1 - vol


def bs_price(S, K, T, sigma, r, is_call):
    """Black-Scholes (1973) price. is_call is a bool or bool array; puts come from the same
    d1, d2 with the signs flipped rather than via parity so test 1 checks something real."""
    S, K, T, sigma = np.broadcast_arrays(*map(np.asarray, (S, K, T, sigma)))
    d1, d2 = _d1_d2(S, K, T, sigma, r)
    disc = np.exp(-r * np.maximum(T, 0))
    call = S * ndtr(d1) - K * disc * ndtr(d2)
    put = K * disc * ndtr(-d2) - S * ndtr(-d1)
    intrinsic = np.where(is_call, np.maximum(S - K, 0), np.maximum(K - S, 0))
    return np.where(T <= 0, intrinsic, np.where(is_call, call, put))


def bs_delta(S, K, T, sigma, r, is_call):
    S, K, T, sigma = np.broadcast_arrays(*map(np.asarray, (S, K, T, sigma)))
    d1, _ = _d1_d2(S, K, T, sigma, r)
    live = np.where(is_call, ndtr(d1), ndtr(d1) - 1)
    expired = np.where(is_call, (S > K) * 1.0, (S < K) * -1.0)
    return np.where(T <= 0, expired, live)


def bs_gamma(S, K, T, sigma, r):
    S, K, T, sigma = np.broadcast_arrays(*map(np.asarray, (S, K, T, sigma)))
    d1, _ = _d1_d2(S, K, T, sigma, r)
    T = np.maximum(T, T_FLOOR)
    return np.where(T <= T_FLOOR, 0.0, np.exp(-0.5 * d1 ** 2) / (SQRT_2PI * S * sigma * np.sqrt(T)))


def bs_vega(S, K, T, sigma, r):
    """dV/dsigma per unit of vol (not per vol point)."""
    S, K, T, sigma = np.broadcast_arrays(*map(np.asarray, (S, K, T, sigma)))
    d1, _ = _d1_d2(S, K, T, sigma, r)
    T = np.maximum(T, T_FLOOR)
    return np.where(T <= T_FLOOR, 0.0, S * np.exp(-0.5 * d1 ** 2) / SQRT_2PI * np.sqrt(T))


def hw_delta(S, K, T, sigma, r, is_call, coef):
    """Hull and White (2017) minimum-variance delta:
        delta_MV = delta_BS + vega / (S sqrt(T)) * (a + b delta_BS + c delta_BS^2).
    coef = (a, b, c) estimated once on the exploration split (stage 06) and frozen. With
    coef = (0, 0, 0) this is the BS delta, which is how the ablation switch works."""
    a, b, c = coef
    d = bs_delta(S, K, T, sigma, r, is_call)
    T = np.maximum(np.asarray(T, dtype=float), T_FLOOR)
    scale = bs_vega(S, K, T, sigma, r) / (np.asarray(S, dtype=float) * np.sqrt(T))
    return d + scale * (a + b * d + c * d ** 2)


def ww_halfwidth(S, T, sigma, r, gamma, k, risk_aversion):
    """Whalley and Wilmott (1997) asymptotic no-transaction half-width in delta units:
        H = (3 exp(-r (T - t)) k S Gamma^2 / (2 lambda))^(1/3),
    k the proportional cost as a fraction of value traded, lambda the risk aversion."""
    return (3 * np.exp(-r * np.maximum(T, 0)) * k * S * gamma ** 2 / (2 * risk_aversion)) ** (1 / 3)
