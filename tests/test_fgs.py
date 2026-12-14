"""FGS: ICM one hand ahead, with the next hand played push/fold at the ICM equilibrium."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fgs as G  # noqa: E402
import icm_study as I  # noqa: E402

PAYS = I.pool_payouts(1_000_000)


def test_lines_add_up():
    st = [30, 25, 22, 20, 18, 15, 12, 10]
    L = I.solve_jam(st, I.icm_value(PAYS[:8]), 5)["lines"]
    total = L["steal"] + sum(p for p, _ in L["called"].values())
    assert abs(total - L["jam"]) < 1e-9 and 0 < L["jam"] < 1
    assert all(0 < e < 1 for _, e in L["called"].values())


def test_money_is_conserved():
    for st in ([4, 25, 22, 20, 18, 30], [10, 10, 10, 10], [30, 0, 12, 8, 20]):
        pays = PAYS[:len(st)]
        assert abs(sum(G.fgs(st, pays)) - sum(pays)) < 1e-6


def test_blind_pressure():
    pays = PAYS[:6]
    # A 4 bb stack first to act now posts the big blind next hand: FGS < ICM.
    st = [4, 25, 22, 20, 18, 30]
    assert G.fgs(st, pays)[0] < I.icm(st, pays)[0] - 3000
    # The same stack in the big blind has just paid it: about plain ICM (more than above).
    st2 = [25, 22, 20, 18, 30, 4]
    assert G.fgs(st2, pays)[5] > G.fgs(st, pays)[0] + 3000


def test_heads_up_is_plain_icm():
    assert G.fgs([30, 10], [65, 35]) == I.icm([30, 10], [65, 35])


def test_fgs_value_in_the_solver():
    st = [12, 8, 15, 10]
    pays = [50, 30, 20, 0]
    res = I.solve_jam(st, G.fgs_value(pays), 0)
    icm = I.solve_jam(st, I.icm_value(pays), 0)
    assert 0 < res["share"] < 1
    assert abs(res["share"] - icm["share"]) < 0.15   # a correction, not a different game
