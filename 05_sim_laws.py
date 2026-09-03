"""Stage 05: the simulation laws with known truth, H1, H1b, H2, H3 and H4 of prereg_A4.md.

Run: python 05_sim_laws.py. Writes one CSV and one PNG per hypothesis to outputs/ and prints
the cells that the hypotheses are judged on. Everything here is simulation and is labelled
as such in the file names (h*_*.csv); nothing touches the Deribit tape.

Seeds. Each (model, purpose) gets a SeedSequence at 20260902 + model index + offset, spawned
once per chunk of CHUNK paths, so the same paths come back on every run. The chunk size is
part of that rule: changing CHUNK changes the streams.

Monte Carlo standard errors are batch estimates: the statistic is recomputed on N_BATCH
equal batches of paths and the spread of the batch values gives the se of the full-sample
value. That covers ratios of standard deviations, which have no simple closed form.
"""
import importlib
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

pricer = importlib.import_module("03_pricer")
sim = importlib.import_module("04_simulate")

OUT = Path("outputs")
S0 = 100.0
SIGMA = 0.55                    # BTC-like base vol; the DK ratio is almost vol-free at the money
T = sim.T_SIM
N_PATHS = 100_000
N_PATHS_H1 = 200_000
CHUNK = 50_000                  # paths per batch, keeps each (paths x steps) array under 300 MB
FIT_PATHS = 10_000              # separate batch used to fit the Hull-White coefficients
N_BATCH = 20
GRID_PREREG = (21, 84, 252)     # the grid H1 was written on
GRID_PROJECT = (28, 168, 672)   # daily, 4-hourly, hourly on the 28-day horizon
GRID_H2 = (7, 14, 28, 56, 112, 224, 448, 672)
COST_BP = (0.0, 2.5, 5.0, 10.0, 20.0)
BAND_COST_BP = (2.5, 5.0, 10.0)
RISK_AVERSION = 1.0             # Whalley-Wilmott lambda, fixed in prereg section F
R_ABLATION = 0.05
FREQ = {28: "daily", 672: "hourly"}


def batch_se(n, stat):
    """Full-sample value of stat(slice) and its Monte Carlo se from N_BATCH equal batches."""
    edges = np.linspace(0, n, N_BATCH + 1).astype(int)
    vals = [stat(slice(a, b)) for a, b in zip(edges[:-1], edges[1:])]
    return stat(slice(0, n)), np.std(vals, ddof=1) / np.sqrt(N_BATCH)


def paths(model, params, N, m, rng, r):
    """S on the hedge grid and the vol the hedger sees: the true sigma under GBM, sqrt(v_t)
    under Heston, the total vol under Merton (see DECISIONS.md, simulation conventions)."""
    if model == "gbm":
        S = sim.gbm_paths(S0, params, T, N, m, r=r, rng=rng)
        return S, np.broadcast_to(np.full((m, 1), params), S.shape)
    if model == "heston":
        return sim.heston_paths(S0, params, T, N, m, r=r, rng=rng)
    S = sim.merton_paths(S0, params, T, N, m, r=r, rng=rng)
    return S, np.broadcast_to(np.full((m, 1), sim.merton_total_vol(params)), S.shape)


def run(model, params, N, n_paths, hedge, offset=0, r=sim.R):
    """Generate n_paths in chunks and apply hedge(S, vol) to each; concatenates the dicts."""
    seq = np.random.SeedSequence(sim.SEED_BASE + sim.MODEL_INDEX[model] + offset)
    outs = []
    for child in seq.spawn(-(-n_paths // CHUNK)):
        m = min(CHUNK, n_paths - CHUNK * len(outs))
        S, vol = paths(model, params, N, m, np.random.default_rng(child), r)
        outs.append(hedge(S, vol))
    return {key: np.concatenate([o[key] for o in outs]) for key in outs[0]}


def h1_derman_kamal():
    """std(P&L) / premium against sqrt(pi / 4N) at true vol and zero cost; r = 5 % ablation."""
    rows = []
    for r in (sim.R, R_ABLATION):
        n = N_PATHS_H1 if r == sim.R else N_PATHS
        for N in GRID_PREREG + GRID_PROJECT:
            out = run("gbm", SIGMA, N, n, lambda S, v: sim.hedge_paths(S, v, S0, T, True, 0.0, r=r), r=r)
            ratio, se = batch_se(n, lambda sl: np.std(out["pnl"][sl]) / np.mean(out["premium"][sl]))
            law = np.sqrt(np.pi / (4 * N))
            rows.append(dict(r=r, N=N, paths=n, ratio=ratio, se=se, law=law, deviation=ratio / law - 1))
            print(f"H1 r={r:.2f} N={N:4d} ratio={ratio:.4f} (se {se:.4f}) law={law:.4f} dev={ratio / law - 1:+.3f}")
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "h1_dk_law.csv", index=False)
    base = df[df.r == sim.R]
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.loglog(base.N, base.ratio, "o", label="simulation (200k paths)")
    ax.loglog(base.N, base.law, "-", label=r"$\sqrt{\pi/4N}$")
    ax.set_xlabel("rehedges N"), ax.set_ylabel("std(P&L) / premium"), ax.legend()
    ax.set_title("H1: Derman-Kamal law, GBM, ATM call, zero cost")
    fig.tight_layout(), fig.savefig(OUT / "h1_dk_law.png", dpi=120), plt.close(fig)
    return df


def h1b_realised_vol():
    """Hedger uses the window's own in-sample realised vol at N = 21. Variant A prices and
    hedges at that vol (the mechanism in the addendum); variant B keeps the true-vol premium
    and only hedges at realised vol, so the vega term stays in."""
    N = 21

    def hedge(S, vol):
        rv = np.std(np.diff(np.log(S), axis=1), axis=1) * np.sqrt(N / T)
        true = sim.hedge_paths(S, vol, S0, T, True, 0.0)
        oracle = sim.hedge_paths(S, np.broadcast_to(rv[:, None], S.shape), S0, T, True, 0.0)
        return {"pnl_true": true["pnl"], "premium_true": true["premium"], "pnl_a": oracle["pnl"],
                "premium_a": oracle["premium"], "pnl_b": oracle["pnl"] - oracle["premium"] + true["premium"]}

    out = run("gbm", SIGMA, N, N_PATHS_H1, hedge)
    rows = []
    for tag, pnl, prem in (("true", "pnl_true", "premium_true"), ("A", "pnl_a", "premium_a"), ("B", "pnl_b", "premium_true")):
        ratio, se = batch_se(N_PATHS_H1, lambda sl: np.std(out[pnl][sl]) / np.mean(out[prem][sl]))
        rows.append(dict(variant=tag, N=N, ratio=ratio, se=se))
    df = pd.DataFrame(rows)
    df["factor"] = df.ratio / df.ratio.iloc[0]
    df.to_csv(OUT / "h1b_realised_vol.csv", index=False)
    print(df.to_string(index=False))
    return df


def h2_cost_grid():
    """Paired cost drag (0 bp minus k bp on identical paths) and dispersion across N and k.
    Total = drag + dispersion, both over the premium, is the pre-stated objective for N*."""
    rows = []
    for N in GRID_H2:
        def hedge(S, vol):
            res = {f"pnl_{k}": sim.hedge_paths(S, vol, S0, T, True, k / 1e4) for k in COST_BP}
            out = {f"pnl_{k}": res[f"pnl_{k}"]["pnl"] for k in COST_BP}
            out.update({f"rebal_{k}": res[f"pnl_{k}"]["cost_rebal"] for k in COST_BP})
            out["premium"] = res["pnl_0.0"]["premium"]
            return out
        out = run("gbm", SIGMA, N, N_PATHS, hedge)
        prem = np.mean(out["premium"])
        for k in COST_BP:
            diff = out["pnl_0.0"] - out[f"pnl_{k}"]
            drag, drag_se = batch_se(N_PATHS, lambda sl: np.mean(diff[sl]) / prem)
            rebal = np.mean(out[f"rebal_{k}"]) / prem
            disp, disp_se = batch_se(N_PATHS, lambda sl: np.std(out[f"pnl_{k}"][sl]) / prem)
            rows.append(dict(N=N, k_bp=k, drag=drag, drag_se=drag_se, drag_rebal=rebal,
                             dispersion=disp, dispersion_se=disp_se, total=drag + disp))
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "h2_cost_grid.csv", index=False)
    print(h2_summary(df).to_string(index=False))
    fig, ax = plt.subplots(figsize=(6, 4))
    for k, g in df.groupby("k_bp"):
        ax.semilogx(g.N, g.total, "o-", label=f"{k:g} bp")
    ax.set_xlabel("rehedges N"), ax.set_ylabel("(drag + dispersion) / premium"), ax.legend(title="one-way cost")
    ax.set_title("H2: cost drag plus dispersion, GBM, ATM call")
    fig.tight_layout(), fig.savefig(OUT / "h2_cost_grid.png", dpi=120), plt.close(fig)
    return df


def h2_summary(df):
    """Per cost level: N* on the grid, whether it is interior, and the log-log slope of the
    rebalancing drag against N (Leland says 1/2)."""
    rows = []
    for k, g in df.groupby("k_bp"):
        g = g.sort_values("N")
        best = g.loc[g.total.idxmin()]
        slope = np.polyfit(np.log(g.N), np.log(g.drag_rebal), 1)[0] if k > 0 else np.nan
        rows.append(dict(k_bp=k, N_star=int(best.N), interior=GRID_H2[0] < best.N < GRID_H2[-1],
                         total_at_N_star=best.total, drag_slope_vs_N=slope))
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "h2_summary.csv", index=False)
    return out


def h3_band():
    """Whalley-Wilmott band (trade to the nearest boundary) against fixed-interval rehedging
    at the same grid and cost, daily and hourly."""
    rows = []
    for N in (28, 672):
        for k in BAND_COST_BP:
            def hedge(S, vol):
                fixed = sim.hedge_paths(S, vol, S0, T, True, k / 1e4)
                band = sim.hedge_paths(S, vol, S0, T, True, k / 1e4, band=RISK_AVERSION)
                return {f"{key}_{tag}": res[key] for tag, res in (("fixed", fixed), ("band", band))
                        for key in ("pnl", "cost", "trades", "premium")}
            out = run("gbm", SIGMA, N, N_PATHS, hedge)
            prem = np.mean(out["premium_fixed"])
            cells = {}
            for tag in ("fixed", "band"):
                cells[f"drag_{tag}"], cells[f"drag_{tag}_se"] = batch_se(N_PATHS, lambda sl: np.mean(out[f"cost_{tag}"][sl]) / prem)
                cells[f"disp_{tag}"], cells[f"disp_{tag}_se"] = batch_se(N_PATHS, lambda sl: np.std(out[f"pnl_{tag}"][sl]) / prem)
                cells[f"trades_{tag}"] = np.mean(out[f"trades_{tag}"])
            red, red_se = batch_se(N_PATHS, lambda sl: 1 - np.mean(out["cost_band"][sl]) / np.mean(out["cost_fixed"][sl]))
            rows.append(dict(freq=FREQ[N], N=N, k_bp=k, **cells, drag_reduction=red, drag_reduction_se=red_se,
                             disp_ratio=cells["disp_band"] / cells["disp_fixed"]))
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "h3_band.csv", index=False)
    print(df[["freq", "k_bp", "drag_fixed", "drag_band", "drag_reduction", "drag_reduction_se",
              "disp_fixed", "disp_band", "trades_fixed", "trades_band"]].to_string(index=False))
    fig, ax = plt.subplots(figsize=(6, 4))
    x = np.arange(len(df))
    ax.bar(x - 0.2, df.drag_fixed, 0.4, label="fixed interval"), ax.bar(x + 0.2, df.drag_band, 0.4, label="WW band")
    ax.set_xticks(x, [f"{f}\n{k:g} bp" for f, k in zip(df.freq, df.k_bp)]), ax.set_ylabel("expected cost / premium")
    ax.legend(), ax.set_title("H3: cost drag, band vs fixed interval")
    fig.tight_layout(), fig.savefig(OUT / "h3_band.png", dpi=120), plt.close(fig)
    return df


def h3_matched(h3, h2):
    """H3 asks for the band's drag "at equal dispersion". The band widens the P&L spread, so
    the fair fixed-interval comparator is the coarser grid whose dispersion matches the
    band's. That grid comes from the H2 surface at the same k, log-log interpolation in N."""
    rows = []
    for _, row in h3.iterrows():
        grid = h2[h2.k_bp == row.k_bp].sort_values("dispersion")
        x, n = np.log(grid.dispersion.values), np.log(grid.N.values.astype(float))
        n_eq = np.exp(np.interp(np.log(row.disp_band), x, n))
        drag_eq = np.exp(np.interp(np.log(row.disp_band), x, np.log(grid.drag.values)))
        rows.append(dict(freq=row.freq, k_bp=row.k_bp, disp_band=row.disp_band, drag_band=row.drag_band,
                         N_equiv=n_eq, drag_fixed_matched=drag_eq,
                         drag_reduction_matched=1 - row.drag_band / drag_eq,
                         total_band=row.drag_band + row.disp_band, total_fixed_matched=drag_eq + row.disp_band))
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "h3_matched.csv", index=False)
    print(df.to_string(index=False))
    return df


def fit_coef(model, params, N):
    """Hull-White (a, b, c) on a separate batch of FIT_PATHS paths of the same model and grid
    (seed offset 10, never reused for the hedged paths)."""
    rng = np.random.default_rng(np.random.SeedSequence(sim.SEED_BASE + sim.MODEL_INDEX[model] + 10))
    S, vol = paths(model, params, N, FIT_PATHS, rng, sim.R)
    return sim.fit_hw_coef(S, vol, S0, T, True)


def h4_misspecification():
    """Hedging-error std with the Hull-White delta against the BS delta under Heston and
    Merton, zero cost, daily and hourly, both parameter sets of prereg section F.1."""
    rows = []
    for model, sets in (("heston", sim.HESTON), ("merton", sim.MERTON)):
        for name, p in sets.items():
            for N in (28, 672):
                coef = fit_coef(model, p, N)

                def hedge(S, vol):
                    bs = sim.hedge_paths(S, vol, S0, T, True, 0.0)
                    mv = sim.hedge_paths(S, vol, S0, T, True, 0.0, coef=coef)
                    return {"pnl_bs": bs["pnl"], "pnl_mv": mv["pnl"], "premium": bs["premium"]}

                out = run(model, p, N, N_PATHS, hedge)
                prem = np.mean(out["premium"])
                ratio, se = batch_se(N_PATHS, lambda sl: np.std(out["pnl_mv"][sl]) / np.std(out["pnl_bs"][sl]))
                rows.append(dict(model=model, params=name, freq=FREQ[N], N=N, a=coef[0], b=coef[1], c=coef[2],
                                 std_bs=np.std(out["pnl_bs"]) / prem, std_mv=np.std(out["pnl_mv"]) / prem,
                                 ratio=ratio, ratio_se=se, reduction=1 - ratio))
                print(f"H4 {model:6s} {name:6s} {FREQ[N]:6s} std_bs={rows[-1]['std_bs']:.4f} "
                      f"std_mv={rows[-1]['std_mv']:.4f} reduction={1 - ratio:+.3f} (se {se:.3f})")
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "h4_misspec.csv", index=False)
    fig, ax = plt.subplots(figsize=(6, 4))
    x = np.arange(len(df))
    ax.bar(x, df.reduction, yerr=2 * df.ratio_se)
    ax.set_xticks(x, [f"{m}\n{p}\n{f}" for m, p, f in zip(df.model, df.params, df.freq)], fontsize=7)
    ax.axhline(0, color="k", lw=0.5), ax.set_ylabel("1 - std(MV) / std(BS)")
    ax.set_title("H4: minimum-variance delta under misspecification (2 se bars)")
    fig.tight_layout(), fig.savefig(OUT / "h4_misspec.png", dpi=120), plt.close(fig)
    return df


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    h1_derman_kamal()
    h1b_realised_vol()
    h2 = h2_cost_grid()
    h3 = h3_band()
    h3_matched(h3, h2)
    h4_misspecification()
