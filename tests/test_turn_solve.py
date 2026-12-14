"""Turn and river solves on demand (turn_solve.py): narrowing the ranges by the flop line,
the solver's input, reading its output, and the fallbacks when there's no solver. None of
these need TexasSolver: a stand-in program writes a canned result."""
import json
import os
import random
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import flop_sims  # noqa: E402
import turn_solve as TS  # noqa: E402

HANDS = flop_sims.STD_HANDS
FLOP = ["Ks", "7d", "2c"]


@dataclass
class State:
    hole: list
    history: list = field(default_factory=list)
    street: str = "turn"
    to_call: int = 0
    min_raise_to: int = 100
    max_raise_to: int = 2610
    board: list = field(default_factory=lambda: FLOP + ["4h"])


def make_flop_sim():
    """OOP bets 185 with every hand holding an ace, checks the rest; IP calls a bet with
    pairs (folds the rest) and checks back everything."""
    n = len(HANDS)
    ace = [1000 if "A" in h[::2] else 0 for h in HANDS]
    pair = [1000 if h[0] == h[2] else 0 for h in HANDS]
    nodes = {"r:0": {"player": "OOP", "actions": ["c", "b185"], "bets": [0.0, 0.0],
                     "strategy": [[1000 - v for v in ace], ace]},
             "r:0:c": {"player": "IP", "actions": ["c", "b420"], "bets": [0.0, 0.0],
                       "strategy": [[1000] * n, [0] * n]},
             "r:0:b185": {"player": "IP", "actions": ["c", "f"], "bets": [185.0, 0.0],
                          "strategy": [pair, [1000 - v for v in pair]]}}
    d = {"spot": "SRP_BTN_vs_BB", "depth": 30, "board": list(FLOP), "pot": 560.0,
         "stack": 2795.0, "chips_per_bb": 100, "oop": "BB", "ip": "BTN", "hands": HANDS,
         "ranges": {"OOP": [1000] * n, "IP": [500] * n}, "nodes": nodes}
    return flop_sims.FlopSim(d)


BB = 100        # engine chips per big blind in these hands (= solve chips)
BET_CALL = [("flop", 1, "raise", 185), ("flop", 0, "call", 185)]
CHECK_CHECK = [("flop", 1, "check", 0), ("flop", 0, "check", 0)]


def weight(row, hand):
    return row[HANDS.index(hand)]


# ---------------------------------------------------------------- narrowing the ranges

def test_ranges_narrowed_by_the_flop_line():
    sim = make_flop_sim()
    spot = TS.next_spot(sim, State(["Qh", "Jh"], history=BET_CALL), "flop", BB)
    assert spot["line"] == "b185-c"
    assert spot["pot"] == 560 + 2 * 185 and spot["stack"] == 2795 - 185
    oop, ip = spot["ranges"]["OOP"], spot["ranges"]["IP"]
    assert weight(oop, "AhQd") == 1.0 and weight(oop, "QhJd") == 0.0   # only aces bet
    assert weight(ip, "9h9d") == 0.5 and weight(ip, "QhJd") == 0.0     # pairs called (x0.5)
    # hands with a board card (the turn's too) are out
    assert weight(oop, "Ah4h") == 0.0 and weight(oop, "AhKs") == 0.0


def test_check_through_keeps_the_checking_hands():
    sim = make_flop_sim()
    spot = TS.next_spot(sim, State(["Qh", "Jh"], history=CHECK_CHECK), "flop", BB)
    assert spot["line"] == "c-c" and spot["pot"] == 560 and spot["stack"] == 2795
    assert weight(spot["ranges"]["OOP"], "AhQd") == 0.0
    assert weight(spot["ranges"]["OOP"], "QhJd") == 1.0
    assert weight(spot["ranges"]["IP"], "QhJd") == 0.5


def test_no_next_street_after_a_fold_or_off_the_tree():
    sim = make_flop_sim()
    fold = [("flop", 1, "raise", 185), ("flop", 0, "fold", 0)]
    assert TS.next_spot(sim, State(["Qh", "Jh"], history=fold), "flop", BB) is None
    assert TS.next_spot(sim, State(["Qh", "Jh"], history=[]), "flop", BB) is None
    # a bet still to be answered: the street isn't over
    assert TS.next_spot(sim, State(["Qh", "Jh"], history=BET_CALL[:1]), "flop", BB) is None


# ---------------------------------------------------------------- the solver's input

def test_config_for_a_turn_and_a_river_solve():
    sim = make_flop_sim()
    spot = TS.next_spot(sim, State(["Qh", "Jh"], history=BET_CALL), "flop", BB)
    sizes = {"turn": "66", "river": "75", "allin_threshold": "0.67"}
    cfg = TS.config_text(spot, FLOP + ["4h"], sizes, 0.5, 4, "out.json")
    lines = cfg.splitlines()
    assert "set_pot 930" in lines and "set_effective_stack 2610" in lines
    assert "set_board Ks,7d,2c,4h" in lines
    assert "set_bet_sizes oop,turn,bet,66" in lines and "set_bet_sizes ip,river,bet,75" in lines
    assert "set_bet_sizes ip,river,allin" in lines and not any(",flop," in x for x in lines)
    oop = next(x for x in lines if x.startswith("set_range_oop ")).split(" ", 1)[1]
    items = dict(x.split(":") for x in oop.split(","))
    assert items["AhQd"] == "1.000" and "QhJd" not in items and len(next(iter(items))) == 4
    assert lines[-1] == "dump_result out.json" and "set_dump_rounds 1" in lines
    river = TS.config_text(spot, FLOP + ["4h", "9c"], sizes, 0.5, 4, "r.json")
    assert "set_bet_sizes oop,turn,bet,66" not in river and "set_bet_sizes oop,river,bet,75" in river


def test_hand_class_ranges_for_a_stock_solver():
    w = [0.0] * len(HANDS)
    for h in ("AhKh", "AdKd", "AsKs", "AcKc"):
        w[HANDS.index(h)] = 1.0
    w[HANDS.index("AhKd")] = 0.6
    text = dict(x.split(":") for x in TS.range_text(HANDS, w, exact=False).split(","))
    assert text["AKs"] == "1.000" and text["AKo"] == "0.050"      # 0.6 over 12 combos


# ---------------------------------------------------------------- reading the solve

def raw_turn_dump():
    """A TexasSolver turn dump: OOP bets 600 with AhQd and checks AhJd, IP checks back 99."""
    strat = {h: [0.0, 1.0] if h == "AhQd" else [1.0, 0.0] for h in ("AhQd", "AhJd")}
    ip = {"node_type": "action_node", "player": 0, "actions": ["CHECK", "BET 600.000000"],
          "strategy": {"actions": ["CHECK", "BET 600.000000"],
                       "strategy": {"9h9d": [1.0, 0.0]}}, "childrens": {}}
    return {"node_type": "action_node", "player": 1, "actions": ["CHECK", "BET 600.000000"],
            "strategy": {"actions": ["CHECK", "BET 600.000000"], "strategy": strat},
            "childrens": {"CHECK": ip}}


def test_convert_and_follow_a_turn_solve(tmp_path):
    sim = make_flop_sim()
    spot = TS.next_spot(sim, State(["Qh", "Jh"], history=BET_CALL), "flop", BB)
    cfg = tmp_path / "t.txt"
    cfg.write_text(TS.config_text(spot, FLOP + ["4h"], {"turn": "66", "river": "75"}, 0.5, 4,
                                  "t.json"))
    raw = tmp_path / "t.json"
    raw.write_text(json.dumps(raw_turn_dump()))
    d = TS.convert(raw, cfg, sim, spot, "turn")
    solve = TS.StreetSolve(d, "turn")
    assert solve.board == FLOP + ["4h"] and solve.d["pot"] == 930
    assert solve.nodes["r:0"]["actions"] == ["c", "b600"] and "r:0:c" in solve.nodes
    assert weight(solve.d["ranges"]["OOP"], "AhQd") == 1000
    s = State(["Ah", "Qd"], history=BET_CALL)
    assert solve.node_for(s, BB) == "r:0"
    assert solve.mix("r:0", ["Ah", "Qd"]) == {"c": 0.0, "b600": 1.0}
    assert solve.pick(s, BB) == ("raise", 600)
    s2 = State(["9h", "9d"], history=BET_CALL + [("turn", 1, "check", 0)])
    assert solve.node_for(s2, BB) == "r:0:c"
    assert solve.node_for(State(["9h", "9d"], street="flop"), BB) is None   # not its street


# ---------------------------------------------------------------- running it (a stand-in solver)

FAKE = """#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
cfg = Path(sys.argv[sys.argv.index("-i") + 1]).read_text()
if Path(__file__).read_text().rstrip().endswith("SLEEP"):
    time.sleep(30)
out = [l.split(" ", 1)[1] for l in cfg.splitlines() if l.startswith("dump_result ")][0]
Path(out).write_text(json.dumps(DUMP))
#MODE MODE
"""


def fake_solver(tmp_path, mode="ok"):
    exe = tmp_path / "bin" / "console_solver"
    (exe.parent / "resources" / "compairer").mkdir(parents=True)
    (exe.parent / "resources" / "compairer" / "card5_dic_sorted.txt").write_text("x")
    exe.write_text(FAKE.replace("DUMP", repr(raw_turn_dump()).replace("'", '"')
                                .replace("True", "true").replace("False", "false"))
                   .replace("#MODE MODE", "#MODE " + mode))
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


@pytest.mark.skipif(os.name == "nt", reason="the stand-in solver is a script")
def test_solve_runs_in_the_background_and_is_cached(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXASSOLVER", str(fake_solver(tmp_path)))
    sim = make_flop_sim()
    solver = TS.Solver(cache=tmp_path / "turns", threads=2,
                       sizes={"turn": "66", "river": "75"})
    director = TS.StreetDirector(sim, BB, solver=solver, notify=lambda t: None)
    s = State(["Ah", "Qd"], history=BET_CALL)
    solve = director.sim_for(s)
    assert isinstance(solve, TS.StreetSolve) and solve.street == "turn"
    files = sorted(p.name for p in (tmp_path / "turns" / "30bb_SRP_BTN_vs_BB").iterdir())
    assert "Ks7d2c4h_b185-c.solve.json" in files
    # the drill's director: the opponent plays the turn solve
    d = flop_sims.SimDirector(sim, "BTN", 7, BB, random.Random(1))
    d.streets = director
    assert d.flop_move(s, sample=False) == ("raise", 600)
    # a new session reads it from disk (no solver needed)
    monkeypatch.setenv("TEXASSOLVER", str(tmp_path / "nowhere"))
    again = TS.Solver(cache=tmp_path / "turns")
    key = again.request(sim, FLOP + ["4h"], TS.next_spot(sim, s, "flop", BB), "turn")
    assert isinstance(again.get(key), TS.StreetSolve)


@pytest.mark.skipif(os.name == "nt", reason="the stand-in solver is a script")
def test_a_solve_that_takes_too_long_leaves_it_to_the_bots(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXASSOLVER", str(fake_solver(tmp_path, mode="SLEEP")))
    monkeypatch.setitem(TS.TIMEOUT_S, "turn", 1)
    solver = TS.Solver(cache=tmp_path / "turns", sizes={"turn": "66", "river": "75"})
    director = TS.StreetDirector(make_flop_sim(), BB, solver=solver)
    assert director.sim_for(State(["Ah", "Qd"], history=BET_CALL), wait=5) is None
    assert next(iter(solver.jobs.values()))["error"] == "timeout"


def test_no_solver_means_the_bots_play_the_turn(tmp_path, monkeypatch):
    monkeypatch.setenv("TEXASSOLVER", str(tmp_path / "missing"))
    monkeypatch.setattr(TS, "solver_installed", lambda: False)
    sim = make_flop_sim()
    director = TS.StreetDirector(sim, BB, solver=TS.Solver(cache=tmp_path / "turns"))
    s = State(["Ah", "Qd"], history=BET_CALL)
    assert director.sim_for(s) is None
    d = flop_sims.SimDirector(sim, "BTN", 7, BB, random.Random(1))
    assert d.flop_move(s, sample=False) is None             # no street solves at all
    d.streets = director
    assert d.flop_move(s, sample=False) is None             # solver missing: bots play
    flop = State(["Ah", "Qd"], street="flop", board=list(FLOP))
    assert d.flop_move(flop, sample=False) == ("raise", 185)   # the flop is unchanged


def test_river_follows_the_turn_line(tmp_path):
    sim = make_flop_sim()

    class Canned:
        """A solver whose turn solve is the canned one and that records the river ask."""
        def __init__(self, turn):
            self.turn, self.asked = turn, []

        def request(self, base, board, spot_in, street):
            self.asked.append((street, list(board), spot_in))
            return street

        def get(self, key, wait=0.0):
            return self.turn if key == "turn" else None

    cfg = tmp_path / "t.txt"
    spot = TS.next_spot(sim, State(["Qh", "Jh"], history=BET_CALL), "flop", BB)
    cfg.write_text(TS.config_text(spot, FLOP + ["4h"], {"turn": "66"}, 0.5, 2, "t.json"))
    (tmp_path / "t.json").write_text(json.dumps(raw_turn_dump()))
    turn = TS.StreetSolve(TS.convert(tmp_path / "t.json", cfg, sim, spot, "turn"), "turn")
    solver = Canned(turn)
    director = TS.StreetDirector(sim, BB, solver=solver)
    assert director.sim_for(State(["9h", "9d"], history=BET_CALL)) is turn
    river = State(["9h", "9d"], street="river", board=FLOP + ["4h", "9c"],
                  history=BET_CALL + [("turn", 1, "check", 0), ("turn", 0, "check", 0)])
    assert director.sim_for(river) is None          # (the canned solver has no river)
    street, board, spot_in = solver.asked[-1]
    assert street == "river" and board == FLOP + ["4h", "9c"]
    assert spot_in["line"] == "b185-c~c-c" and spot_in["pot"] == 930
    # IP checked back the turn with 99 only (the canned solve has no other IP hands)
    assert weight(spot_in["ranges"]["IP"], "9h9d") == 0.5


def test_your_hand_stays_in_after_a_line_the_solve_never_takes(tmp_path):
    sim = make_flop_sim()

    class Ask:
        def __init__(self):
            self.asked = []

        def request(self, base, board, spot_in, street):
            self.asked.append(spot_in)
            return street

        def get(self, key, wait=0.0):
            return None

    solver = Ask()
    # you (OOP) bet QhJd, which the solve never does: it stays in at KEEP_WEIGHT
    director = TS.StreetDirector(sim, BB, solver=solver, hero=(["Qh", "Jd"], "OOP"))
    director.sim_for(State(["Qh", "Jd"], history=BET_CALL))
    spot_in = solver.asked[-1]
    assert weight(spot_in["ranges"]["OOP"], "QhJd") == TS.KEEP_WEIGHT
    assert spot_in["line"] == "b185-c+QhJd"           # (its own cache entry)
    # a hand the solve does play that way is left as it is
    director = TS.StreetDirector(sim, BB, solver=solver, hero=(["Ah", "Qd"], "OOP"))
    director.sim_for(State(["Ah", "Qd"], history=BET_CALL))
    assert solver.asked[-1]["line"] == "b185-c"
    director.new_hand()
    assert director.solves == {} and director.lines == {}
