# Decisions

Dated entries. What was decided, what else was on the table, why. Newest at the bottom.

## 2026-09-03

**Packages.** Installed scipy 1.18.1, matplotlib 3.11.1 and statsmodels 0.15.0 on Python 3.14
(wheels checked first). Did not install pyarrow or aiohttp: CSV and gzip JSON are enough for the
cache sizes here, and the capture loop in the other project only needs `websockets`.

**Hosts.** Trades and instrument lists come from `history.deribit.com`. Delivery prices and
funding history are not served there (HTTP 400 on both, checked today), so those two come
from `www.deribit.com`. Both are public, no key. Measured about 50 ms per trades call and no
throttling at 8 parallel requests, so the fetch uses a pool of 8 with backoff on any non-200.

**Monthly expiry.** An expiry counts as monthly when the instrument list marks it
`settlement_period == "month"`. That set includes the quarterlies, which are also last-Friday
08:00 UTC expiries, so they stay in. 81 such expiry timestamps between Jan 2020 and Aug 2026.

**Contract sizes.** Option `amount` is in BTC (one contract is one BTC of underlying). One
perpetual contract is $10 of notional. The hedge is rounded to a whole number of perp
contracts; the rounding residual is part of the discretisation error, not a separate term.

**Position size.** The entry trade's `amount`, capped at 1 BTC (prompt, amendment H).

**Fees.** Taken from Deribit's published schedule as retrieved today (quoted in `results.md`
with the date), charged in BTC as the exchange does. Options: taker rate on the underlying with
the cap as a fraction of the premium. Perpetual: taker rate on notional. Fees are one ledger
field; the 0 / 5 / 10 bp slippage scenarios are a separate field applied one way on perp
notional, so they add to the fee and never replace it.

**Funding.** Hourly rate `interest_1h` from `get_funding_rate_history` applied to the open
perp position at each hour boundary, paid in BTC on the BTC value of the position
(notional / index), sign per Deribit's convention (longs pay when positive). Base case on.

**Daily settlement.** Deribit crystallises perp P&L at 08:00 UTC each day. For a lot held
across a settlement the BTC P&L telescopes: (1/S_entry - 1/S_settle) + (1/S_settle - 1/S_exit)
is the same total. With r = 0 and no margin interest the timing does not change the terminal
BTC number, so the ledger keeps lots open and records the telescoped total. Stated here so the
"daily settlement in the base case" line in the prereg is not read as a missing feature.

**Terminal close.** At expiry the option settles in BTC at the delivery price. The perp
hedge is closed at the first BTC-PERPETUAL trade after expiry + 1 s within 5 min (a real
fill, taker fee charged). If no trade prints in that window the close is at the delivery
price and the contract is flagged.

**Perp fill rule and fetch shape.** The prereg fill is the first perp trade after t + 1 s. The
fetch pulls, for every hourly grid point from t0 to expiry, the first 50 trades in
[t + 1 s, t + 5 min]. Fifty is enough to also find the first trade whose `direction` matches
our side for the ablation. The perp tape as a whole is far too large to cache.

**Option fetch shape.** For each expiry: every strike within 30 % of the index at t0 gets its
trades over the 7 days before t0 (the selection window). The three strikes either side of the
index, calls and puts, get their full history from t0 - 7 d to expiry. Stage 02 checks that
the selected contract is inside that set and refuses to proceed if not, in which case the
fetch is rerun with a wider band and that is logged.

**Dedup and block trades.** Trades are de-duplicated on `trade_id`. Rows carrying
`block_trade_id` are kept in the cache but never used as fills or as iv observations.

**iv units.** Deribit's `iv` field is in percent; divided by 100 at load.

**GBM control.** 10,000 paths per contract, common random numbers across hedge methods and
cost scenarios, seed 20260902 + 100 + cohort index. Its Monte Carlo standard error goes into
the P1 interval in quadrature.

**P2 outcome (amendment I).** Primary paired outcome per contract is
log(e_HW^2 + eps) - log(e_BS^2 + eps) with eps = 1e-4 in premium-squared units (terminal error
is measured as a fraction of premium, so eps is far below any real error). RMS ratio and the
signed mean difference are reported next to it.

**Entry rule (amendment H).** Selection at t0 uses only data timestamped at or before t0.
Entry is the first trade in the chosen contract after t0 + 1 s and within 5 min; its
`direction` is the taker side we get; premium and entry iv come from that same print;
size is its `amount` capped at 1 BTC. No trade in 5 min: contract excluded and tabulated.
Sensitivity: last trade before t0, labelled non-executable.
