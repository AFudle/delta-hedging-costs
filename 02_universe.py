"""Stage 02: turn the cached tape into the cohort and its decision-time step tables.

For each monthly expiry E: t0 = E - 28 d at 08:00 UTC; the call and the put whose strike is
nearest the index among strikes with at least 20 trades in the 7 days before t0 (prereg
amendment B); entry at the first print after t0 + 1 s (amendment H); hourly grid from t0 to
E with the iv and the perp fill each step would have seen (amendment D). Nothing here looks
past the decision time: the index at t0 is the one carried on the last option print at or
before t0, not the perp print that follows it.

Writes data/universe/cohort.csv, data/universe/excluded.csv, data/universe/steps/<inst>.csv.
Run: python 02_universe.py                 (exploration + validation expiries)
     python 02_universe.py --include-test  (only after the freeze; logs the commit hash)
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "data", "raw")
UNI = os.path.join(HERE, "data", "universe")

HOUR_MS = 3_600_000
DAY_MS = 24 * HOUR_MS
HORIZON_MS = 28 * DAY_MS
LOOKBACK_MS = 7 * DAY_MS
MIN_TRADES_SELECT = 20      # amendment B: strikes eligible at t0
IV_MAX_AGE_MS = HOUR_MS     # amendment D: older than this is stale-iv
FILL_DELAY_MS = 1_000       # amendment D and H: first print after t + 1 s
FILL_WINDOW_MS = 300_000    # ... within 5 min, else skipped (hedge) or excluded (entry)
MAX_BAD_SHARE = 0.25        # amendment D: stale or skipped steps above this excludes
SIZE_CAP_BTC = 1.0          # amendment H
IV_BOUNDS = (0.01, 10.0)    # sanity band on trade iv after the percent-to-fraction fix
BURNED = "BTC-29MAR24-65000-C"
SPLIT_YEARS = {"exploration": (2020, 2022), "validation": (2023, 2024), "test": (2025, 2026)}


def utc(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc)


def load(path):
    with open(path) as f:
        return json.load(f)["result"]


def split_of(expiry_ms, instrument):
    if instrument == BURNED:
        return "exploration"          # inspected in the spike, so it cannot be validation
    year = utc(expiry_ms).year
    return next((name for name, (a, b) in SPLIT_YEARS.items() if a <= year <= b), None)


def tape(rows):
    """Option prints from one cached file as one frame. De-duplicated on trade_id, block
    trades flagged (never fills, never iv observations), iv from percent to a fraction.
    iv == 0 rows keep their price but take the last valid iv on the instrument, with the
    time of that observation kept so the age is honest (prereg change-log item 3)."""
    frames = []
    for r in rows:
        if r["trades"]:
            df = pd.DataFrame(r["trades"])
            df["strike"], df["option_type"] = r["strike"], r["option_type"]
            frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["timestamp", "trade_seq", "trade_id", "block", "iv"])
    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates("trade_id").sort_values(["timestamp", "trade_seq"], ignore_index=True)
    df["block"] = df.get("block_trade_id", pd.Series(index=df.index, dtype=object)).notna()
    df["liquidation"] = df.get("liquidation", pd.Series(index=df.index, dtype=object)).notna()
    df["iv"] = df["iv"] / 100.0
    valid = (df["iv"] > 0) & ~df["block"]
    df["iv_zero"] = (df["iv"] <= 0) & ~df["block"]
    df["iv_obs_ts"] = df["timestamp"].where(valid)
    df["iv"] = df["iv"].where(valid)
    grp = df.groupby("instrument_name", sort=False)
    df["iv"], df["iv_obs_ts"] = grp["iv"].ffill(), grp["iv_obs_ts"].ffill()
    return df


def index_at_t0(pre, t0):
    """Index carried on the last non-block option print at or before t0 across the expiry's
    strikes. Returns (index, age in seconds)."""
    before = pre[(pre.timestamp <= t0) & ~pre.block]
    if before.empty:
        raise RuntimeError("no option print before t0")
    last = before.iloc[-1]
    return float(last.index_price), (t0 - int(last.timestamp)) / 1000


def select_strike(pre, t0, index, option_type):
    """Nearest strike to the index among those with MIN_TRADES_SELECT non-block prints in
    [t0 - 7 d, t0]. Ties go to the lower strike."""
    win = pre[(pre.option_type == option_type) & ~pre.block
              & (pre.timestamp > t0 - LOOKBACK_MS) & (pre.timestamp <= t0)]
    counts = win.groupby("strike").size()
    eligible = counts[counts >= MIN_TRADES_SELECT]
    if eligible.empty:
        return None, 0
    strikes = np.array(sorted(eligible.index))
    dist = np.abs(strikes - index)
    k = strikes[np.flatnonzero(dist == dist.min())[0]]
    return float(k), int(eligible[k])


def entry_trade(inst, t0):
    """First non-block print in (t0 + 1 s, t0 + 5 min]. None means no executable entry."""
    win = inst[~inst.block & (inst.timestamp > t0 + FILL_DELAY_MS) & (inst.timestamp <= t0 + FILL_WINDOW_MS)]
    return None if win.empty else win.iloc[0]


def iv_at(inst, grid_ts):
    """Decision-time iv per amendment D: last valid observation at or before t, its age,
    and the stale flag when that age exceeds one hour."""
    obs = inst[inst.iv_obs_ts.notna()][["iv_obs_ts", "iv"]].drop_duplicates("iv_obs_ts")
    obs = obs.sort_values("iv_obs_ts")
    pos = np.searchsorted(obs.iv_obs_ts.values, grid_ts, side="right") - 1
    ok = pos >= 0
    iv = np.where(ok, obs.iv.values[np.maximum(pos, 0)], np.nan)
    ts = np.where(ok, obs.iv_obs_ts.values[np.maximum(pos, 0)], np.nan)
    age = (grid_ts - ts) / 1000
    return iv, ts, age, ~ok | (age > IV_MAX_AGE_MS / 1000)


def perp_fills(windows):
    """Per grid point: the first print (the fill), plus the first buy and the first sell for
    the direction-matched ablation. Empty window means the step is skipped."""
    rows = []
    for w in windows:
        t, tr = w["grid_ts"], sorted(w["trades"], key=lambda x: (x["timestamp"], x["trade_seq"]))
        assert all(t + FILL_DELAY_MS <= x["timestamp"] <= t + FILL_WINDOW_MS for x in tr), t
        buys = [x for x in tr if x["direction"] == "buy"]
        sells = [x for x in tr if x["direction"] == "sell"]
        rows.append(dict(grid_ts=t, skipped=not tr,
                         fill_ts=tr[0]["timestamp"] if tr else np.nan,
                         fill_price=tr[0]["price"] if tr else np.nan,
                         fill_index=tr[0]["index_price"] if tr else np.nan,
                         fill_buy_price=buys[0]["price"] if buys else np.nan,
                         fill_sell_price=sells[0]["price"] if sells else np.nan))
    return pd.DataFrame(rows)


def funding_at(funding, grid_ts):
    """Hourly interest_1h at each grid hour (the record at or just before the hour)."""
    f = pd.DataFrame(funding).sort_values("timestamp")
    pos = np.searchsorted(f.timestamp.values, grid_ts, side="right") - 1
    return np.where(pos >= 0, f.interest_1h.values[np.maximum(pos, 0)], np.nan)


def delivery_at(deliveries, expiry_ms):
    day = utc(expiry_ms).strftime("%Y-%m-%d")
    hit = [d["delivery_price"] for d in deliveries if d["date"] == day]
    return float(hit[0]) if hit else np.nan


def steps_table(inst, fills, funding, t0, expiry_ms):
    """One row per hourly grid point from t0 to expiry with everything the hedger may know
    at that time. The daily and 4-hourly grids are flagged subsets."""
    grid = fills.grid_ts.values
    assert grid[0] == t0 and grid[-1] == expiry_ms
    iv, iv_ts, age, stale = iv_at(inst, grid)
    df = fills.copy()
    df["hour"] = (grid - t0) // HOUR_MS
    df["is_daily"], df["is_4h"] = df.hour % 24 == 0, df.hour % 4 == 0
    df["iv"], df["iv_ts"], df["iv_age_s"], df["stale_iv"] = iv, iv_ts, age, stale
    df["funding_1h"] = funding_at(funding, grid)
    df["tau_years"] = (expiry_ms - grid) / 1000 / (365 * 86_400)
    return df


def bad_share(steps, mask):
    sub = steps[mask]
    return float((sub.stale_iv | sub.skipped).mean())


def contract_row(inst_name, inst, option_type, k, n_sel, t0, expiry_ms, index, index_age, steps):
    """Cohort row for one contract: entry per amendment H, exclusion flags per amendment D."""
    entry = entry_trade(inst, t0)
    last_before = inst[~inst.block & (inst.timestamp <= t0)]
    row = dict(instrument=inst_name, option_type=option_type, strike=k, expiry_ms=expiry_ms,
               t0_ms=t0, t0=utc(t0).isoformat(), expiry=utc(expiry_ms).isoformat(),
               split=split_of(expiry_ms, inst_name), index_t0=index, index_age_s=index_age,
               n_trades_select=n_sel, n_trades_life=int((~inst.block).sum()),
               bad_share_hourly=bad_share(steps, np.ones(len(steps), bool)),
               bad_share_daily=bad_share(steps, steps.is_daily.values),
               stale_share_hourly=float(steps.stale_iv.mean()), skip_share_hourly=float(steps.skipped.mean()),
               iv_zero_rows=int(inst.iv_zero.sum()),
               last_pre_price=np.nan if last_before.empty else float(last_before.iloc[-1].price),
               last_pre_iv=np.nan if last_before.empty else float(last_before.iloc[-1].iv))
    if entry is None:
        row.update(status="excluded", reason="no entry print within 5 min of t0")
        return row
    row.update(entry_ts=int(entry.timestamp), entry_delay_s=(int(entry.timestamp) - t0) / 1000,
               premium_btc=float(entry.price), entry_iv=float(entry.iv), entry_index=float(entry.index_price),
               entry_direction=entry.direction, entry_amount=float(entry.amount),
               size_btc=min(float(entry.amount), SIZE_CAP_BTC))
    if row["bad_share_hourly"] > MAX_BAD_SHARE and row["bad_share_daily"] > MAX_BAD_SHARE:
        row.update(status="excluded", reason="stale or skipped steps above 25 % at both frequencies")
    else:
        row.update(status="ok", reason="")
    return row


def build_expiry(tag, expiry_ms, deliveries, funding):
    """Both contracts of one expiry. Raises if the selected strike is outside the cached
    near set, in which case stage 01 must be rerun with a wider pull (logged)."""
    t0 = expiry_ms - HORIZON_MS
    pre = tape(load(os.path.join(RAW, "opt_pre", f"{tag}.json")))
    full = tape(load(os.path.join(RAW, "opt_full", f"{tag}.json")))
    fills = perp_fills(load(os.path.join(RAW, "perp", f"{tag}.json")))
    rows = []
    if pre.empty or full.empty:
        return [dict(instrument=f"{tag}-{o}", option_type=o, expiry_ms=expiry_ms, t0_ms=t0,
                     split=split_of(expiry_ms, ""), status="excluded", reason="no option prints cached for this expiry")
                for o in ("call", "put")]
    index, index_age = index_at_t0(pre, t0)
    for option_type in ("call", "put"):
        k, n_sel = select_strike(pre, t0, index, option_type)
        if k is None:
            rows.append(dict(instrument=f"{tag}-{option_type}", option_type=option_type, expiry_ms=expiry_ms,
                             t0_ms=t0, split=split_of(expiry_ms, ""), status="excluded",
                             reason="no strike with 20 prints in the selection window"))
            continue
        inst = full[(full.strike == k) & (full.option_type == option_type)]
        if inst.empty:
            raise RuntimeError(f"{tag} {option_type} {k}: not in the cached near set, rerun stage 01 wider")
        name = inst.instrument_name.iloc[0]
        steps = steps_table(inst, fills, funding, t0, expiry_ms)
        row = contract_row(name, inst, option_type, k, n_sel, t0, expiry_ms, index, index_age, steps)
        row["delivery_price"] = delivery_at(deliveries, expiry_ms)
        rows.append(row)
        if row["status"] == "ok":
            steps.to_csv(os.path.join(UNI, "steps", f"{name}.csv"), index=False)
    return rows


def cached_expiries(include_test):
    """(tag, expiry_ms) for every expiry with all three cached files, test years only on
    request. The instrument list gives the exact expiry timestamp for each tag."""
    inst = load(os.path.join(RAW, "instruments.json"))
    stamps = sorted({i["expiration_timestamp"] for i in inst if i["settlement_period"] == "month"})
    out = []
    for e in stamps:
        tag = utc(e).strftime("%Y-%m-%d")
        split = split_of(e, "")
        if split is None or (split == "test" and not include_test):
            continue
        if all(os.path.exists(os.path.join(RAW, d, f"{tag}.json")) for d in ("opt_pre", "opt_full", "perp")):
            out.append((tag, e))
    return out


def check_tape():
    """Test 7. Every cached exploration and validation option file: unique trade ids, prices
    in BTC inside the no-arbitrage cap, timestamps inside the pulled window, positive index, iv inside the
    sanity band after the fallback, block rows flagged, iv == 0 rows counted not dropped."""
    n_zero, n_rows = 0, 0
    for tag, e in cached_expiries(include_test=False):
        raw = load(os.path.join(RAW, "opt_full", f"{tag}.json"))
        df = tape(raw)
        if df.empty:
            continue
        assert df.trade_id.is_unique
        # inverse options are priced in BTC: a call is worth under 1 BTC, a put at most K / S
        cap = np.where(df.option_type == "call", 1.0, df.strike / df.index_price)
        assert ((df.price > 0) & (df.price <= cap * 1.05)).all(), tag
        assert (df.index_price > 0).all() and (df.amount > 0).all(), tag
        lo, hi = min(r["start"] for r in raw), max(r["end"] for r in raw)
        assert df.timestamp.between(lo, hi).all(), tag
        ivs = df.iv.dropna()
        assert ivs.between(*IV_BOUNDS).all(), (tag, ivs.min(), ivs.max())
        raw_block = {t["trade_id"] for r in raw for t in r["trades"] if t.get("block_trade_id")}
        assert df.block.sum() == len(raw_block), tag
        n_zero += int(df.iv_zero.sum())
        n_rows += len(df)
    print(f"  test 7: {n_rows} option prints, {n_zero} with iv == 0 taken from the last valid iv")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-test", action="store_true")
    args = ap.parse_args()
    os.makedirs(os.path.join(UNI, "steps"), exist_ok=True)
    if args.include_test:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=HERE).stdout.strip()
        with open(os.path.join(UNI, "TEST_SPLIT_OPENED.txt"), "a") as f:
            f.write(f"{dt.datetime.now(dt.timezone.utc).isoformat()} commit {sha}\n")
        print("test split opened at commit", sha)
    deliveries = load(os.path.join(RAW, "delivery_prices.json"))
    funding = load(os.path.join(RAW, "funding.json"))
    rows = []
    for tag, e in cached_expiries(args.include_test):
        rows.extend(build_expiry(tag, e, deliveries, funding))
        print(tag, [f"{r['option_type']} {r.get('strike')} {r['status']}" for r in rows[-2:]])
    df = pd.DataFrame(rows)
    df[df.status == "ok"].to_csv(os.path.join(UNI, "cohort.csv"), index=False)
    df[df.status != "ok"].to_csv(os.path.join(UNI, "excluded.csv"), index=False)
    print(df.groupby(["split", "status"]).size())


if __name__ == "__main__":
    main()
