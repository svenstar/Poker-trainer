"""Full MTT mode (mtt_sim.py): presets, payouts, table payouts, the field and a whole run."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import icm_study as I  # noqa: E402
import mtt_sim as M  # noqa: E402


def test_presets_load_and_are_complete():
    presets = M.load_presets()
    assert len(presets) >= 5
    for p in presets:
        for key in ("name", "buy_in", "bounty", "start_stack", "levels", "entries"):
            assert key in p, (p["name"], key)
        assert M.hands_per_level(p, 1) >= 1
        assert p["bounty"] in ("none", "PKO", "Mystery")
        lv = M.extend_levels(p["levels"])
        assert len(lv) >= M.MIN_LEVELS
        assert all(b[1] > a[1] for a, b in zip(lv, lv[1:])), p["name"]
    assert M.find_preset("winter")["start_stack"] == 10000


def test_hands_per_level_falls_back_to_minutes():
    p = {"level_minutes": 10, "hands_per_minute": 1.2}
    assert M.hands_per_level(p, 3) == 12
    assert M.hands_per_level({"hands_per_level": [5, 7]}, 9) == 7


def test_payouts_add_up_and_fall():
    pays = M.payouts(10_000, 500, 0.15, 30)
    assert len(pays) == 75
    assert sum(pays) == pytest.approx(10_000)
    assert pays[-1] == pytest.approx(30, rel=1e-3)
    assert all(a >= b for a, b in zip(pays, pays[1:]))


def test_table_pays():
    pays = M.payouts(1000, 100, 0.2, 20)
    # a final table: the real places
    assert M.table_pays(8, 8, pays) == pytest.approx(pays[:8])
    # a random table of 8 in a field of 100 holds 8/100 of the pool on average
    tp = M.table_pays(100, 8, pays)
    assert sum(tp) == pytest.approx(1000 * 8 / 100, rel=1e-6)
    assert all(a >= b for a, b in zip(tp, tp[1:]))
    # ICM pressure grows towards the money: doubling up is worth less
    def ratio(field):
        p = M.table_pays(field, 8, pays)
        return I.icm([200, 0] + [100] * 6, p)[0] / I.icm([100] * 8, p)[0]
    assert ratio(100) > ratio(30) > ratio(8)


def test_field_shrinks_and_keeps_its_chips():
    f = M.Field(1000, 1000 * 10_000, rng=random.Random(1))
    for _ in range(200):
        f.hand(500)
    assert f.n < 1000
    assert f.chips == 1000 * 10_000
    chips, _ = f.draw()
    assert chips > 0 and f.chips == pytest.approx(1000 * 10_000 - chips)


def _play(t, rng, hero_safe=True, limit=4000):
    total = t.total_chips()
    hands = 0
    while not t.over and hands < limit:
        seats, b, st = t.start_hand()
        assert 0 <= b < len(seats) and seats[0] == 0
        hands += 1
        res = [0] * len(seats)
        a, c = rng.sample(range(len(seats)), 2)
        amt = min(st[a], st[c]) if rng.random() < 0.15 else min(st[a], st[c], rng.randint(1, 300))
        w, l_ = (a, c) if rng.random() < 0.5 else (c, a)
        if hero_safe and seats[l_] == 0:
            w, l_ = l_, w
        res[w] += amt
        res[l_] -= amt
        info = t.finish_hand(seats, st, res)
        assert set(info) == {"before", "after", "busts"}
        assert t.total_chips() == pytest.approx(total, rel=1e-9)
    return hands


@pytest.mark.parametrize("name", ["Winter", "Mystery", "Turbo"])
def test_whole_tournament_to_the_win(name):
    t = M.Tournament(M.find_preset(name), 100, seed=4)
    assert t.equities()[0] == pytest.approx(t.preset["buy_in"][0], rel=1e-6)
    _play(t, random.Random(2))
    assert t.over[0] == "win" and t.over[1] == 1
    assert t.over[2] == pytest.approx(t.payouts[0])
    if t.bounty_mode != "none":
        assert t.won_bounties > 0


def test_bust_place_and_prize():
    t = M.Tournament(M.find_preset("Turbo"), 100, seed=7)
    seats, b, st = t.start_hand()
    res = [0] * len(seats)
    res[0], res[1] = -st[0], st[0]
    if st[1] < st[0]:
        res[1] = st[0]
    t.finish_hand(seats, st, res)
    kind, place, prize = t.over
    assert kind == "bust" and place == t.left() + 1 and prize == 0


def test_late_reg_starts_short_in_a_smaller_field():
    p = M.find_preset("Winter")
    t = M.Tournament(p, 100, late_reg=True, seed=1)
    assert t.level == p["late_reg_level"]
    assert t.left() < p["entries"]
    assert t.real[0] / t.real_bb() < 20       # 10,000 chips at 400/800: 12.5 bb
    assert sum(1 for v in t.real if v > 0) == M.SEATS


def test_engine_stacks_follow_the_level():
    t = M.Tournament(M.find_preset("Winter"), 100, seed=1)
    seats, b, st = t.start_hand()
    assert st[0] == 100 * 100           # 10,000 chips = 100 bb in the trainer's chips
    t.level_hands = 1
    seats, b, st = t.start_hand()
    assert t.level == 2 and st[0] == round(10_000 / 120 * 100)
