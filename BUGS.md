# Bugs

Found, fixed, and what they would have done to the numbers had they stayed.

## 2026-09-03

**Test 4 first compared Leland's uplift with the full cost.** The opening trade (k S0
delta_0) and the terminal close are outside Leland's expansion, so the measured cost was
about 2 k S delta_0 above the uplift and the test failed. Fixed by charging `cost_rebal`
(rebalances only) in the comparison; the full cost stays in the P&L. No output depended on
it yet.

**Zero volatility on a Heston step.** Full-truncation Euler leaves v_t = 0 on some hourly
steps of the BTC-like set (xi = 1.2 is large against theta = 0.30). The Black-Scholes d1
then divides by zero: numpy returns +-inf and the delta is still 0 or 1 by the sign of
log(S / K), so the first stage 05 run was right, but with S exactly at K it would have been
NaN and the warning hid anything else. Fixed by flooring sigma sqrt(T) at 1e-12 in
`_d1_d2`. Stage 05 rerun after the fix: every number identical to the printed precision.

**Test 7 price bound.** The tape check asserted every option print below 1 BTC. Deep in the
money puts on 27 Mar 2020 printed up to 1.77 BTC (a put is worth up to K / S in BTC), so the
assert was wrong, not the data. Bound is now 1 BTC for calls and K / index times 1.05 for
puts. No output depended on it.

**Test 7 block count.** The block-trade count was compared with the raw row count, which
carries duplicated trade ids across overlapping fetch windows; it is now compared with the
count of unique ids. 2022-08-26 exposed it.

**Empty tape frame.** The 2023-10-26 stub frame (no prints) had no option_type or strike
column, so the test 7 loop raised on it. The check now skips empty tapes.

**Missing prior iv marked usable.** `iv_at` returned stale = False when there was no iv at or
before the grid time. Found by the independent review; now stale = True. Changed no contract's status
because every selected contract has 20 prints in the week before t0.

**Entry at exactly t0 + 1 s.** `>=` where the rule says after; now `>`. Also from the review;
no print sat on the boundary.
