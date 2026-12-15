"""The range browser / range book (range_book.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import range_book as R  # noqa: E402


def test_classify():
    assert R.classify("CO") == ("First in", "CO", "First in")
    assert R.classify("BB_BTNr") == ("Vs open", "BB", "vs BTN open")
    assert R.classify("CO_COr_BTNr") == ("Vs 3-bet", "CO", "vs BTN 3-bet")
    assert R.classify("SB_BTNa") == ("Vs jam", "SB", "vs BTN jam")
    assert R.classify("CO_COr_BBa") == ("Vs 3-bet jam", "CO", "vs BB 3-bet jam")
    assert R.classify("BB_SBc") == ("Vs limp", "BB", "vs SB limp")
    assert R.classify("BB_HJr_COc")[2] == "HJ opens, CO calls"
    assert R.classify("UTG_UTGr_UTG1r_UTGr_UTG1a")[2] == \
        "UTG opens, UTG1 3-bets, UTG 4-bets, UTG1 jams"
    assert R.classify("bb_vs_raise") is None


def test_chart_mix_and_fold():
    acts = {"raise_29pct": {"AA": 1.0, "A5s": 0.5}, "allin": {"A5s": 0.25}}
    ch = R.chart(acts, "CO")
    labels = [a[0] for a in ch["actions"]]
    assert labels[0] == "Open to 2 bb" and "All-in" in labels and labels[-1] == "Fold"
    assert ch["cells"]["AA"] == [("Open to 2 bb", 1.0)]
    assert dict(ch["cells"]["A5s"]) == {"Open to 2 bb": 0.5, "All-in": 0.25, "Fold": 0.25}
    assert dict(ch["cells"]["72o"]) == {"Fold": 1.0}
    assert abs(ch["range"] - (6 + 4 * 0.75) / 1326) < 1e-9
    assert abs(sum(a[2] for a in ch["actions"]) - 1.0) < 1e-9


def test_grid_is_13_by_13_with_169_types():
    g = R.hand_grid()
    flat = [h for row in g for h in row]
    assert len(g) == 13 and len(set(flat)) == 169
    assert g[0][1] == "AKs" and g[1][0] == "AKo"
    assert sum(R.combos(h) for h in flat) == 1326


def test_page_from_the_shipped_ranges(tmp_path):
    table = R.load_table()
    n, size = R.write_page(table, tmp_path / "book.html")
    text = (tmp_path / "book.html").read_text()
    assert n > 300 and "Preflop range book" in text and "__DATA__" not in text
    idx = R.index(table, R.MAIN)
    assert 40.0 in idx and "CO" in idx[40.0]["First in"]


def test_page_has_the_quiz(tmp_path):
    table = {"CO": {40.0: {"raise_29pct": {"AA": 1.0, "A5s": 0.5}}}}
    R.write_page(table, tmp_path / "book.html")
    text = (tmp_path / "book.html").read_text()
    assert "const HI = 0.7, LO = 0.3;" in text and 'id="quiz"' in text
    assert "function quirk(c, h)" in text and "rbq2_stats" in text


def test_reach_after_your_open():
    table = {"CO": {40.0: {"raise_29pct": {"AA": 1.0, "A5s": 0.5}, "allin": {"22": 1.0}}},
             "CO_COr_BTNa": {40.0: {"call": {"AA": 1.0}}}}
    rc = R.reach(table, "CO_COr_BTNa", 40.0)
    assert rc["AA"] == 1.0 and rc["A5s"] == 0.5 and rc["22"] == 0.0 and rc["72o"] == 0.0
    assert R.reach(table, "BB_BTNr", 40.0) is None


def test_audit_flags_order_and_position():
    import range_audit as A
    table = {"UTG": {20.0: {"raise_29pct": {"AA": 1.0, "A2s": 1.0, "KK": 1, "QQ": 1, "JJ": 1, "AKo": 1}}},
             "CO": {20.0: {"raise_29pct": {"AA": 1.0}}}}
    out = A.audit(table)
    assert any("A2s plays 100% but the better A3s 0%" in t for _, t in out["order"])
    assert any("CO opens" in t for _, t in out["position"])
    assert not out["sums"]
