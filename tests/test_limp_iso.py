import numpy as np

from solver.limp_iso import build, expand, limp_range, load_equity


def test_expand():
    assert expand("22-44, A2s-A4s, KJo") == ["44", "33", "22", "A4s", "A3s", "A2s", "KJo"]


def test_chart_sense():
    names, E, W = load_equity()
    jam = build("CO", "UTG", 8, names, E, W, limp_range(names)).solve()
    at = dict(zip(names, jam))
    assert at["AA"] == 1 and at["A2s"] == 1 and at["72o"] == 0
    # tighter than first-in: the limper gets a good price and calls a lot
    freq = W.sum(1) / W.sum()
    assert 0.15 < float((jam * freq).sum()) < 0.38
