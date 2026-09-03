"""Stage 08: feasibility diagnostic for the empirical leg after kill criterion 1 fired.

Kill criterion 1 (prereg v2 amendment E) fired in stage 02: 2 expiry clusters survive the
pre-registered entry and staleness rules, 30 are needed. This stage answers one question for
the person who has to decide what happens next: how many clusters would survive under other
entry windows and iv ages? It reads the same cache as stage 02, applies no rule to the
analysis, and writes two tables. Nothing here feeds P1 or P2; the pre-registered rules are
unchanged and the kill stands (DECISIONS.md, "Kill criterion 1 fired").
"""
import importlib
import os

import numpy as np
import pandas as pd

u = importlib.import_module("02_universe")

ENTRY_WINDOWS_MIN = (5, 15, 30, 60)
IV_AGES_H = (1, 4, 24)
THRESHOLDS = (0.25, 0.50)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "outputs")


def stale_shares(inst, grid, is_daily):
    """Stale share on the hourly and daily grids at each iv age in IV_AGES_H."""
    _, _, age, _ = u.iv_at(inst, grid)
    age = np.where(np.isnan(age), np.inf, age)
    out = {}
    for h in IV_AGES_H:
        stale = age > h * 3600
        out[f"stale_h_{h}h"] = float(stale.mean())
        out[f"stale_d_{h}h"] = float(stale[is_daily].mean())
    return out


def contract_diagnostic(tag, option_type, inst, fills, t0, split):
    """Timing of the first executable print and staleness at several ages for one contract."""
    prints = inst[~inst.block]
    after = prints[prints.timestamp > t0 + u.FILL_DELAY_MS]
    before = prints[prints.timestamp <= t0]
    grid = fills.grid_ts.values
    is_daily = ((grid - t0) // u.HOUR_MS) % 24 == 0
    gaps = np.diff(prints.timestamp.values) / u.HOUR_MS
    row = dict(tag=tag, ot=option_type, split=split, instrument=inst.instrument_name.iloc[0],
               block_share=float(inst.block.mean()), n=len(prints),
               first_after_s=(after.timestamp.iloc[0] - t0) / 1000 if len(after) else np.nan,
               last_before_s=(t0 - before.timestamp.iloc[-1]) / 1000 if len(before) else np.nan,
               skip_h=float(fills.skipped.mean()), med_gap_h=float(np.median(gaps)) if len(gaps) else np.nan)
    row.update(stale_shares(inst, grid, is_daily))
    return row


def expiry_diagnostics(tag, expiry_ms):
    """Both selected contracts of one expiry, selection exactly as stage 02 does it."""
    t0 = expiry_ms - u.HORIZON_MS
    pre = u.tape(u.load(os.path.join(u.RAW, "opt_pre", f"{tag}.json")))
    full = u.tape(u.load(os.path.join(u.RAW, "opt_full", f"{tag}.json")))
    if pre.empty or full.empty:
        return []
    fills = u.perp_fills(u.load(os.path.join(u.RAW, "perp", f"{tag}.json")))
    index, _ = u.index_at_t0(pre, t0)
    rows = []
    for option_type in ("call", "put"):
        k, _ = u.select_strike(pre, t0, index, option_type)
        if k is None:
            continue
        inst = full[(full.strike == k) & (full.option_type == option_type)]
        rows.append(contract_diagnostic(tag, option_type, inst, fills, t0, u.split_of(expiry_ms, "")))
    return rows


def survivor_grid(df):
    """Contracts and distinct expiries (clusters) that would pass an entry window, an iv age
    and a staleness threshold on the daily grid. The pre-registered cell is 5 min, 1 h, 25 %."""
    rows = []
    for w in ENTRY_WINDOWS_MIN:
        for h in IV_AGES_H:
            for thr in THRESHOLDS:
                ok = (df.first_after_s <= w * 60) & (df[f"stale_d_{h}h"] + df.skip_h <= thr)
                rows.append(dict(entry_window_min=w, iv_age_h=h, threshold=thr,
                                 contracts=int(ok.sum()), clusters=int(df[ok].tag.nunique()),
                                 clusters_exploration=int(df[ok & (df.split == "exploration")].tag.nunique()),
                                 clusters_validation=int(df[ok & (df.split == "validation")].tag.nunique())))
    return pd.DataFrame(rows)


def main():
    rows = []
    for tag, e in u.cached_expiries(include_test=False):
        rows.extend(expiry_diagnostics(tag, e))
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "universe_feasibility.csv"), index=False)
    grid = survivor_grid(df)
    grid.to_csv(os.path.join(OUT, "feasibility_grid.csv"), index=False)
    print(f"{len(df)} contracts on {df.tag.nunique()} expiries")
    print("first executable print after t0, minutes: quartiles",
          np.round(df.first_after_s.quantile([0.25, 0.5, 0.75]).values / 60, 1))
    print("stale share, daily grid, 1 h age: median", round(df.stale_d_1h.median(), 3))
    print(grid.to_string(index=False))


if __name__ == "__main__":
    main()
