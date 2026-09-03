# Ledger map

Where in this repository each question of ledger_A4.md is answered. No answers here.
"Not built" means the empirical leg stopped at kill criterion 1 before that piece existed;
the file named is where it would live. Derivation questions are on paper, not in the repo.

| Q | Where the answer lives |
|---|---|
| 1 | On paper, not in the repo. The measured side: outputs/h1_dk_law.csv, 05_sim_laws.py h1_derman_kamal. |
| 2 | outputs/h1_dk_law.csv rows N = 21, 84 (r = 0); results.md section 2. |
| 3 | On paper, not in the repo. Drag slope: outputs/h2_summary.csv drag_slope_vs_N; 04_simulate.py leland_vol. |
| 4 | On paper, not in the repo. Where it binds: outputs/h3_band.csv trades columns; 03_pricer.py ww_halfwidth. |
| 5 | 04_simulate.py hedge_paths with N = 1 against N = 28 (not tabulated; one call). |
| 6 | Not built (kill criterion 1). Would be 09_cohort_hedge.py with a residual term; ledger fields in 06_ledger.py Ledger. |
| 7 | 06_ledger.py perp_pnl_btc, settlement_btc, docstring; test 9 check_forward_zero; DECISIONS.md "Contract sizes", "Daily settlement". |
| 8 | prereg_A4.md amendment E power note; 07_stats.py block_bootstrap, wild_cluster_interval; results.md 4.1 for the cluster count that made the question moot. |
| 9 | 03_pricer.py hw_delta; 05_sim_laws.py fit_coef; outputs/h4_misspec.csv; DECISIONS.md "delta_MV in simulation". |
| 10 | 02_universe.py tape (iv == 0 fallback, iv_zero flag); test 7 check_tape count; DECISIONS.md "iv == 0 rows". |
| 11 | 02_universe.py iv_at, steps_table stale_iv column; data/universe/steps/*.csv; outputs/universe_feasibility.csv stale columns; results.md 4.2. |
| 12 | 06_ledger.py accrue_funding, funding_rate_8h; data/raw/funding.json. Magnitude relative to drag: not built. |
| 13 | outputs/h4_misspec.csv; results.md section 3; DECISIONS.md "Merton delta_MV". |
| 14 | outputs/h1b_realised_vol.csv (variants A and B); SURPRISES.md first entry; Deribit side not built. |
| 15 | prereg_A4.md change-log (SPY/VIX route dropped); no code. |
| 16 | prereg_A4.md H6 and amendment B (H6 became descriptive); not built on the tape. |
| 17 | DECISIONS.md "Fees", "Fee tier"; data/raw/docs/deribit_fees_2026-09-03.txt; 06_ledger.py fee constants. |
| 18 | git log (first commit is the pricer and tests 1, 2, 5); BUGS.md first entry. |
| 19 | BUGS.md. |
| 20 | SURPRISES.md (band active daily; H1b 0.50); DECISIONS.md "Kill criterion 1 fired" and the cache audit. |
| 21 | DECISIONS.md, dated entries; results.md section 7. |
| 22 | prereg_A4.md amendment E; DECISIONS.md "Kill criterion 1 fired"; results.md section 4; outputs/feasibility_grid.csv. |
| 23 | DECISIONS.md "Hosts", "Option fetch shape", "Perp fill rule"; 01_fetch_deribit.py. |
| 24 | On paper, not in the repo. |
| 25 | On paper, not in the repo. Implementation assumption: 03_pricer.py hw_delta docstring, 05_sim_laws.py fit_coef. |
| 26 | Not built (kill criterion 1). |
| 27 | Not run. 04_simulate.py has no mean-reverting model; H1b tests the estimator, not the returns. |
| 28 | 06_ledger.py perp_pnl_btc (inverse identity, no separate convexity term); DECISIONS.md "Contract sizes" (whole-contract rounding); test 9. |
| 29 | On paper, not in the repo. Band constant: 03_pricer.py ww_halfwidth. |
| 30 | 02_universe.py tape (rows kept, iv from last valid print, age recorded); iv_at. |
| 31 | 02_universe.py perp_fills skipped flag; steps tables. Gamma bleed inside skips: not built. |
| 32 | Not run; hedge_paths accepts any K, the H4 grid is ATM only. |
| 33 | Not run; 04_simulate.py charges proportional cost only. |
| 34 | Not built. |
| 35 | 04_simulate.py merton_paths. |
| 36 | 02_universe.py select_strike (the rule is 20 prints in 7 days, amendment B, not 100); data/universe/cohort.csv n_trades_select. |
| 37 | On paper. Inputs from outputs/h2_cost_grid.csv (N = 28, k = 5). |
| 38 | DECISIONS.md "Perp fill rule and fetch shape", "Entry rule (amendment H)"; 02_universe.py entry_trade, perp_fills. |
| 39 | DECISIONS.md "Daily settlement", "Fees"; 06_ledger.py module docstring; prereg_A4.md amendment A. |
| 40 | prereg_A4.md amendment E power note; 07_stats.py percentile_interval. |

Open questions listed at the end of the ledger (1 to 10): 1 and 3 not built; 2 not run;
4 answered in 02_universe.py tape; 5 in 06_ledger.py; 6 to 10 in prereg_A4.md F.1 to F.5,
with the implementations in 04_simulate.py, 05_sim_laws.py fit_coef, 03_pricer.py
ww_halfwidth, 02_universe.py steps_table, 07_stats.py.
