# Surprises

Things the data or the simulation did that I did not expect, dated, with what I did about
them. Results that merely disagree with a pre-stated expectation also go in results.md; this
file is for the ones that changed how I think.

## 2026-09-03, simulation laws (stage 05)

**Realised-vol hedging halves the dispersion, not 0.6 to 0.8 of it.** H1b expected the
in-sample realised-vol hedger at N = 21 to cut std(P&L)/premium by a factor in [0.6, 0.8]. It
is 0.50 (variant A, priced and hedged at the path's own realised vol), against 0.95 when only
the hedge vol is swapped and the premium stays at the true vol (variant B). So the mechanism
in the addendum is right in sign and stronger than guessed: knowing the window's variance
removes the gamma-times-variance term almost completely and what is left is close to half
the Derman-Kamal dispersion. The SPY spike's 0.69 therefore sits between the two variants,
which is what a partially known realised vol would give. Reported as an estimation artefact
with the factor as measured.

**The Whalley-Wilmott band is active at daily rehedging.** H3 expected the band to be
inactive at daily frequency for k at or below 10 bp, with results within 2 Monte Carlo
standard errors of the fixed-interval hedge. With gamma = 1 the half-width at S = 100, sigma =
0.55, four weeks to expiry is about 0.03 in delta units, against a typical daily delta move
of about 0.07, so the band absorbs roughly a third of the daily rebalances: trades fall from
28 to 21, cost drag falls 21 to 28 % and dispersion rises 9 to 19 %. That is dozens of
standard errors, not two. The expectation was wrong about the scale of the band relative
to daily moves, not about the sign of anything. The hourly half of H3 holds: at matched
dispersion the band cuts drag by 37 to 38 %.

**Hull-White gains under Heston are half the pre-stated range on std.** The minimum-variance
delta cuts the hedging-error std by 2.9 % daily and 4.8 % hourly on the equity-like set,
below the 5 to 20 % the prereg wrote down. On the variance-based gain Hull and White report
(1 minus the ratio of squared errors) the same runs give 5.8 % and 9.4 %, inside the range.
The prereg said std, so the miss is recorded as a miss; the unit mismatch is noted so nobody
reads the 5 to 20 % as a std claim again. On the BTC-like set (rho = -0.2) the gain is under
0.5 % either way: with weak leverage there is little for the correction to do.
