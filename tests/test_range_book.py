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
    assert R.classify("BB_HJr_COc")[2] == "vs HJ open, CO calls"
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


def test_leak_families(tmp_path):
    import json
    import range_book as rb
    f = tmp_path / "leak_map.json"
    f.write_text(json.dumps({"top": [
        {"rank": 1, "depth_band": "20-30", "hero_position": "HJ", "situation": "vs open",
         "opener_positions": ["UTG"], "decisions": 30, "mistakes": 5,
         "direction": {"too loose (call)": 3, "too tight": 1}},
        {"rank": 2, "depth_band": "&lt;10", "hero_position": "CO", "situation": "first in",
         "opener_positions": [], "decisions": 11, "mistakes": 2, "direction": {}},
        {"rank": 3, "depth_band": "60+", "hero_position": "SB", "situation": "SB first in",
         "opener_positions": [], "decisions": 8, "mistakes": 6, "direction": {}},
        {"rank": 4, "depth_band": "20-30", "hero_position": "BB", "situation": "something new",
         "opener_positions": [], "decisions": 1, "mistakes": 1, "direction": {}}]}))
    leaks = rb.load_leaks(f)
    assert [lk["p"] for lk in leaks] == ["HJ", "CO", "SB"]          # unknown situation skipped
    assert leaks[0]["s"] == "Vs open" and (leaks[0]["lo"], leaks[0]["hi"]) == (20, 30)
    assert leaks[0]["label"].endswith("mostly too loose (call)")
    assert leaks[1]["hi"] < 10 and leaks[2]["s"] == "First in" and leaks[2]["hi"] >= 1000
    assert leaks[0]["w"] > leaks[1]["w"] > leaks[2]["w"]


def test_page_with_leaks(tmp_path):
    import range_book as rb
    table = {"CO": {15.0: {"raise_29pct": {"AA": 1.0}}, 40.0: {"raise_29pct": {"AA": 1.0}}}}
    leaks = [{"rank": 1, "label": "CO first in at <10 bb", "lo": 0.0, "hi": 9.99,
              "s": "First in", "p": "CO", "v": [], "w": 10}]
    out = tmp_path / "rb.html"
    rb.write_page(table, out, leaks=leaks)
    page = out.read_text()
    assert "My leaks" in page and "__LEAKS__" not in page
    assert leaks[0]["lo"] == leaks[0]["hi"] == 15.0          # no charts under 10 bb: nearest


def test_extra_leak():
    import range_book
    L = range_book.extra_leak("Vs limp|6-12|CO,BTN|Jam over a loose limper")
    assert L["s"] == "Vs limp" and L["p"] == ["CO", "BTN"] and (L["lo"], L["hi"]) == (6, 12)
    assert range_book.extra_leak("vs limp|<10||")["p"] == range_book.POSITIONS


def test_page_has_transitions(tmp_path):
    import range_book
    out = tmp_path / "rb.html"
    range_book.write_page(range_book.load_table(), out)
    html = out.read_text(encoding="utf-8")
    assert "function buildLadder" in html and "Late-position battles" in html


def test_50bb_hidden_by_default(tmp_path):
    import range_book
    t = range_book.load_table()
    out = tmp_path / "rb.html"
    range_book.write_page(t, out)
    assert '"50":{' not in out.read_text(encoding="utf-8")
    range_book.write_page(t, out, hide=())
    assert '"50":{' in out.read_text(encoding="utf-8")


def test_multiway_situations():
    import range_book as R
    assert R.classify("BB_COr_BTNc") == ("Vs open + caller", "BB", "vs CO open, BTN calls")
    assert R.classify("CO_COr_BTNc_BBr") == ("Vs squeeze", "CO", "vs BB squeeze (BTN called)")
