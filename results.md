# Results: discrete delta hedging under costs and misspecification

Reference build of prereg_A4.md v2 (amendments A to I). Everything below is what the code
produced on 3 September 2026. No number was tuned, no window was chosen after seeing
output, and the CV placeholders were not targets. Where a result contradicts a pre-stated
expectation the contradiction is written here and in CV_UPDATE.md.

Status in one line: the simulation leg (H1 to H4, H1b) is complete; the empirical leg
stopped at kill criterion 1 before any hedging P&L was computed on the tape. There is no
code freeze commit and the test split (2025 to Aug 2026) has never been opened
(data/universe/TEST_SPLIT_OPENED.txt does not exist). Last commit at the time of writing:
6a8f186.

## 1. Claim card

| Hypothesis | Pre-stated pass | Result | Verdict |
|---|---|---|---|
| H1 Derman-Kamal, std/premium = sqrt(pi / 4N) | within 10 % at N = 21, 84, 252 | -4.0 %, -1.5 %, -1.1 % (r = 0, 200,000 paths) | pass |
| H1b realised-vol hedger at N = 21 | factor in [0.6, 0.8] | 0.50 (priced and hedged at realised vol), 0.95 (hedge vol only) | expectation missed on both sides, mechanism confirmed |
| H2 Leland drag and interior N* | drag slope 0.5 in N; N* visible for k >= 5 bp | slope 0.519; N* = 224, 112, 56 at 5, 10, 20 bp; grid edge at 0 and 2.5 bp | pass |
| H3 Whalley-Wilmott band, daily | within 2 MC se of fixed interval for k <= 10 bp | drag -21 to -28 %, dispersion +9 to +19 %, trades 28 to 21 | fail |
| H3 band, hourly | drag reduction >= 20 % at equal dispersion | 37 to 38 % at matched dispersion (65 to 72 % raw) | pass |
| H4 Hull-White delta under Heston | std reduction 5 to 20 %; fail if worse than BS | 2.9 % daily, 4.8 % hourly (equity set); 0.1 %, 0.4 % (BTC set) | not failed, below the stated range |
| H4 under Merton | < 5 % | 1.1 %, 1.0 % (equity set); under 0.1 % (BTC set) | pass |
| P1 real vs matched GBM control | log ratio in [0.4, 1.0], interval excluding 0 | not computed | kill criterion 1 |
| P2 BS vs Hull-White delta on the tape | one interval per grid, Holm over the two | not computed | kill criterion 1 |

Every simulation cell carries a batch Monte Carlo standard error (05_sim_laws.py, batch_se,
four batches of 25,000 or 50,000 paths). Paths: 200,000 for H1 at r = 0, 100,000 everywhere
else. Seeds 20260902 + model index, chunked as described in DECISIONS.md.

## 2. Simulation laws (GBM, ATM call, T = 28 / 365)

### H1, Derman and Kamal (outputs/h1_dk_law.csv, h1_dk_law.png)

| r | N | ratio | se | law | deviation |
|---|---|---|---|---|---|
| 0 | 21 | 0.1856 | 0.0004 | 0.1934 | -4.0 % |
| 0 | 84 | 0.0953 | 0.0002 | 0.0967 | -1.5 % |
| 0 | 252 | 0.0552 | 0.0001 | 0.0558 | -1.1 % |
| 0 | 28 | 0.1617 | 0.0003 | 0.1675 | -3.4 % |
| 0 | 168 | 0.0673 | 0.0002 | 0.0684 | -1.6 % |
| 0 | 672 | 0.0339 | 0.0001 | 0.0342 | -0.7 % |
| 0.05 | 21 | 0.1808 | 0.0005 | 0.1934 | -6.5 % |
| 0.05 | 84 | 0.0925 | 0.0003 | 0.0967 | -4.3 % |
| 0.05 | 252 | 0.0538 | 0.0002 | 0.0558 | -3.6 % |

The measured ratio sits a few per cent under the law at every N and the gap closes as N
grows, which is the sign and order of the next term in the expansion (the law is the leading
term in 1 / sqrt N). The r = 5 % rows are an ablation, not a second test; pass or fail is
judged at r = 0, as pre-stated. The 28 / 168 / 672 rows are the empirical daily, 4-hourly and
hourly grids over 28 days, run so the simulation and the tape share one axis.

### H1b, hedging at the window's own realised vol (outputs/h1b_realised_vol.csv)

| variant | N | ratio | se | factor vs true vol |
|---|---|---|---|---|
| true vol | 21 | 0.1856 | 0.0004 | 1.00 |
| A: priced and hedged at in-sample realised vol | 21 | 0.0935 | 0.0002 | 0.50 |
| B: true-vol premium, realised-vol hedge | 21 | 0.1765 | 0.0003 | 0.95 |

The prereg expected [0.6, 0.8] from the SPY spike's 0.69. Variant A, the reading the
addendum meant, gives 0.50: knowing the window's variance removes the gamma-times-variance
term almost completely and half the Derman-Kamal dispersion is what is left. Variant B shows
the hedge vol on its own does almost nothing; the premium is where the information enters.
The SPY 0.69 lies between the two, consistent with a partly known realised vol. Reported as an
estimation artefact with the factor as measured, which is the pre-stated interpretation for a
factor well below 1.

### H2, cost drag and the interior optimum (outputs/h2_cost_grid.csv, h2_summary.csv, h2_vs_daily.csv, h2_cost_grid.png)

Grid: N in {7, 14, 28, 56, 112, 224, 448, 672}, k in {0, 2.5, 5, 10, 20} bp per unit of value
traded, charged on the opening trade, every rebalance and the terminal close. Drag is the
mean cost over the premium; dispersion is std(P&L) / premium; total is their unweighted sum.

Log-log slope of drag against N, pooled over k: 0.519 (Leland: 0.5, the extra comes from
the opening and closing trades, which do not scale with N).

| k (bp) | N* | interior | total at N = 28 (daily) | total at N* | saving vs daily |
|---|---|---|---|---|---|
| 0 | 672 | no (grid edge) | 0.1611 | 0.0339 | 79 % |
| 2.5 | 672 | no (grid edge) | 0.1727 | 0.0750 | 57 % |
| 5 | 224 | yes | 0.1845 | 0.1095 | 41 % |
| 10 | 112 | yes | 0.2081 | 0.1601 | 23 % |
| 20 | 56 | yes | 0.2561 | 0.2369 | 7.5 % |

N* halves each time k doubles, as k sqrt N against 1 / sqrt N predicts. At 0 and 2.5 bp the
best point is the hourly edge of the grid, so no optimum is visible there, which is what H2
pre-stated for k below 5 bp. The "about 35 % lower than daily" CV placeholder is not one
number: it is 41 % at 5 bp, 23 % at 10 bp and 7.5 % at 20 bp.

### H3, Whalley-Wilmott band (outputs/h3_band.csv, h3_matched.csv, h3_band.png)

Band half-width per Whalley and Wilmott with risk aversion gamma = 1, trade to the band
edge. "At equal dispersion" is read off the H2 surface: the fixed-interval N at which the
fixed hedge has the band's dispersion (log-log interpolation in N, same k), and drag compared
there.

| grid | k (bp) | trades fixed | trades band | drag fixed | drag band | raw reduction | dispersion ratio | matched reduction |
|---|---|---|---|---|---|---|---|---|
| daily | 2.5 | 28.0 | 20.8 | 0.0111 | 0.0088 | 21 % | 1.09 | 16 % |
| daily | 5 | 28.0 | 19.4 | 0.0223 | 0.0169 | 24 % | 1.13 | 18 % |
| daily | 10 | 28.0 | 17.9 | 0.0446 | 0.0322 | 28 % | 1.19 | 19 % |
| hourly | 2.5 | 668 | 202 | 0.0382 | 0.0136 | 65 % | 1.80 | 38 % |
| hourly | 5 | 668 | 175 | 0.0765 | 0.0242 | 68 % | 1.78 | 38 % |
| hourly | 10 | 668 | 152 | 0.1529 | 0.0434 | 72 % | 1.47 | 37 % |

Daily fails the pre-stated "inactive within 2 se": every difference is dozens of standard
errors (drag se about 1e-5, dispersion se about 5e-4). At S = 100, sigma = 0.55, four weeks
out, the band half-width is about 0.03 in delta against a typical daily delta move of about
0.07, so it absorbs roughly a third of daily rebalances. The expectation was wrong about the
band's scale relative to daily moves, not about any sign. Hourly passes: 37 to 38 % less
drag at the same dispersion, against the 20 % bar. On total cost the band beats the
fixed-interval hedge at every cell, by 1 to 3 % daily and 10 to 16 % hourly.

## 3. Misspecification, H4 (outputs/h4_misspec.csv, h4_misspec.png)

Hull-White minimum-variance delta, coefficients fitted by OLS on a separate 10,000-path
batch and frozen; the hedger marks with Black-Scholes at the instantaneous vol under Heston
and at the total vol under Merton (DECISIONS.md, stage 04).

| model | parameter set | grid | std BS | std MV | std reduction | se | variance-based reduction |
|---|---|---|---|---|---|---|---|
| Heston | equity (rho -0.7, xi 0.4) | daily | 0.2081 | 0.2020 | 2.9 % | 0.1 % | 5.8 % |
| Heston | equity | hourly | 0.1353 | 0.1288 | 4.8 % | 0.2 % | 9.4 % |
| Heston | BTC-like (rho -0.2, xi 1.2) | daily | 0.2338 | 0.2334 | 0.1 % | 0.0 % | 0.3 % |
| Heston | BTC-like | hourly | 0.1711 | 0.1704 | 0.4 % | 0.0 % | 0.8 % |
| Merton | equity (lambda 0.5, mu_J -0.05, sigma_J 0.10) | daily | 0.3819 | 0.3775 | 1.1 % | 0.1 % | 2.3 % |
| Merton | equity | hourly | 0.3474 | 0.3438 | 1.0 % | 0.1 % | 2.1 % |
| Merton | BTC-like (lambda 4, mu_J 0, sigma_J 0.08) | daily | 0.2046 | 0.2046 | 0.0 % | 0.0 % | 0.1 % |
| Merton | BTC-like | hourly | 0.1351 | 0.1349 | 0.1 % | 0.0 % | 0.2 % |

The fail condition (delta MV worse than BS under stochastic vol) does not fire anywhere.
The 5 to 20 % expectation was written in std units and the equity Heston gain is below it
on std; on the variance measure Hull and White report it is inside. Recorded as a miss on
the stated unit. With rho = -0.2 there is little leverage effect for the correction to pick
up, and under jumps no delta helps, both as pre-stated. The BTC-like parameter sets are
round-number defaults, not calibrations.

## 4. Deribit panel: kill criterion 1

### 4.1 Universe (02_universe.py, data/universe/cohort.csv, excluded.csv)

Monthly expiries 2020 to 2024 with all three cache files: 61 expiry tags, of which
2023-10-26 is a listing anomaly with no prints (DECISIONS.md). Selection per amendment B
at t0 = 08:00 UTC 28 days before expiry using only prints at or before t0. 122 selected
contracts (a call and a put per expiry).

| status | contracts |
|---|---|
| ok (entry within 5 min, stale-or-skipped share <= 25 % at one of the two grids) | 2 |
| excluded: no executable print within 5 min of t0 | 83 |
| excluded: stale or skipped steps above 25 % at both grids | 35 |
| excluded: no option prints cached for the expiry (2023-10-26) | 2 |

Survivors: BTC-29JAN21-30000-P (exploration) and BTC-28JUL23-31000-C (validation), two
expiry clusters. The prereg requires 30 before the test split may be opened.

Readings of the exclusion rule (DECISIONS.md, stage 02 review): per grid with a drop only
when both fail gives 2 survivors; hourly only gives 1; daily only gives 7. The kill does
not depend on the reading.

### 4.2 Why it fired (outputs/universe_feasibility.csv, feasibility_grid.csv)

Over the 120 contracts with prints, the first executable print after t0 comes at median
9.8 minutes (quartiles 3.6 and 31.1) against a 5 minute entry window. On the daily grid the
median share of steps whose last trade iv is older than 1 hour is 0.55: the nearest-the-money
contract had not printed in the hour before 08:00 UTC on most days. Both are properties of
the tape, not of the code.

Survivor counts under other rules (daily grid, threshold on stale-or-skipped share). This is
a diagnostic for the decision, not an analysis; no rule was chosen from it.

| entry window | iv age | threshold | contracts | clusters | exploration | validation |
|---|---|---|---|---|---|---|
| 5 min | 1 h | 25 % | 1 | 1 | 0 | 1 |
| 5 min | 4 h | 25 % | 13 | 12 | 7 | 5 |
| 15 min | 4 h | 25 % | 24 | 21 | 11 | 10 |
| 15 min | 4 h | 50 % | 54 | 41 | 22 | 19 |
| 30 min | 4 h | 25 % | 36 | 31 | 16 | 15 |
| 30 min | 24 h | 25 % | 82 | 52 | 30 | 22 |
| 60 min | 4 h | 25 % | 42 | 36 | 19 | 17 |
| 60 min | 4 h | 50 % | 82 | 53 | 31 | 22 |

The full 24-cell grid is in outputs/feasibility_grid.csv.

### 4.3 Cache audit (outputs/cache_audit_entry.csv, cache_audit_perp.csv)

An independent review of the kill asked whether the stage 01 cache could be missing prints
around t0. Eight excluded contracts, four per split drawn with a fixed seed, were re-pulled
from the same public endpoint over [t0 - 1 h, t0 + 1 h]: identical trade-id sets in every
case, and the first executable print after t0 at the same second. Eight perp fill windows
returned the same first trade id fresh and cached. Two boundary corrections from the same
review (a step with no earlier iv now counts as stale; a print at exactly t0 + 1 s is no
longer "after") changed no contract's status.

### 4.4 What was not computed

No hedging loop was run on the tape, so there is no cohort terminal P&L table, no matched
GBM control, no P1 or P2, no decomposition into gamma-vs-realised-variance, vega and cost
drag, no leakage table, and no ablations. The ledger (06_ledger.py) and the inference helpers
(07_stats.py) exist and pass their tests, so the loop can be written the day the cohort
question is settled. Tests 1 to 9 pass (python tests.py).

## 5. Decomposition

Not built; see 4.4.

## 6. What would change my mind

On the simulation leg: an H1 deviation above 10 % at any N with 100,000 paths, a monotone
total cost in N at k >= 5 bp, or a Hull-White delta worse than Black-Scholes under Heston.
None occurred. The daily H3 fail is a fact about the band's scale at gamma = 1 and would be
reversed by a larger risk aversion; the prereg fixed gamma = 1 before running, so it stands
as a fail.

On the empirical leg the kill is a feasibility result: the pre-registered execution protocol
(first print within 5 minutes of 08:00 UTC, trade iv no older than 1 hour on an hourly grid)
cannot be run on the public monthly BTC tape at 30 clusters. It says nothing about P1 itself.
The options on the table, none of them taken here: report the pre-registered study as failed
and stop; or log one prospective amendment (for example a 30 minute entry window with a
4 hour iv age on the daily grid, which the grid above puts at 31 clusters) as a post-kill
feasibility amendment, with the original reported as failed and the amended analysis
labelled exploratory or run on an untouched future sample.

## 7. Change-log

All entries are dated in DECISIONS.md. In order: amendments H (entry rule) and I (P2
outcome) adopted from the build prompt before any tape was read; stage 04 simulation
conventions before any simulation figure; stage 05 reading of "total" and the two H1b
variants; stage 02 universe conventions (index at t0, strike ties, block trades, iv == 0
fallback, per-grid exclusion, test split guard, 2023-10-26); kill criterion 1; post-kill
review (cache audit, two boundary corrections, alternative readings of the exclusion rule,
feasibility diagnostic promoted to a script). No pre-registered rule was changed after data
was seen.

## Reproduction

    python run_all.py --stage fetch          # about 40 s per expiry, public endpoints, no key
    python run_all.py --stage universe       # a few minutes on the cache
    python run_all.py --stage tests          # tests 1 to 9 plus the helper checks
    python run_all.py --stage laws           # H1 to H4 and H1b, the long stage
    python run_all.py --stage feasibility    # the survivor grid above

Python 3.14 with the versions in requirements.txt. Raw cache layout: data/raw/instruments.json,
delivery_prices.json, funding.json, opt_pre/<expiry>.json, opt_full/<expiry>.json,
perp/<expiry>.json, each wrapped with retrieval time and request parameters. The raw tape is
not committed (.gitignore) and must not be redistributed (Deribit API terms, retrieved
2026-09-03, data/raw/docs).
