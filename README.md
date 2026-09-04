# delta-hedging-costs

Pre-registered simulation and empirical study of discrete delta hedging under proportional transaction costs and model misspecification (Black–Scholes, Leland drag, Whalley–Wilmott no-trade bands, Hull–White minimum-variance delta under Heston/Merton, and Deribit inverse BTC options).

The simulation leg (H1–H4, H1b; 100k–200k paths) is complete. The empirical leg stopped at **kill criterion 1** before any hedging P&L was computed on the tape: under the pre-registered liquidity and staleness rules, only 2 of 122 selected Deribit contracts survived against the 30-cluster floor. The test split (2025–Aug 2026) was never opened.

| Derman–Kamal scaling (H1) | Cost drag & interior optimum $N^*$ (H2) |
|---|---|
| ![Derman-Kamal scaling](outputs/h1_dk_law.png) | ![Leland cost grid](outputs/h2_cost_grid.png) |

## Claim card

| Hypothesis | Pre-stated pass bar | Result | Verdict |
|---|---|---|---|
| **H1** Derman–Kamal, $\text{std}/\text{premium} = \sqrt{\pi / 4N}$ | Within 10% at $N \in \{21, 84, 252\}$ | $-4.0\%$, $-1.5\%$, $-1.1\%$ ($r=0$, 200k paths) | Pass |
| **H1b** Realised-vol hedger at $N=21$ | Factor in $[0.6, 0.8]$ | $0.50$ (priced + hedged), $0.95$ (hedge vol only) | Mechanism confirmed |
| **H2** Leland drag & interior $N^*$ | Slope $0.5$ in $N$; interior $N^*$ for $k \ge 5\text{ bp}$ | Slope $0.519$; $N^* = 224, 112, 56$ at $5, 10, 20\text{ bp}$ | Pass |
| **H3** Whalley–Wilmott band, daily | Within $2\text{ MC SE}$ of fixed for $k \le 10\text{ bp}$ | Drag $-21\%$ to $-28\%$, dispersion $+9\%$ to $+19\%$ | **Fail** |
| **H3** Whalley–Wilmott band, hourly | Drag cut $\ge 20\%$ at matched dispersion | $37\%$–$38\%$ at matched dispersion ($65\%$–$72\%$ raw) | Pass |
| **H4** Hull–White delta under Heston | Std cut $5\%$–$20\%$; fail if worse than BS | $2.9\%$ daily, $4.8\%$ hourly (equity); $0.1\%$, $0.4\%$ (BTC) | Below stated range |
| **H4** Hull–White delta under Merton | $< 5\%$ | $1.1\%$, $1.0\%$ (equity); $< 0.1\%$ (BTC) | Pass |
| **P1 / P2** Deribit empirical tape | $\ge 30$ surviving expiry clusters | 2 surviving clusters (83 no fill within 5 min; 35 stale IV) | **Kill criterion 1** |

Total cost saving at $N^*$ vs. daily hedging ($T = 28/365$): **41%** at 5 bp, **23%** at 10 bp, **7.5%** at 20 bp. At 0 and 2.5 bp the optimum sits on the hourly grid edge.

## Tradeoffs & audit trail

- [`results.md`](results.md) — full tables, batch Monte Carlo SEs, empirical feasibility breakdown, and every pre-stated expectation that missed.
- [`DECISIONS.md`](DECISIONS.md) — dated design choices (BTC-denominated inverse ledger, Deribit fee/funding conventions, decision-time-only fills, post-kill cache audit).
- [`BUGS.md`](BUGS.md) & [`SURPRISES.md`](SURPRISES.md) — defects caught and non-obvious findings (including why H3's daily band was active rather than inert).
- [`WALKTHROUGH.md`](WALKTHROUGH.md) & [`LEDGER_MAP.md`](LEDGER_MAP.md) — stage-by-stage rebuild guide and inverse BTC accounting identities.

## Running locally

```bash
pip install -r requirements.txt
python tests.py          # 10 unit & ledger tests (parity, finite-diff delta, Leland, Deribit accounting, stats)
python 05_sim_laws.py    # reproduce H1-H4 simulation tables and plots
python run_all.py        # full pipeline entry point
```

Raw Deribit trade tapes stay off-repo (`data/raw/` is gitignored); derived feasibility tables, simulation outputs, and plots are committed under `outputs/`.
