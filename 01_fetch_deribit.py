"""Stage 01: pull the raw Deribit tape needed for the cohort and cache it under data/raw.

Everything here is a public read-only endpoint. Nothing is transformed: the loader in later
stages does the de-duplication, block-trade flagging and unit conversion, so the cache is an
honest copy of what the API returned, with the request parameters and retrieval time stored
next to it.

Shape of the pull, per monthly expiry E (last Friday 08:00 UTC):
  t0 = E - 28 days.
  perp windows   first 50 BTC-PERPETUAL trades in [t + 1 s, t + 5 min] for every hourly grid
                 point t in [t0, E], plus the same window at E for the terminal close.
  option pre     trades in [t0 - 7 d, t0] for every strike within STRIKE_BAND of the index
                 at t0 (the selection window).
  option full    trades in [t0 - 7 d, E] for the N_NEAR strikes either side of the index,
                 calls and puts.
Plus, once: the expired and active instrument lists, delivery prices and funding history.

Run: python 01_fetch_deribit.py            (all expiries, skips anything already cached)
     python 01_fetch_deribit.py --band 0.5 --near 5   (wider option pull, for reruns)
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

HIST = "https://history.deribit.com/api/v2/public/"
MAIN = "https://www.deribit.com/api/v2/public/"
RAW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "raw")

FIRST_EXPIRY = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
LAST_EXPIRY = dt.datetime(2026, 9, 1, tzinfo=dt.timezone.utc)
HORIZON_DAYS = 28          # cohort enters 28 days before expiry
LOOKBACK_DAYS = 7          # selection window before t0
GRID_MINUTES = 60          # hourly grid; the daily grid is a subset
FILL_DELAY_MS = 1000       # first trade after t + 1 s
FILL_WINDOW_MS = 300_000   # ... and within 5 minutes
FILL_COUNT = 50
STRIKE_BAND = 0.30
N_NEAR = 3
WORKERS = 8
PAGE = 1000

SESSION = requests.Session()
SESSION.headers["User-Agent"] = "delta-hedging-costs research fetch"


def ms(t):
    return int(t.timestamp() * 1000)


def utc(ms_):
    return dt.datetime.fromtimestamp(ms_ / 1000, dt.timezone.utc)


def get(host, endpoint, **params):
    """GET with retries. Deribit answers 4xx for bad params, 429/5xx when busy; only the
    latter is worth retrying. Returns the 'result' payload."""
    for attempt in range(8):
        try:
            r = SESSION.get(host + endpoint, params=params, timeout=60)
        except requests.RequestException:
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 200:
            return r.json()["result"]
        if r.status_code < 500 and r.status_code != 429:
            raise RuntimeError(f"{endpoint} {params} -> {r.status_code} {r.text[:200]}")
        time.sleep(2 ** attempt)
    raise RuntimeError(f"gave up on {endpoint} {params}")


def cached(path, build):
    """Return the JSON at path, building and saving it (with a retrieval stamp) if absent."""
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    payload = build()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(payload, f)
    return payload


def stamp(params, result):
    return {"retrieved_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "params": params,
            "result": result}


def trades_between(instrument, start_ms, end_ms):
    """Whole trade history of one instrument between two timestamps, oldest first.
    Pages on the last timestamp seen (not +1) so trades sharing a millisecond are not lost;
    the loader de-duplicates on trade_id."""
    out, cur = [], start_ms
    while True:
        res = get(HIST, "get_last_trades_by_instrument_and_time", instrument_name=instrument,
                  start_timestamp=cur, end_timestamp=end_ms, count=PAGE, include_old="true",
                  sorting="asc")
        page = res["trades"]
        out.extend(page)
        if not page or not res.get("has_more"):
            return out
        if page[-1]["timestamp"] == cur and len(page) == PAGE:
            cur += 1      # a full page inside one millisecond; step past it
        else:
            cur = page[-1]["timestamp"]


def fill_window(t_ms):
    """First FILL_COUNT perp trades after t + 1 s, within the fill window."""
    res = get(HIST, "get_last_trades_by_instrument_and_time", instrument_name="BTC-PERPETUAL",
              start_timestamp=t_ms + FILL_DELAY_MS, end_timestamp=t_ms + FILL_WINDOW_MS,
              count=FILL_COUNT, include_old="true", sorting="asc")
    return {"grid_ts": t_ms, "trades": res["trades"]}


def fetch_instruments():
    def build():
        expired = get(HIST, "get_instruments", currency="BTC", kind="option", expired="true")
        active = get(HIST, "get_instruments", currency="BTC", kind="option", expired="false")
        return stamp({"currency": "BTC", "kind": "option"}, expired + active)
    return cached(os.path.join(RAW, "instruments.json"), build)["result"]


def fetch_delivery_prices():
    def build():
        rows, offset = [], 0
        while True:
            res = get(MAIN, "get_delivery_prices", index_name="btc_usd", offset=offset, count=100)
            rows.extend(res["data"])
            offset += 100
            if offset >= res["records_total"]:
                return stamp({"index_name": "btc_usd"}, rows)
    return cached(os.path.join(RAW, "delivery_prices.json"), build)["result"]


def fetch_funding():
    """Hourly funding records in 7-day chunks from a month before the first t0 to now."""
    def build():
        rows = []
        cur = ms(FIRST_EXPIRY - dt.timedelta(days=HORIZON_DAYS + 7))
        end = ms(dt.datetime.now(dt.timezone.utc))
        step = 7 * 86_400_000
        while cur < end:
            rows.extend(get(MAIN, "get_funding_rate_history", instrument_name="BTC-PERPETUAL",
                            start_timestamp=cur, end_timestamp=min(cur + step, end)))
            cur += step
        return stamp({"instrument_name": "BTC-PERPETUAL"}, rows)
    return cached(os.path.join(RAW, "funding.json"), build)["result"]


def monthly_expiries(instruments):
    stamps = {i["expiration_timestamp"] for i in instruments
              if i["settlement_period"] == "month"
              and ms(FIRST_EXPIRY) <= i["expiration_timestamp"] < ms(LAST_EXPIRY)}
    return sorted(stamps)


def grid(t0_ms, e_ms):
    step = GRID_MINUTES * 60_000
    return list(range(t0_ms, e_ms + 1, step))


def fetch_perp_windows(tag, t0_ms, e_ms):
    path = os.path.join(RAW, "perp", f"{tag}.json")

    def build():
        with ThreadPoolExecutor(WORKERS) as pool:
            windows = list(pool.map(fill_window, grid(t0_ms, e_ms)))
        return stamp({"grid_minutes": GRID_MINUTES, "delay_ms": FILL_DELAY_MS,
                      "window_ms": FILL_WINDOW_MS, "count": FILL_COUNT}, windows)
    return cached(path, build)["result"]


def index_at(windows, t0_ms):
    """Index price carried on the first perp print at or after t0. If t0 itself had no
    print the next grid point is used; stage 02 sees the same cached window and records it."""
    for w in windows:
        if w["grid_ts"] >= t0_ms and w["trades"]:
            return w["trades"][0]["index_price"]
    raise RuntimeError("no perp print at or after t0")


def fetch_options(tag, instruments, e_ms, t0_ms, index, band, n_near):
    """Selection-window trades for the wide band, full history for the near strikes."""
    same_expiry = [i for i in instruments if i["expiration_timestamp"] == e_ms]
    in_band = [i for i in same_expiry if abs(i["strike"] / index - 1) <= band]
    strikes = sorted({i["strike"] for i in same_expiry})
    below = [k for k in strikes if k <= index][-n_near:]
    above = [k for k in strikes if k > index][:n_near]
    near = [i for i in same_expiry if i["strike"] in below + above]
    pre_start, pre_end = t0_ms - LOOKBACK_DAYS * 86_400_000, t0_ms

    def pull(inst, start, end):
        return {"instrument": inst["instrument_name"], "strike": inst["strike"],
                "option_type": inst["option_type"], "start": start, "end": end,
                "trades": trades_between(inst["instrument_name"], start, end)}

    def build_pre():
        with ThreadPoolExecutor(WORKERS) as pool:
            rows = list(pool.map(lambda i: pull(i, pre_start, pre_end), in_band))
        return stamp({"band": band, "index_at_t0": index}, rows)

    def build_full():
        with ThreadPoolExecutor(WORKERS) as pool:
            rows = list(pool.map(lambda i: pull(i, pre_start, e_ms), near))
        return stamp({"n_near": n_near, "index_at_t0": index}, rows)

    cached(os.path.join(RAW, "opt_pre", f"{tag}.json"), build_pre)
    cached(os.path.join(RAW, "opt_full", f"{tag}.json"), build_full)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--band", type=float, default=STRIKE_BAND)
    ap.add_argument("--near", type=int, default=N_NEAR)
    ap.add_argument("--only", help="fetch a single expiry tag, e.g. 2024-03-29")
    args = ap.parse_args()

    t_start = time.time()
    instruments = fetch_instruments()
    print(f"instruments: {len(instruments)}", flush=True)
    print(f"delivery prices: {len(fetch_delivery_prices())}", flush=True)
    print(f"funding rows: {len(fetch_funding())}", flush=True)

    expiries = monthly_expiries(instruments)
    print(f"monthly expiries: {len(expiries)}", flush=True)
    for e_ms in expiries:
        tag = utc(e_ms).strftime("%Y-%m-%d")
        if args.only and tag != args.only:
            continue
        t0_ms = e_ms - HORIZON_DAYS * 86_400_000
        t_exp = time.time()
        windows = fetch_perp_windows(tag, t0_ms, e_ms)
        index = index_at(windows, t0_ms)
        fetch_options(tag, instruments, e_ms, t0_ms, index, args.band, args.near)
        print(f"{tag}: index {index:.0f}, {len(windows)} perp windows, "
              f"{time.time() - t_exp:.0f} s", flush=True)
    print(f"done in {(time.time() - t_start) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    sys.exit(main())
