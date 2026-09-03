"""Stage 06: the ledger, kept in BTC the way Deribit keeps it (prereg v2 amendment A).

Everything is a cash movement in BTC. Option premium and settlement are in BTC; the perp
hedge is inverse (one contract is $10 of notional, P&L in BTC is contracts * 10 * (1/S_in -
1/S_out)); fees are charged in BTC on the underlying; funding is paid on the BTC value of
the perp position. Daily settlement telescopes for an inverse contract, so a position is
simply marked at every fill and the running total is exact (DECISIONS.md, "Daily
settlement"). One USD conversion at the terminal delivery index is for reporting only.

Sources, all in data/raw/docs with retrieval date 2026-09-03: deribit_inverse_perpetual
(contract size, funding formula and examples 1 to 4), deribit_inverse_options (settlement
examples), deribit_fees (Standard tier), deribit_settlement (delivery price = 30 min TWAP).
Tests 8 and 9 live here as check_worked_examples() and check_forward_zero().
"""
from dataclasses import dataclass, field

import numpy as np

CONTRACT_USD = 10.0        # one BTC-PERPETUAL contract
PERP_TAKER = 0.00035       # 3.5 bp of notional, Standard tier
OPT_TAKER = 0.0003         # 3 bp of the underlying per option contract (1 BTC)
OPT_FEE_CAP = 0.125        # ... never more than 12.5 % of the premium
DELIVERY_FEE = 0.00015     # 0.015 % of the underlying at expiry
DELIVERY_FEE_CAP = 0.125   # ... never more than 12.5 % of the option's value
DAMPENER = 0.00025         # funding dampener, +-0.025 %
FUNDING_CAP = 0.005        # +-0.5 % per 8 h for BTC
FUNDING_PERIOD_H = 8.0


@dataclass
class Ledger:
    cash_btc: float = 0.0
    contracts: float = 0.0        # perp position, positive = long
    last_price: float = np.nan    # price the perp position was last marked at
    fees_btc: float = 0.0
    funding_btc: float = 0.0
    slippage_btc: float = 0.0
    perp_pnl_btc: float = 0.0
    option_sign: int = 0          # +1 long the option, -1 short
    option_type: str = ""
    strike: float = 0.0
    size_btc: float = 0.0
    premium_btc: float = 0.0
    trades: list = field(default_factory=list)


def perp_pnl_btc(contracts: float, s_from: float, s_to: float) -> float:
    """Inverse contract P&L in BTC for a position held from s_from to s_to."""
    return contracts * CONTRACT_USD * (1.0 / s_from - 1.0 / s_to)


def perp_fee_btc(contracts: float, price: float, rate: float = PERP_TAKER) -> float:
    return abs(contracts) * CONTRACT_USD / price * rate


def option_fee_btc(size: float, premium: float, rate: float = OPT_TAKER) -> float:
    """Taker fee on an option trade: rate on the underlying, capped at a share of premium."""
    return min(rate * size, OPT_FEE_CAP * premium * size)


def settlement_btc(option_type: str, strike: float, delivery: float, size: float) -> float:
    """Cash-settled inverse option value at expiry in BTC per the help-centre examples:
    max(S - K, 0) / S for a call, max(K - S, 0) / S for a put."""
    intrinsic = max(delivery - strike, 0.0) if option_type == "call" else max(strike - delivery, 0.0)
    return intrinsic / delivery * size


def delivery_fee_btc(size: float, value_btc: float) -> float:
    return min(DELIVERY_FEE * size, DELIVERY_FEE_CAP * value_btc)


def funding_rate_8h(mark: float, index: float) -> float:
    """Deribit's dampened premium rate, an 8-hour rate: max(d, p) + min(-d, p), capped."""
    p = (mark - index) / index
    return float(np.clip(max(DAMPENER, p) + min(-DAMPENER, p), -FUNDING_CAP, FUNDING_CAP))


def funding_payment_btc(position_btc: float, rate_8h: float, hours: float) -> float:
    """Paid by longs when the rate is positive: rate * position * time fraction."""
    return rate_8h * position_btc * hours / FUNDING_PERIOD_H


def open_option(led: Ledger, option_type: str, strike: float, size: float, premium: float, sign: int,
                fee_rate: float = OPT_TAKER) -> None:
    led.option_sign, led.option_type, led.strike, led.size_btc, led.premium_btc = sign, option_type, strike, size, premium
    led.cash_btc -= sign * premium * size
    fee = option_fee_btc(size, premium, fee_rate)
    led.cash_btc -= fee
    led.fees_btc += fee


def mark_perp(led: Ledger, price: float) -> None:
    """Carry the open perp position to a new price. Exact for an inverse contract whether
    or not a daily settlement fell in between."""
    if led.contracts != 0.0:
        pnl = perp_pnl_btc(led.contracts, led.last_price, price)
        led.cash_btc += pnl
        led.perp_pnl_btc += pnl
    led.last_price = price


def trade_perp(led: Ledger, target: float, price: float, fee_rate: float = PERP_TAKER,
               slippage_bp: float = 0.0) -> None:
    """Move the perp position to `target` contracts at `price`. The taker fee and the
    one-way slippage scenario are both charged on the traded notional, in BTC."""
    mark_perp(led, price)
    traded = target - led.contracts
    if traded != 0.0:
        fee = perp_fee_btc(traded, price, fee_rate)
        slip = abs(traded) * CONTRACT_USD / price * slippage_bp * 1e-4
        led.cash_btc -= fee + slip
        led.fees_btc += fee
        led.slippage_btc += slip
        led.trades.append((price, traded))
    led.contracts = target


def accrue_funding(led: Ledger, interest_1h: float, index: float) -> None:
    """One hour of funding on the open position. `interest_1h` is Deribit's one-hour
    rate from get_funding_rate_history, so the time fraction is already in it."""
    position_btc = led.contracts * CONTRACT_USD / index
    pay = interest_1h * position_btc
    led.cash_btc -= pay
    led.funding_btc -= pay


def settle_option(led: Ledger, delivery: float, fee_rate: float = DELIVERY_FEE) -> float:
    """Expiry: the option pays or costs its settlement value, the delivery fee applies to
    both sides. Returns the settlement value in BTC (before fee)."""
    value = settlement_btc(led.option_type, led.strike, delivery, led.size_btc)
    fee = min(fee_rate * led.size_btc, DELIVERY_FEE_CAP * value)
    led.cash_btc += led.option_sign * value - fee
    led.fees_btc += fee
    return value


def check_worked_examples() -> None:
    """Test 8: the ledger reproduces Deribit's own worked examples to 1e-8 BTC."""
    tol = 1e-8
    # Funding, inverse perpetual page examples 1 to 4: mark 10,007.50 on index 10,000
    rate = funding_rate_8h(10_007.5, 10_000.0)
    assert abs(rate - 0.0005) < 1e-12
    assert abs(funding_payment_btc(1.0, rate, 1 / 60) - 0.000001041667) < tol        # 1 minute
    assert abs(funding_payment_btc(1.0, rate, 8.0) - 0.0005) < tol                   # 8 hours
    down = funding_rate_8h(9_992.5, 10_000.0)
    assert abs(funding_payment_btc(1.0, rate, 1 / 60) + funding_payment_btc(1.0, down, 1 / 60)) < tol
    assert funding_rate_8h(10_002.0, 10_000.0) == 0.0                                # inside the dampener
    # Same through the ledger with a $10,000 long (1 BTC at index 10,000), hourly rate
    led = Ledger(contracts=1_000.0, last_price=10_000.0)
    accrue_funding(led, rate / 8, 10_000.0)
    assert abs(led.cash_btc + 0.0005 / 8) < tol
    # Options page: bought call K 100,000 for 0.05, delivery 125,000 -> 0.2 BTC, profit 0.15
    led = Ledger()
    open_option(led, "call", 100_000.0, 1.0, 0.05, +1, fee_rate=0.0)
    assert abs(settle_option(led, 125_000.0, fee_rate=0.0) - 0.2) < tol
    assert abs(led.cash_btc - 0.15) < tol
    # bought put K 5,000 for 0.05, delivery 2,500 -> 1 coin, profit 0.95
    led = Ledger()
    open_option(led, "put", 5_000.0, 1.0, 0.05, +1, fee_rate=0.0)
    assert abs(settle_option(led, 2_500.0, fee_rate=0.0) - 1.0) < tol
    assert abs(led.cash_btc - 0.95) < tol
    # sold call K 100,000 for 0.05, delivery 95,000 -> worthless, seller keeps 0.05
    led = Ledger()
    open_option(led, "call", 100_000.0, 1.0, 0.05, -1, fee_rate=0.0)
    assert settle_option(led, 95_000.0, fee_rate=0.0) == 0.0 and abs(led.cash_btc - 0.05) < tol
    # sold put K 5,000 for 0.05, delivery 6,000 -> worthless, seller keeps 0.05
    led = Ledger()
    open_option(led, "put", 5_000.0, 1.0, 0.05, -1, fee_rate=0.0)
    assert settle_option(led, 6_000.0, fee_rate=0.0) == 0.0 and abs(led.cash_btc - 0.05) < tol
    # Inverse perp P&L: 100 contracts ($1,000) long from 10,000 to 12,500 = 0.02 BTC
    assert abs(perp_pnl_btc(100.0, 10_000.0, 12_500.0) - 0.02) < tol
    # Fee cap: a 0.001 BTC option pays 12.5 % of premium, not 3 bp of the underlying
    assert abs(option_fee_btc(1.0, 0.001) - 0.000125) < tol
    assert abs(option_fee_btc(1.0, 0.05) - 0.0003) < tol
    print("  test 8: funding examples 1 to 4, four option settlements, perp P&L, fee cap")


def check_forward_zero() -> None:
    """Test 9: with zero fees and funding, a short forward struck at S0 and hedged one for
    one (K / 10 perp contracts, held through any number of marks) has zero BTC P&L.
    The forward's BTC payoff is (S_T - K) / S_T; the perp gives K (1/S0 - 1/S_T)."""
    rng = np.random.default_rng(20260902)
    s0 = 30_000.0
    path = s0 * np.exp(np.cumsum(rng.normal(0, 0.02, 500)))
    led = Ledger()
    trade_perp(led, s0 / CONTRACT_USD, s0, fee_rate=0.0)
    for s in path:
        trade_perp(led, s0 / CONTRACT_USD, s, fee_rate=0.0)      # rebalance to the same size
    s_t = path[-1]
    trade_perp(led, 0.0, s_t, fee_rate=0.0)
    led.cash_btc -= (s_t - s0) / s_t                             # short forward settles in BTC
    assert abs(led.cash_btc) < 1e-10, led.cash_btc
    assert led.fees_btc == 0.0 and led.funding_btc == 0.0
    print("  test 9: forward hedged one for one nets to zero BTC over 500 marks")


if __name__ == "__main__":
    check_worked_examples()
    check_forward_zero()
