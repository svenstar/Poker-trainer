import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from solver.multiway_model import Model, check  # noqa: E402


def _table():
    wide = {h: 1.0 for h in ("AA", "KK", "QQ", "JJ", "TT", "99", "AKs", "AKo", "AQs", "KQs",
                             "76s", "72o", "T9s", "A5s")}
    tight = {h: 1.0 for h in ("QQ", "JJ", "TT", "AQs", "KQs", "AJs")}
    return {
        "UTG": {40.0: {"raise_29pct": wide}},
        "CO_UTGr": {40.0: {"call": tight}},
        "BTN_UTGr": {40.0: {"call": tight}},
        "BTN_UTGr_COc": {40.0: {"raise_51pct": {"AA": 1.0}}},
        "SB_UTGr_COc": {40.0: {"raise_80pct": {"KK": 1.0}}},
        "SB_UTGr_COc_BTNc": {40.0: {"raise_80pct": {"KK": 1.0}}},
        "BB_UTGr_COc": {40.0: {"call": {"76s": 1.0, "T9s": 1.0}, "raise_80pct": {"AA": 1.0}}},
        "BB_UTGr": {40.0: {"call": {"76s": 1.0, "T9s": 1.0, "QQ": 1.0}}},
    }


def _model():
    # an all-equal three-way table keeps the test fast; the real one is built by equity3.py
    eq3 = np.full((169, 169, 169), 1 / 3, dtype=np.float32)
    return Model(40.0, table=_table(), eq3=eq3)


def test_ranges_and_sizes():
    m = _model()
    r, size = m.open_range("UTG")
    assert size == 2.01 and r[m.idx["AA"]] == 1 and r[m.idx["32o"]] == 0
    assert abs(m.aggr("SB_UTGr_COc") - 6 / 1326) < 1e-9


def test_overcall_values():
    m = _model()
    ev, info = m.vs_open_caller("BTN", "UTG", "CO")
    assert info["ip"] and 0 < info["squeezed"] < 0.02 and 0 < info["bb_calls"] < 1
    # equal three-way equity: realisation alone ranks the hands; strong beats junk
    assert ev[m.idx["AA"]] > ev[m.idx["72o"]]
    two = m.vs_open_two_callers("UTG", "CO", "BTN")
    assert two.shape == (169,) and two[m.idx["AA"]] > two[m.idx["72o"]]


def test_check_runs():
    rows = check(_model())
    assert {r[0] for r in rows} == {"BB_UTGr", "BB_UTGr_COc"}
    assert all(0 <= r[3] <= 1 for r in rows)
