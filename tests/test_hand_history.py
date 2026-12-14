"""GGPoker hand-history import and the push/fold review."""
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hand_history as H  # noqa: E402

SAMPLE = Path(__file__).resolve().parent / "data" / "gg_sample.txt"


def hands():
    return H.parse(SAMPLE.read_text(encoding="utf-8"))


def test_parse_header_seats_and_actions():
    hs = hands()
    assert [h.id for h in hs] == ["TM1000000001", "TM1000000002", "TM1000000003"]
    h = hs[1]
    assert (h.tournament, h.level, h.sb, h.bb, h.ante) == ("555", 12, 500, 1000, 125)
    assert h.button == 5 and h.max_seats == 6
    assert h.stacks["Hero"] == 7875 and h.cards == ["7d", "2c"]
    assert h.blinds == {"ee55": "SB", "aa11": "BB"}
    jam = next(a for a in h.actions if a.name == "Hero")
    assert jam.act == "raises" and jam.to == 7750 and jam.allin
    assert h.board == ["Kd", "5h", "3c", "9s", "Ac"]
    assert h.shown["cc33"] == ["Ks", "Qs"] and h.collected["cc33"] == 17750
    assert hs[2].bounties == {"Hero": 7.5}


def test_positions_follow_the_button():
    h = hands()[0]
    assert h.order() == ["aa11", "bb22", "Hero", "cc33", "dd44", "ee55"]
    assert h.positions()["Hero"] == "CO" and h.positions()["ee55"] == "BB"


def test_spots_are_graded():
    spots = {s.hand.id: s for s in H.review(hands())}
    fold_a9 = spots["TM1000000001"]
    assert fold_a9.kind == "jam" and fold_a9.played == "fold" and fold_a9.combo == "A9o"
    assert fold_a9.gain_chips > 0 and fold_a9.loss_bb > 0.5      # A9o is a jam at 8 bb
    jam_72 = spots["TM1000000002"]
    assert jam_72.played == "jam" and jam_72.gain_chips < 0 and jam_72.loss_bb > 0.5
    call_qq = spots["TM1000000003"]
    assert call_qq.kind == "call" and call_qq.villain == "aa11" and call_qq.played == "call"
    assert call_qq.loss_bb == 0.0


def test_icm_verdicts_with_payouts():
    spots = H.review(hands(), payouts=[500, 300, 200, 100])
    assert all(s.gain_icm is not None for s in spots)
    text = H.report(hands(), spots, [500, 300, 200, 100])
    assert "ICM says" in text and "TM1000000002" in text


def test_zip_and_folder_import(tmp_path):
    z = tmp_path / "GG-export.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(SAMPLE, "GG20261201 - Bounty Hunters Sample.txt")
    texts = H.read_paths([z, SAMPLE.parent])
    assert sum(len(H.parse(t)) for t in texts) == 6
