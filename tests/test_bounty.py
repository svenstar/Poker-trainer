"""Bounty tournaments: knockouts, PKO settlement and the PKO value function."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import bounty as B  # noqa: E402
import icm_study as I  # noqa: E402


def test_knockout_goes_to_the_player_who_won_the_chips():
    assert B.knockouts([20, 10, 30], [30, 0, 30]) == {1: 0}
    assert B.knockouts([20, 10, 30], [10, 20, 30]) == {}


def test_progressive_pays_half_and_adds_half_to_the_head():
    cash, heads = B.settle([20, 10, 30], [30, 0, 30], [100, 60, 100])
    assert cash == [30, 0, 0] and heads == [130, 0, 100]
    cash, heads = B.settle([20, 10, 30], [30, 0, 30], [100, 60, 100], "knockout")
    assert cash == [60, 0, 0] and heads == [100, 0, 100]


def test_money_is_conserved():
    pays, heads, st = [500, 300, 200], [100, 150, 50, 80], [20, 15, 10, 5]
    total = sum(pays) + sum(heads)
    assert abs(sum(B.pko_equity(st, pays, heads)) - total) < 1e-9
    val = B.pko_value(pays, heads, st)
    after = [25, 15, 10, 0]   # player 0 busts player 3
    v = val(after, range(4))
    assert abs(sum(v.values()) - total) < 1e-9
    assert v[3] == 0.0


def test_no_bounties_is_plain_icm():
    pays, st = [500, 300, 200], [20, 15, 10, 5]
    val = B.pko_value(pays, [0] * 4, st)
    icm = I.icm_value(pays)
    for after in ([25, 15, 10, 0], [20, 15, 10, 5], [10, 15, 10, 15]):
        a, b = val(after, range(4)), icm(after, range(4))
        assert all(abs(a[k] - b[k]) < 1e-9 for k in range(4))


def test_bounties_widen_calls_and_shrink_risk_premiums():
    st = [30, 25, 22, 20, 18, 15, 12, 10]
    pays = I.icm_value([30, 20, 14, 10, 8, 7, 6, 5])
    heads = [12.0] * 8   # a lot of the money is in the bounties
    pko = B.pko_value([30, 20, 14, 10, 8, 7, 6, 5], heads, st)
    rp_icm, rp_pko = I.risk_premiums(st, pays), I.risk_premiums(st, pko)
    # The big stack calling the short stack: the bounty makes the call much cheaper.
    assert rp_pko[0][7] < rp_icm[0][7] - 5
    # The short stack can't win a bounty from the big stack (it doesn't cover), so its
    # premium doesn't drop like that.
    assert rp_pko[7][0] > rp_pko[0][7]
    # The big blind covering a short small blind's jam calls wider.
    st = [25, 22, 20, 18, 15, 12, 10, 30]
    pko = B.pko_value([30, 20, 14, 10, 8, 7, 6, 5], heads, st)
    assert I.solve_call(st, pko, 6, 7)["share"] > I.solve_call(st, pays, 6, 7)["share"]


def test_rules_of_thumb():
    # $10 PKO, $5 regular / $5 bounty, 20,000 chips, 100 players: the starting bounty's cash
    # half is worth half a starting stack.
    assert abs(B.bounty_in_chips(5, 500, 2_000_000) - 10_000) < 1e-6
    assert B.call_need(10, 11.5) == 10 / 21.5
    assert B.call_need(10, 11.5, 10) < B.call_need(10, 11.5)
