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

## 2026-09-03, simulation leg conventions (stage 04, before any simulation figure is produced)

**Horizon and grids.** Simulated options live T = 28/365, the same 4-week horizon as the
empirical cohort, so simulated and empirical hedging errors are on one footing. H1 uses the
pre-registered N in {21, 84, 252} and, alongside, the empirical grid N in {28, 168, 672}
(daily, 4-hourly, hourly over 28 days). Heston runs on an hourly fine grid and is sampled
onto the hedge grid, so its hedge grids must divide 672; GBM and Merton are exact on any grid.

**What the simulated hedger knows.** Under GBM the hedger marks with the true sigma. Under
Heston it marks with Black-Scholes at the instantaneous sqrt(v_t), which is the closest
analogue to "rehedge at today's implied vol" without writing a Heston pricer. Under Merton
it marks at the total vol sqrt(sigma^2 + lambda (mu_J^2 + sigma_J^2)). Both are stated as
choices, not as the model's own delta; H4 is about how far the BS and MV deltas get under
misspecification, so the hedger should not be handed the true model.

**Costs in simulation.** Proportional, k per unit of value traded, charged on the opening
trade, on every rebalance and on the terminal close. Leland's adjustment is written with a
round-trip cost, so sigma_hat uses 2k. Test 4 compares his premium uplift with the rebalance
cost only: the opening and closing trades are outside his expansion, and including them
overstates the cost by roughly 2 k S delta_0, which is what the first run of the test showed.

**delta_MV in simulation.** Fitted by OLS on a separate batch of paths (seed offset 10 from
the model's base seed), never on the paths it is then evaluated on.

**Fee tier.** The Standard Deribit tier is charged throughout the empirical ledger (see
data/raw/docs/deribit_fees_2026-09-03.txt). No VIP or maker rebate is assumed anywhere.

## Stage 05, simulation laws (2026-09-03)

**"Total" in H2 is drag plus dispersion, unweighted.** The prereg says the interior N*
is where drag plus dispersion is smallest; I take that literally (both over the premium,
summed with weight one each). A risk-averse weighting would move N* but not the
monotone-or-not question, which is what H2 tests.

**H1b has two variants, A is the one the prereg meant.** Variant A prices and hedges the
option at the path's own realised vol (both premium and delta from the in-sample sigma);
variant B keeps the true-vol premium and swaps only the hedge vol. The 0.6 to 0.8 window in
the prereg came from the SPY spike, which repriced at realised vol, so A is the primary
reading and B is reported beside it as the decomposition.

**H1 is also run at r = 5 %.** Derman and Kamal's law is stated for r = 0; the r = 5 %
row is an ablation to show how far the bias moves when the drift is not zero, not a second
test of the hypothesis. Pass or fail is judged on the r = 0 rows.

**Seeds.** Path batches are drawn in chunks of 50,000 and the chunk index is part of the
seed (base seed 20260902 + model index, then the chunk), so a rerun with a different
chunk size would change the numbers; CHUNK is therefore a constant in the file, not a
command-line option. The delta_MV fit uses its own 10,000 paths at seed offset 10.

**Merton delta_MV.** Fitted on constant-vol jump paths exactly as under Heston (OLS of
the option price change on the stock change, conditional on S and tau bins). The
correction has no vol-of-vol to pick up there, so a near-zero gain is the expected
answer, and H4 states it as the Merton expectation.

**H3 "at equal dispersion".** The band changes both the number of trades and the
dispersion, so its drag is not directly comparable with the fixed-interval hedge at the
same nominal frequency. I interpolate the H2 surface (log-log in N, same k) to the N at
which the fixed-interval hedge has the band's dispersion and compare drags there. Written
to outputs/h3_matched.csv beside the raw comparison. The pass or fail for the hourly leg
uses the matched figure; the daily leg is judged on the raw 2 se test the prereg wrote.

**P1 headline frequency.** The empirical P1 will be reported at the daily grid as the
headline, with the hourly grid beside it; both are in the prereg, neither is chosen
after the fact. Test 7 and the exclusion tables are evaluated at both.
