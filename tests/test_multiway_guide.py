import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import multiway_guide as mg  # noqa: E402


def test_compress_runs():
    assert mg.compress(["AA", "KK", "QQ", "99"]) == "QQ+ 99"
    assert mg.compress(["55", "44", "33", "22"]) == "55-22"
    assert mg.compress(["AKs", "AQs", "AJs", "KQs", "AKo"]) == "AJs+ KQs AKo"
    assert mg.compress(["K9s", "K8s", "K7s", "K5s"]) == "K9s-K7s K5s"
    assert mg.compress([]) == "nothing"


def _table():
    return {
        "BTN_UTGr_COc": {40.0: {"raise_51pct": {"AA": 1.0, "KK": 1.0, "AKs": 0.5}}},
        "BTN_UTGr_HJc": {40.0: {"raise_51pct": {"AA": 1.0, "KK": 0.6}}},
        "BB_COr_BTNc": {40.0: {"call": {"72o": 1.0}, "raise_80pct": {"AA": 1.0}}},
        "CO_COr_BTNc_SBr": {40.0: {"allin": {"AA": 1.0}, "call": {"QQ": 1.0}}},
        "CO_COr_SBr": {40.0: {"call": {"QQ": 1.0, "JJ": 1.0}, "allin": {"AA": 1.0}}},
        "CO": {40.0: {"raise_29pct": {"AA": 1.0, "QQ": 1.0, "JJ": 1.0, "72o": 1.0}}},
        "BTN_UTGr": {40.0: {"call": {"AA": 1.0}}},
    }


def test_spot_families():
    t = _table()
    voc = mg.vs_open_caller(t, 40.0)
    assert sorted(voc["BTN"]["early"]) == ["BTN_UTGr_COc", "BTN_UTGr_HJc"]
    assert voc["BB"]["late"] == ["BB_COr_BTNc"]
    assert mg.opener_vs_squeeze(t, 40.0) == {"CO": ["CO_COr_BTNc_SBr"]}


def test_average_and_rules():
    t = _table()
    acc = mg.average(t, ["BTN_UTGr_COc", "BTN_UTGr_HJc"], 40.0)
    assert acc["Squeeze"]["AA"] == 1.0 and abs(acc["Squeeze"]["KK"] - 0.8) < 1e-9
    sq, mixed, *_ = mg.summary(acc, ("Squeeze", "All-in"))
    assert sq == ["AA", "KK"] and mixed == []        # AKs at 25% is a fold
    rule = mg.caller_rule(mg.average(t, ["BB_COr_BTNc"], 40.0))
    assert "Squeeze (or jam):</b> AA" in rule and "72o" in rule


def test_write_page(tmp_path):
    out = tmp_path / "g.html"
    n, size = mg.write_page(_table(), out)
    page = out.read_text()
    assert n == 1 and size > 1000
    assert "CO opened, a caller, then a squeeze" in page
    assert "You keep" in page and "versus a heads-up 3-bet" in page
    assert "Rules of thumb" in page
    assert not any(k in page for k in ("__BODY__", "__TABS__", "__SUMMARY__", "__RULES__"))


def test_write_page_with_model(tmp_path):
    import numpy as np
    from solver.multiway_model import Model
    t = _table()
    t["UTG"] = {40.0: {"raise_29pct": {"AA": 1.0, "KK": 1.0, "72o": 1.0}}}
    t["CO_UTGr"] = {40.0: {"call": {"QQ": 1.0, "JJ": 1.0}}}
    t["HJ_UTGr"] = {40.0: {"call": {"TT": 1.0}}}
    eq3 = np.full((169, 169, 169), 1 / 3, dtype=np.float32)
    out = tmp_path / "g.html"
    mg.write_page(t, out, model=lambda d: Model(d, table=t, eq3=eq3))
    page = out.read_text()
    assert "Model charts" in page and "BTN vs an early opener" in page
    assert "two callers (model)" in page
