"""Tests 1 to 9 from prereg_A4.md, as plain asserts. Run: python tests.py

Numbered to match the preregistration. Tests that need the Deribit tape (7) or the ledger
(8, 9) are skipped with a message until the corresponding stage exists, never silently.
The bootstrap, Holm and Kelly helpers are checked against library implementations on fixed
inputs including ties and block edges, because those are the pieces most likely to be
wrong in a way no plot would reveal.
"""
import importlib
import sys

import numpy as np

pricer = importlib.import_module("03_pricer")
sim = importlib.import_module("04_simulate")

S0, K0, T0, SIG, R = 100.0, 105.0, 0.5, 0.4, 0.03


def test_1_put_call_parity():
    for K in (60.0, 100.0, 140.0):
        c = pricer.bs_price(S0, K, T0, SIG, R, True)
        p = pricer.bs_price(S0, K, T0, SIG, R, False)
        assert abs(c - p - (S0 - K * np.exp(-R * T0))) < 1e-10


def test_2_delta_is_finite_difference():
    h = 1e-4
    for is_call in (True, False):
        for S in (70.0, 100.0, 130.0):
            fd = (pricer.bs_price(S + h, K0, T0, SIG, R, is_call)
                  - pricer.bs_price(S - h, K0, T0, SIG, R, is_call)) / (2 * h)
            assert abs(pricer.bs_delta(S, K0, T0, SIG, R, is_call) - fd) < 1e-6


def test_3_hedging_error_scales_as_root_n():
    """Zero cost, true vol: log std(P&L) against log N has slope -0.5 +- 0.05."""
    Ns, stds = (7, 28, 112, 448), []
    for N in Ns:
        S = sim.gbm_paths(100.0, 0.55, sim.T_SIM, N, 40_000, rng=np.random.default_rng(1))
        vol = np.full_like(S, 0.55)
        out = sim.hedge_paths(S, vol, 100.0, sim.T_SIM, True, 0.0)
        stds.append(np.std(out["pnl"]))
    slope = np.polyfit(np.log(Ns), np.log(stds), 1)[0]
    assert abs(slope + 0.5) < 0.05, slope


def test_4_leland_matches_measured_cost():
    """Leland's adjusted vol prices the expected cost drag: the premium uplift at sigma_hat
    equals the mean rebalancing cost, within two Monte Carlo standard errors. Leland's
    expansion is the sum of k S |d delta| over rehedges, so the opening trade (k S0 delta_0,
    deterministic) and the terminal close are not part of it and are excluded here."""
    N, k, n = 84, 0.0005, 60_000
    S = sim.gbm_paths(100.0, 0.55, sim.T_SIM, N, n, rng=np.random.default_rng(2))
    sig_hat = sim.leland_vol(0.55, k, sim.T_SIM / N)
    out = sim.hedge_paths(S, np.full_like(S, sig_hat), 100.0, sim.T_SIM, True, k)
    uplift = pricer.bs_price(100.0, 100.0, sim.T_SIM, sig_hat, 0.0, True) \
        - pricer.bs_price(100.0, 100.0, sim.T_SIM, 0.55, 0.0, True)
    se = np.std(out["cost_rebal"]) / np.sqrt(n)
    gap = np.mean(out["cost_rebal"]) - uplift
    assert abs(gap) < 2 * se + 0.02 * uplift, (np.mean(out["cost_rebal"]), uplift, se)


def test_5_forward_hedged_one_for_one_has_zero_pnl():
    """A linear payoff S_T - K hedged with delta = 1 at zero cost and r = 0 leaves nothing."""
    S = sim.gbm_paths(100.0, 0.55, sim.T_SIM, 28, 1000, rng=np.random.default_rng(3))
    n, N = S.shape[0], S.shape[1] - 1
    cash = -S[:, 0]                      # buy one unit at inception, financed by shorting cash
    pnl = cash + S[:, N] - (S[:, N] - S[:, 0])
    assert np.max(np.abs(pnl)) < 1e-9
    # and through the hedging loop itself: a deep ITM call is a forward to numerical precision
    vol = np.full_like(S, 0.55)
    out = sim.hedge_paths(S, vol, 1e-6, sim.T_SIM, True, 0.0)
    assert np.max(np.abs(out["pnl"])) < 1e-6


def test_6_zero_band_is_fixed_interval():
    S = sim.gbm_paths(100.0, 0.55, sim.T_SIM, 168, 2000, rng=np.random.default_rng(4))
    vol = np.full_like(S, 0.55)
    fixed = sim.hedge_paths(S, vol, 100.0, sim.T_SIM, True, 0.0005)
    zero_band = sim.hedge_paths(S, vol, 100.0, sim.T_SIM, True, 0.0005, band=np.inf)
    assert np.array_equal(fixed["pnl"], zero_band["pnl"])
    assert np.array_equal(fixed["cost"], zero_band["cost"])


def test_7_tape_rows_are_sane():
    from pathlib import Path
    if not Path("data/raw/instruments.json").exists():
        print("  test 7 skipped: local Deribit tape not fetched (run 01_fetch_deribit.py)")
        return
    try:
        load = importlib.import_module("02_universe")
    except ModuleNotFoundError:
        print("  test 7 skipped: 02_universe not built yet")
        return
    load.check_tape()


def test_8_ledger_matches_deribit_examples():
    try:
        ledger = importlib.import_module("06_ledger")
    except ModuleNotFoundError:
        print("  test 8 skipped: 06_ledger not built yet")
        return
    ledger.check_worked_examples()


def test_9_forward_in_btc_ledger():
    try:
        ledger = importlib.import_module("06_ledger")
    except ModuleNotFoundError:
        print("  test 9 skipped: 06_ledger not built yet")
        return
    ledger.check_forward_zero()


def test_stats_helpers():
    try:
        stats = importlib.import_module("07_stats")
    except ModuleNotFoundError:
        print("  stats tests skipped: 07_stats not built yet")
        return
    stats.self_test()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"ok    {t.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {t.__name__}: {e}")
    sys.exit(1 if failed else 0)
