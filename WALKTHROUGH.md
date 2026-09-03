# Walkthrough: rebuilding the pipeline

Order to write the stages in, what to understand before each, what goes in and out, and
the check that says the stage works. Written so the pipeline can be rebuilt without reading
this code.

## 0. Ground rules that shape every stage

Pre-registration first (prereg_A4.md v2), data second. Decision-time only: nothing a hedger
could not have seen at the grid time may touch the hedge. Everything in BTC (amendment A).
Log decisions, surprises and bugs as they happen, not at the end. Fixed seeds. Plain
scripts, constants at the top, a dataclass at most.

## 1. Pricer (03_pricer.py)

Understand: Black-Scholes price, delta, gamma, vega and put-call parity (Hull, Options,
Futures and Other Derivatives, ch. 15); the Hull-White minimum-variance delta as
delta_BS + vega / (S sqrt T) (a + b delta + c delta^2) (Hull and White, "Optimal delta
hedging for options", J. Banking and Finance 2017); the Whalley-Wilmott band half-width
(3 k S gamma^2 e^{-rT} / (2 risk_aversion))^{1/3} (Whalley and Wilmott, Mathematical
Finance 1997).

In: S, K, T, sigma, r. Out: prices and Greeks vectorised over paths. Floor sigma sqrt T at
1e-12 so a zero-variance step gives a 0 / 1 delta rather than NaN.

Check: tests 1 (parity to 1e-10) and 2 (delta equals a central finite difference).

## 2. Simulation engine (04_simulate.py)

Understand: exact log-Euler for GBM; Merton as GBM plus a compensated compound Poisson in
log space (Merton, J. Financial Economics 1976); Heston by full-truncation Euler on an
hourly grid (Lord, Koekkoek and van Dijk, Quantitative Finance 2010), sampled onto the
hedge grid; Leland's adjusted vol with the round-trip cost 2k (Leland, J. Finance 1985).

The hedging loop is one `for` over rehedge times, vectorised across paths: mark, compute
the target delta (BS, Hull-White, or band-adjusted), trade the difference, charge k times
the value traded, roll the bank. Terminal P&L over premium is the output; drag is its mean
under costs minus its mean at k = 0 on the same paths (common random numbers).

In: model parameters, N, k, hedge choice. Out: terminal P&L per path.

Check: tests 3 (std scales as 1 / sqrt N), 4 (measured rebalance cost matches Leland's
premium uplift), 5 (a forward hedged one for one has zero P&L), 6 (a zero band equals the
fixed-interval hedge exactly).

## 3. Simulation laws (05_sim_laws.py)

Understand: batch standard errors (split paths into batches, se of the batch means);
why "total" is drag plus dispersion; why the band's drag must be compared at equal
dispersion (read N_equiv off the H2 surface); why the Hull-White coefficients are fitted on
separate paths.

In: nothing but seeds. Out: outputs/h1_dk_law.csv, h1b_realised_vol.csv, h2_cost_grid.csv,
h2_summary.csv, h3_band.csv, h3_matched.csv, h4_misspec.csv and a PNG for each hypothesis.

Check: every cell has an se; H1 deviations under 10 %; rerunning gives identical numbers.

## 4. Fetch (01_fetch_deribit.py)

Understand: Deribit's public history host for trades and instrument lists, the main host
for delivery prices and funding; get_last_trades_by_instrument_and_time pagination by
timestamp with count 1000; inverse contract conventions (data/raw/docs); the API terms on
redistribution. Cache everything raw with retrieval time and parameters. No key.

In: expiry list from the instrument file. Out: data/raw/opt_pre (7 days before t0, strikes
within 30 % of the index), opt_full (t0 - 7 d to expiry for the near strikes), perp (first
50 trades in [t + 1 s, t + 5 min] at every hourly grid point).

Check: a fresh pull of a window matches the cache trade for trade (the one-off audit behind
outputs/cache_audit_entry.csv; repeat it the same way after any refetch). Test 7 bounds on
the tape.

## 5. Universe (02_universe.py)

Understand: amendment B (t0, strike selection on prints at or before t0), D (iv at t is the
last trade iv at or before t, stale over 1 hour; fill is the first perp print after t + 1 s
within 5 min, skipped otherwise; exclusion above 25 % stale or skipped), H (entry is the
first print after t0 + 1 s within 5 min, its direction, premium, iv and size capped at
1 BTC). Trades de-duplicated on trade_id; block trades never fills or iv observations;
iv == 0 rows kept with the last valid iv and its age.

In: the cache. Out: data/universe/cohort.csv (one row per selected contract), excluded.csv,
steps/<instrument>.csv (one row per hourly grid point with everything the hedger may know).

Check: test 7; the survivorship table; the kill criteria (E). Never run with
--include-test until the freeze commit exists.

## 6. Ledger (06_ledger.py)

Understand: inverse perp P&L = contracts x 10 x (1 / S_in - 1 / S_out) BTC; option premium
and settlement in BTC (call max(S - K, 0) / S, put max(K - S, 0) / S, which can exceed 1
BTC); fees on the underlying with premium caps; funding as an hourly rate on the BTC value
of the position; why daily settlement telescopes.

In: fills and rates from the steps table. Out: a Ledger with cash, fees, funding, slippage
and perp P&L kept separately so they reconcile.

Check: test 8 (Deribit's worked examples to 1e-8 BTC), test 9 (zero-fee forward hedged
one for one nets to zero over 500 random marks).

## 7. Inference helpers (07_stats.py)

Understand: the moving-block bootstrap over clusters in time order with circular wrapping
(Kunsch, Annals of Statistics 1989); percentile intervals; the wild cluster bootstrap for
few clusters (Cameron, Gelbach and Miller, Review of Economics and Statistics 2008); Holm
(1979) and Benjamini-Hochberg (1995); the Kelly fraction as the root of E[R / (1 + f R)].

Check: hand-written versions against statsmodels multipletests and numpy.percentile on
inputs with ties, block edges at n = 5 and n = 1, Kelly against a numerical maximiser.

## 8. Cohort hedge, P1 and P2 (not built)

Would follow the same loop as stage 2 but driven by the steps table: option marked at the
decision-time iv, hedge in whole perp contracts at the recorded fill, fees, funding and
slippage through the ledger, terminal settlement at the delivery price, one matched GBM
control per contract with the same grid and skips. P1 and P2 per amendments B and I with
the stage 7 helpers. Not written because kill criterion 1 fired at stage 5.

## 9. Feasibility (08_feasibility.py)

Rebuilds outputs/universe_feasibility.csv and feasibility_grid.csv from the cache. A
diagnostic for the decision after the kill; it chooses nothing.

## Runtime

Fetch: about 40 seconds per expiry over the public endpoints, 61 expiries, 1.1 GB raw.
Universe: a few minutes on the cache. Simulation laws: the long stage, tens of minutes for
the full H1 to H4 grid at 100,000 to 200,000 paths; not timed precisely. Tests: under a
minute. Feasibility: under a minute.
