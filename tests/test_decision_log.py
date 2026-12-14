"""The decision log: recording, the per-spot report, Drill my leaks weights, GG import."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import decision_log as D  # noqa: E402
import hand_history as H  # noqa: E402

SAMPLE = Path(__file__).resolve().parent / "data" / "gg_sample.txt"


def fill(path):
    for k in range(10):   # BB vs open at 15 bb: 3 of 10 right
        D.record("Drill", "preflop", "Vs open", "BB", 15, "K9o", "Fold", "Call", k < 3, path=path)
    for k in range(10):   # BTN first in at 30 bb: 9 of 10 right
        D.record("Play", "preflop", "Unopened", "BTN", 30, "Q8s", "Raise", "Raise", k < 9,
                 path=path)


def test_record_and_summarize(tmp_path):
    p = tmp_path / "log.jsonl"
    fill(p)
    recs = D.load(p)
    assert len(recs) == 20 and recs[0]["spot"] == "Vs open"
    rows = D.summarize(recs)
    assert rows[0]["spot"] == "Vs open · BB · 10-25 bb" and rows[0]["acc"] == 0.3
    assert rows[0]["missed"] == ["K9o"]
    assert rows[1]["spot"] == "Unopened · BTN · 25-50 bb"


def test_drill_my_leaks_prefers_weak_spots(tmp_path):
    p = tmp_path / "log.jsonl"
    fill(p)
    rng = random.Random(1)
    weak = sum(D.keep("Vs open", "BB", 15, rng, p) for _ in range(2000))
    strong = sum(D.keep("Unopened", "BTN", 30, rng, p) for _ in range(2000))
    unseen = sum(D.keep("Vs 3-bet", "CO", 40, rng, p) for _ in range(2000))
    assert weak == 2000 and strong < 600 and strong < unseen < weak


def test_empty_log_keeps_everything(tmp_path):
    p = tmp_path / "none.jsonl"
    assert D.keep("Vs open", "BB", 15, random.Random(0), p)
    assert "Nothing logged yet" in D.report(D.load(p))


def test_report(tmp_path):
    p = tmp_path / "log.jsonl"
    fill(p)
    text = D.report(D.load(p))
    assert "Vs open · BB · 10-25 bb | 10 | 30%" in text and "| Drill | 10 | 30% |" in text


def test_gg_spots_go_in_once(tmp_path):
    p = tmp_path / "log.jsonl"
    spots = H.review(H.parse(SAMPLE.read_text(encoding="utf-8")))
    assert H.log_spots(spots, p) == 3
    assert H.log_spots(spots, p) == 0     # the same hands again: skipped
    recs = D.load(p)
    assert {r["ref"] for r in recs} == {"gg:TM1000000001", "gg:TM1000000002", "gg:TM1000000003"}
    assert sum(r["right"] for r in recs) == 1 and all(r["src"] == "gg" for r in recs)


def test_report_text_aligns_columns(tmp_path):
    p = tmp_path / "log.jsonl"
    fill(p)
    text = D.report_text(D.load(p))
    assert "|" not in text and "WEAKEST SPOTS" in text
    assert any(line.startswith("Vs open · BB · 10-25 bb") for line in text.splitlines())


def test_depth_bands():
    assert [D.band(d) for d in (2.5, 10, 15, 30, 80, None)] == [
        "under 10 bb", "under 10 bb", "10-25 bb", "25-50 bb", "50+ bb", "?"]
