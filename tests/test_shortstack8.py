"""Tests for solver/shortstack8.py (8-max short-stack charts, BB ante) and its charts."""

import contextlib
import io
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from solver import pushfold, shortstack8 as s8  # noqa: E402
from solver.import_ranges8 import load_folder  # noqa: E402

NAMES, E, W = s8.load_equity()
IDX = {n: i for i, n in enumerate(NAMES)}


def test_blind_vs_blind_matches_heads_up_nash():
    # Without an ante, folded to the SB it's the heads-up push/fold game: same answer as
    # solver/pushfold.py (SB jams ~58% at 10 bb, BB calls ~37.5%).
    g = s8.Game(10, NAMES, E, W, opens=False, limps=False, ante=0).solve(1500)
    st = g.average()
    p, q, _ = pushfold.solve(E, W, 10.0, 1500)
    assert abs(s8.share(g, st["SB"][:, 1]) - (p * g.freq).sum()) < 0.005
    assert abs(s8.share(g, st["BB_SBa"][:, 1]) - (q * g.freq).sum()) < 0.005


def test_full_game_converges_and_looks_sane():
    g = s8.Game(10, NAMES, E, W).solve(1500)
    assert max(g.exploitability().values()) < 0.5        # milli-bb per hand
    st = g.average()
    jam = {p: s8.share(g, st[p][:, g.nodes[p].index("allin")]) for p in s8.POS[:7]}
    # wider every seat closer to the button
    order = [jam[p] for p in s8.POS[:6]]
    assert order == sorted(order)
    assert st["UTG"][IDX["AA"]][0] < 0.01 and st["UTG"][IDX["72o"]][0] > 0.99
    # the BB calls a SB jam wider than an UTG jam
    assert s8.share(g, st["BB_SBa"][:, 1]) > s8.share(g, st["BB_UTGa"][:, 1])


def test_charts_in_my_ranges_cover_every_depth():
    with contextlib.redirect_stdout(io.StringIO()):
        table = load_folder(ROOT / "my_ranges")
    for d in range(3, 15):
        assert "allin" in table["UTG"][float(d)]
        assert "call" in table["BB_SBa"][float(d)]
        assert "call" in table["BTN_COa"][float(d)]
    assert "call" in table["SB"][12.0] or "raise_2bb" in table["SB"][12.0]
    # each hand's actions add up to at most 100%
    for spot, depths in table.items():
        for d, acts in depths.items():
            if d <= 14:
                for h in NAMES:
                    assert sum(a.get(h, 0) for a in acts.values()) <= 1.001, (spot, d, h)


def test_written_files_round_away_tiny_mixes(tmp_path):
    g = s8.Game(8, NAMES, E, W, opens=False, limps=False).solve(300)
    files = s8.write(g, tmp_path, 8)
    assert "UTG@8__allin.txt" in files
    text = (tmp_path / "UTG@8__allin.txt").read_text()
    assert "AA" in text.split(",")
    freqs = [float(x.split(":")[1]) for x in text.strip().split(",") if ":" in x]
    assert all(f >= s8.MIN_SHOW for f in freqs)
    assert np.isfinite(freqs).all()


def test_three_way_equities_if_built():
    from solver import equity3
    eq = equity3.load(build_if_missing=False)
    if eq is None:
        return       # not built on this machine (python solver/equity3.py)
    aa, kk, qq = IDX["AA"], IDX["KK"], IDX["QQ"]
    # AA vs KK vs QQ: about 66.5% / 17.5% / 16%
    assert abs(eq[aa, kk, qq] - 0.665) < 0.015 and abs(eq[qq, aa, kk] - 0.16) < 0.015
    assert abs(eq[aa, kk, qq] + eq[kk, aa, qq] + eq[qq, aa, kk] - 1) < 0.002
