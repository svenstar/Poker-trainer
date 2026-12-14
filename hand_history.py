"""Import your own GGPoker tournament hand histories and review the push/fold spots.

GGPoker (PokerCraft) exports hands as text files, one hand after another, PokerStars
style ("Poker Hand #TM...: Tournament #..., ..."). PokerCraft's "Download hand history"
gives a .zip of those files; pass the .zip, a folder or the .txt files.

    python hand_history.py ~/Downloads/GG-hands.zip
    python hand_history.py hands/ --max-bb 20 --out review.md
    python hand_history.py ft.txt --payouts 30,20,14,10,8,7,6,5,4   # final table: ICM too
    python hand_history.py GG-hands.zip --log    # also into the trainer's My report

For every hand you were dealt into, the review shows your position, effective stack in big
blinds and what you did preflop. Two kinds of spots are graded against the push/fold
equilibrium (icm_study.solve_jam / solve_call, exact hand-vs-range equities):

  * first in (everyone folded to you) with an effective stack up to --max-bb: jam or fold;
  * facing a single all-in with everyone else folded: call or fold.

They're graded in chip EV, and also under ICM when --payouts are given (the prize money
for the places still to be paid: at a final table, the table's own stacks are the whole
tournament). A play that loses more than 0.1 bb (chip EV) against the equilibrium is
listed as a mistake, biggest first.
"""

import argparse
import io
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import icm_study as I

HEADER = re.compile(
    r"^Poker Hand #(?P<id>\S+?): Tournament #(?P<tid>\d+), (?P<name>.*?) Hold'em No Limit"
    r" - Level\s*(?P<level>\d+)\((?P<sb>[\d,.]+)/(?P<bb>[\d,.]+)(?:\((?P<ante>[\d,.]+)\))?\)"
    r" - (?P<time>.+)$")
TABLE = re.compile(r"^Table '(?P<table>[^']*)' (?P<max>\d+)-max Seat #(?P<button>\d+) is the button")
SEAT = re.compile(r"^Seat (?P<seat>\d+): (?P<name>.+?) \((?P<stack>[\d,.]+) in chips\)")
POST = re.compile(r"^(?P<name>.+?): posts (?P<what>the ante|small blind|big blind) (?P<amt>[\d,.]+)")
DEALT = re.compile(r"^Dealt to (?P<name>.+?) \[(?P<cards>[2-9TJQKA][cdhs] [2-9TJQKA][cdhs])\]")
ACTION = re.compile(
    r"^(?P<name>.+?): (?P<act>folds|checks|calls|bets|raises)"
    r"(?: (?P<amt>[\d,.]+))?(?: to (?P<to>[\d,.]+))?(?P<allin> and is all-in)?\s*$")
SHOWS = re.compile(r"^(?P<name>.+?): shows \[(?P<cards>[^\]]+)\]")
UNCALLED = re.compile(r"^Uncalled bet \((?P<amt>[\d,.]+)\) returned to (?P<name>.+)$")
COLLECTED = re.compile(r"^(?P<name>.+?) collected (?P<amt>[\d,.]+) from (?:side |main )?pot")
STREET = re.compile(r"^\*\*\* (?P<street>FLOP|TURN|RIVER|FIRST FLOP|SECOND FLOP) \*\*\*.*?"
                    r"\[(?P<cards>[^\]]+)\](?: \[(?P<card>[^\]]+)\])?")
BOUNTY = re.compile(r"^(?P<name>.+?) wins? (?:the )?\$(?P<amt>[\d,.]+).*bount", re.I)


def _num(s):
    return float(s.replace(",", "")) if s else 0.0


@dataclass
class Action:
    street: str
    name: str
    act: str        # folds / checks / calls / bets / raises
    amount: float   # chips added (calls, bets) or the raise size
    to: float       # raises: the total bet
    allin: bool


@dataclass
class Hand:
    id: str
    tournament: str
    name: str
    level: int
    sb: float
    bb: float
    ante: float
    time: str
    table: str = ""
    max_seats: int = 0
    button: int = 0
    seats: list = field(default_factory=list)     # [(seat, name, stack)] in seat order
    posts: dict = field(default_factory=dict)     # name -> chips posted (blinds + ante)
    antes: dict = field(default_factory=dict)     # name -> ante
    blinds: dict = field(default_factory=dict)    # name -> "SB" / "BB"
    hero: str = "Hero"
    cards: list = field(default_factory=list)     # the hero's hole cards
    actions: list = field(default_factory=list)
    board: list = field(default_factory=list)
    shown: dict = field(default_factory=dict)     # name -> [cards]
    collected: dict = field(default_factory=dict)
    returned: dict = field(default_factory=dict)  # name -> uncalled bet given back
    bounties: dict = field(default_factory=dict)  # name -> $ won in bounties
    text: str = ""

    @property
    def stacks(self):
        return {n: s for _, n, s in self.seats}

    def order(self):
        """Names in preflop action order: the first to act first, the big blind last."""
        by_seat = sorted(self.seats)
        names = [n for _, n, _ in by_seat]
        bb = next((n for n, b in self.blinds.items() if b == "BB"), None)
        if bb is None:   # (no big blind posted: start after the button)
            k = next((i for i, (s, _, _) in enumerate(by_seat) if s == self.button), 0)
            k = (k + 3) % len(names)
        else:
            k = (names.index(bb) + 1) % len(names)
        return names[k:] + names[:k]

    def positions(self):
        order = self.order()
        return dict(zip(order, I.positions(len(order))))


def parse(text):
    """Every hand in a GGPoker hand-history text (tournaments; cash hands are skipped)."""
    hands, cur, street = [], None, "preflop"
    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        m = HEADER.match(line)
        if m:
            cur = Hand(m["id"], m["tid"], m["name"], int(m["level"]), _num(m["sb"]),
                       _num(m["bb"]), _num(m["ante"]), m["time"].strip())
            hands.append(cur)
            street = "preflop"
            cur.text = line + "\n"
            continue
        if cur is None:
            continue
        cur.text += line + "\n"
        if not line:
            continue
        if line.startswith("*** SUMMARY"):
            street = "summary"
            continue
        if street == "summary":
            continue
        if (m := TABLE.match(line)):
            cur.table, cur.max_seats, cur.button = m["table"], int(m["max"]), int(m["button"])
        elif (m := SEAT.match(line)):
            cur.seats.append((int(m["seat"]), m["name"], _num(m["stack"])))
        elif (m := POST.match(line)):
            amt = _num(m["amt"])
            cur.posts[m["name"]] = cur.posts.get(m["name"], 0.0) + amt
            if m["what"] == "the ante":
                cur.antes[m["name"]] = cur.antes.get(m["name"], 0.0) + amt
            else:
                cur.blinds[m["name"]] = "SB" if m["what"] == "small blind" else "BB"
        elif (m := DEALT.match(line)):
            cur.hero, cur.cards = m["name"], m["cards"].split()
        elif (m := STREET.match(line)):
            street = m["street"].split()[-1].lower()
            cur.board = (m["cards"].split() + (m["card"].split() if m["card"] else []))
        elif (m := ACTION.match(line)):
            cur.actions.append(Action(street, m["name"], m["act"], _num(m["amt"]),
                                      _num(m["to"]), bool(m["allin"])))
        elif (m := SHOWS.match(line)):
            cur.shown[m["name"]] = m["cards"].split()
        elif (m := UNCALLED.match(line)):
            cur.returned[m["name"]] = cur.returned.get(m["name"], 0.0) + _num(m["amt"])
        elif (m := COLLECTED.match(line)):
            cur.collected[m["name"]] = cur.collected.get(m["name"], 0.0) + _num(m["amt"])
        elif (m := BOUNTY.match(line)):
            cur.bounties[m["name"]] = cur.bounties.get(m["name"], 0.0) + _num(m["amt"])
    return [h for h in hands if h.seats]


def read_paths(paths):
    """The text of every hand-history file in paths (.txt files, folders, .zip exports)."""
    out = []
    for p in map(Path, paths):
        if p.is_dir():
            out += read_paths(sorted(q for q in p.rglob("*") if q.suffix.lower() in (".txt", ".zip")))
        elif p.suffix.lower() == ".zip":
            with zipfile.ZipFile(p) as z:
                for name in sorted(z.namelist()):
                    if name.lower().endswith(".txt"):
                        out.append(io.TextIOWrapper(z.open(name), encoding="utf-8-sig",
                                                    errors="replace").read())
        else:
            out.append(p.read_text(encoding="utf-8-sig", errors="replace"))
    return out


# ------------------------------------------------------------------ the push/fold review

@dataclass
class Spot:
    hand: Hand
    kind: str           # "jam" (first in) or "call" (facing one all-in)
    pos: str
    eff_bb: float
    played: str         # "jam" / "fold" / "call" / "other" (a smaller raise, a limp)
    combo: str          # e.g. "AJo"
    gain_chips: float   # equilibrium EV of jamming / calling minus folding, in bb
    gain_icm: float = None   # the same in dollars under ICM (with --payouts)
    villain: str = ""

    @property
    def right(self):
        return "jam" if self.kind == "jam" else "call"

    @property
    def best(self):
        g = self.gain_icm if self.gain_icm is not None else self.gain_chips
        return self.right if g > 0 else "fold"

    @property
    def loss_bb(self):
        """Chip EV lost against the equilibrium play (0 when the play was right)."""
        did = self.played == self.right
        g = self.gain_chips
        return 0.0 if (did and g >= 0) or (not did and g <= 0) else abs(g)


def preflop_spot(h):
    """(kind, villain) when the hero's first preflop decision is a push/fold spot."""
    if not h.cards:
        return None
    pre = [a for a in h.actions if a.street == "preflop"]
    before = []
    for a in pre:
        if a.name == h.hero:
            break
        before.append(a)
    else:
        return None
    raises = [a for a in before if a.act in ("raises", "bets")]
    calls = [a for a in before if a.act == "calls"]
    if not raises and not calls:
        return "jam", None
    if len(raises) == 1 and raises[0].allin and not calls:
        return "call", raises[0].name
    if len(calls) == 1 and calls[0].allin and not raises:   # a short blind's all-in call
        return "call", calls[0].name
    return None


def table_for_solver(h):
    """Stacks in bb in preflop order (the big blind last), with every ante put on the big
    blind so the solver's big-blind-ante model sees the same dead money; and that ante."""
    order = h.order()
    st = h.stacks
    bb_name = order[-1]
    total_ante = sum(h.antes.values())
    stacks = []
    for n in order:
        s = st[n] - h.antes.get(n, 0.0)
        if n == bb_name:
            s += total_ante
        stacks.append(max(s, 0.0) / h.bb)
    return order, stacks, total_ante / h.bb


def review_hand(h, max_bb=25.0, payouts=None):
    sp = preflop_spot(h)
    if sp is None:
        return None
    kind, villain = sp
    order, stacks, ante = table_for_solver(h)
    if len(order) < 2 or h.hero not in order:
        return None
    hero = order.index(h.hero)
    if kind == "jam" and hero == len(order) - 1:
        return None   # folded to the big blind: nothing to decide
    if kind == "call" and villain not in order:
        return None
    raw = h.stacks
    if kind == "jam":
        others = [raw[n] for n in order[hero + 1:]]
        eff = min(raw[h.hero], max(others)) if others else raw[h.hero]
    else:
        eff = min(raw[h.hero], raw[villain])
    eff_bb = eff / h.bb
    if eff_bb > max_bb or eff_bb <= 0:
        return None
    first = next(a for a in h.actions if a.street == "preflop" and a.name == h.hero)
    if kind == "jam":
        played = "fold" if first.act == "folds" else "jam" if first.allin or (
            first.act == "raises" and first.to >= 0.9 * raw[h.hero]) else "other"
    else:
        played = "fold" if first.act == "folds" else "call" if first.act in ("calls", "raises") else "other"
    combo = I.hand_class(*h.cards)
    saved = I.ANTE
    I.ANTE = ante
    try:
        if kind == "jam":
            res = I.solve_jam(stacks, I.chips_value, hero)
            gain_c = res["gain"][combo]
            gain_i = (I.solve_jam(stacks, I.icm_value(payouts), hero)["gain"][combo]
                      if payouts else None)
        else:
            j = order.index(villain)
            res = I.solve_call(stacks, I.chips_value, j, hero)
            gain_c = res["gain"][combo]
            gain_i = (I.solve_call(stacks, I.icm_value(payouts), j, hero)["gain"][combo]
                      if payouts else None)
    finally:
        I.ANTE = saved
    return Spot(h, kind, h.positions()[h.hero], eff_bb, played, combo, gain_c, gain_i,
                villain or "")


def review(hands, max_bb=25.0, payouts=None):
    spots = []
    for h in hands:
        s = review_hand(h, max_bb, payouts)
        if s is not None:
            spots.append(s)
    return spots


def report(hands, spots, payouts=None):
    """A Markdown review."""
    dealt = [h for h in hands if h.cards]
    tours = sorted({(h.tournament, h.name) for h in hands})
    out = ["# Hand-history review", ""]
    out.append(f"{len(hands)} hands ({len(dealt)} dealt to you) from "
               f"{len(tours)} tournament{'s' if len(tours) != 1 else ''}:")
    for tid, name in tours[:12]:
        out.append(f"- #{tid} {name}")
    if len(tours) > 12:
        out.append(f"- ... and {len(tours) - 12} more")
    if dealt:
        vpip = sum(1 for h in dealt if any(a.name == h.hero and a.street == "preflop" and
                                            a.act in ("calls", "bets", "raises") for a in h.actions))
        pfr = sum(1 for h in dealt if any(a.name == h.hero and a.street == "preflop" and
                                           a.act == "raises" for a in h.actions))
        out += ["", f"VPIP {100 * vpip / len(dealt):.1f}%  ·  PFR {100 * pfr / len(dealt):.1f}%"]
    bounty = sum(v for h in hands for n, v in h.bounties.items() if n == h.hero)
    if bounty:
        out.append(f"Bounties won: ${bounty:,.2f}")
    graded = [s for s in spots if s.played != "other"]
    wrong = sorted((s for s in graded if s.loss_bb > 0.1), key=lambda s: -s.loss_bb)
    out += ["", "## Push/fold spots", "",
            f"{len(graded)} spots graded, {len(graded) - len(wrong)} played like the equilibrium "
            f"(within 0.1 bb), {len(wrong)} mistakes costing {sum(s.loss_bb for s in wrong):.1f} bb "
            f"in total (chip EV)." + ("" if not payouts else " ICM verdicts use your payouts.")]
    if wrong:
        out += ["", "| Hand | Spot | Pos | Eff. bb | Cards | You | Equilibrium | Lost (bb)" +
                (" | ICM says |" if payouts else " |"),
                "|---|---|---|---|---|---|---|---|" + ("---|" if payouts else "")]
        for s in wrong:
            spot = "first in" if s.kind == "jam" else f"vs {s.villain}'s jam"
            right = s.right if s.gain_chips > 0 else "fold"
            row = (f"| {s.hand.id} | {spot} | {s.pos} | {s.eff_bb:.1f} | {s.combo} | {s.played} | "
                   f"{right} | {s.loss_bb:.2f} |")
            if payouts:
                row += f" {s.best} ({I.money(s.gain_icm, sign=True)}) |"
            out.append(row)
    return "\n".join(out) + "\n"


def log_spots(spots, path=None):
    """Add graded spots to the trainer's decision log (once per hand). Returns how many."""
    import decision_log
    seen = decision_log.logged_refs(path)
    n = 0
    for s in spots:
        ref = f"gg:{s.hand.id}"
        if s.played == "other" or ref in seen:
            continue
        spot = "Unopened" if s.kind == "jam" else "Vs open"
        best = s.right if s.gain_chips > 0 else "fold"
        decision_log.record("GG", "preflop", spot, s.pos, s.eff_bb, s.combo, s.played, best,
                            s.loss_bb <= 0.1, s.loss_bb, source="gg", ref=ref, path=path)
        n += 1
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+", help=".txt hand histories, folders or PokerCraft .zip")
    ap.add_argument("--max-bb", type=float, default=25.0,
                    help="grade push/fold spots up to this effective stack (default 25)")
    ap.add_argument("--payouts", help="prize money for the places left, comma separated "
                    "(final tables): adds ICM verdicts")
    ap.add_argument("--out", help="write the review to this Markdown file")
    ap.add_argument("--log", action="store_true", help="also add the graded spots to "
                    "decision_log.jsonl (the trainer's My report and Drill my leaks); hands "
                    "already added are skipped")
    a = ap.parse_args(argv)
    hands = [h for t in read_paths(a.paths) for h in parse(t)]
    payouts = [_num(x) for x in a.payouts.split(",")] if a.payouts else None
    spots = review(hands, a.max_bb, payouts)
    text = report(hands, spots, payouts)
    if a.log:
        print(f"{log_spots(spots)} new spots added to the decision log", file=sys.stderr)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"Review written to {a.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
