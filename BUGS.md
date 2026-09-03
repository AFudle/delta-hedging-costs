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
