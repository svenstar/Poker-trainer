"""Opponent types per tournament from GG hand histories."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hand_history as H  # noqa: E402
import player_types as P  # noqa: E402

SAMPLE = Path(__file__).resolve().parent / "data" / "gg_sample.txt"


def hands():
    return H.parse(SAMPLE.read_text(encoding="utf-8"))


def test_invested_counts_blinds_raises_and_returns():
    h1, h2, h3 = hands()
    assert H.parse(SAMPLE.read_text())[0].returned == {"ee55": 500}
    assert P.invested(h1, "ee55") == 125 + 1000 - 500
    assert P.invested(h2, "Hero") == 7875 and P.invested(h2, "aa11") == 1125
    assert P.invested(h3, "Hero") == 12000     # SB 500 + call 11,375 + ante 125


def test_profiles_and_types():
    prof = P.profiles(hands())
    cc = prof[("555", "cc33")]
    assert cc.hands == 3 and cc.vpip == 1 and cc.pfr == 0
    assert cc.shown == [("KQs", "calls", "CO")]
    aa = prof[("555", "aa11")]
    assert aa.pfr == 1 and aa.shown[0][0] == "AKo"
    assert P.Profile("1", "x", hands=5).kind == "Unknown"
    assert P.Profile("1", "x", hands=40, vpip=4, pfr=3).kind == "Nit"
    assert P.Profile("1", "x", hands=40, vpip=9, pfr=7).kind == "Reg"
    assert P.Profile("1", "x", hands=40, vpip=20, pfr=4, limp=8).kind == "Passive"
    assert P.Profile("1", "x", hands=40, vpip=18, pfr=14).kind == "Wild"
    # A weak hand shown after an early open types a player even with few hands seen.
    assert P.Profile("1", "x", hands=4, vpip=2, pfr=2, loose_shows=1).kind == "Wild"


def test_loose_showdown_detected():
    text = SAMPLE.read_text().replace("cc33: calls 7,750", "cc33: calls 7,750").replace(
        "aa11: raises 10,875 to 11,875 and is all-in", "aa11: raises 10,875 to 11,875 and is all-in"
    ).replace("aa11: shows [Ah Kc]", "aa11: shows [7h 2c]")
    prof = P.profiles(H.parse(text))
    assert prof[("555", "aa11")].loose_shows == 0    # 72o jammed at 12 bb: standard when short
    deep = text.replace("Seat 1: aa11 (12,000 in chips)", "Seat 1: aa11 (30,000 in chips)")
    deep = deep.replace("aa11: raises 10,875 to 11,875 and is all-in",
                        "aa11: raises 28,875 to 29,875 and is all-in")
    assert P.profiles(H.parse(deep))[("555", "aa11")].loose_shows == 1   # 72o jammed at 30 bb


def test_report_runs():
    text = P.report(hands())
    assert "| Type | Profiles |" in text and "| Unknown |" in text
