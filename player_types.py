"""Opponent types from your own GGPoker hand histories, and how you do against each type.

GG hides real names: each opponent shows up as a code like "8f3a2b1c". Within one
tournament a code stays the same player, so every opponent gets a profile per tournament
from the hands you saw them play: VPIP, PFR, limps, 3-bets, postflop aggression, and
their showdowns (a weak hand shown after an early open or a jam is the clearest sign of a
loose player). Each profile with enough hands gets a type:

  Nit        plays very few hands (VPIP under 14%)
  Reg        solid: VPIP 14-30%, raises most hands it plays
  Passive    plays lots of hands but mostly calls / limps (a "calling station" type)
  Wild       plays lots of hands and raises them (or showed down trash it opened early or
             jammed deeper than 15 bb; blind defence and short-stack jams don't count)
  Unknown    too few hands seen to tell

Then, for every hand where you put chips in voluntarily against exactly one typed opponent
who also played, your result in bb, and your push/fold mistakes against each type (from
hand_history.review).

    python player_types.py ~/Downloads/GG-hands.zip
    python player_types.py hands/ --min-hands 20 --out types.md
"""

import argparse
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import hand_history as H
from bots.preflop_data import TOP
from icm_study import hand_class

TYPES = ("Nit", "Reg", "Passive", "Wild", "Unknown")
MIN_HANDS = 12
EARLY = ("UTG", "UTG1", "UTG2", "LJ")   # an open from here should be a strong range
WEAK_SHOWN = 0.45                        # shown hand outside the top 45%: a loose play
SHORT_BB = 15                            # at or under this stack, wide jams are standard


@dataclass
class Profile:
    tournament: str
    name: str
    hands: int = 0
    vpip: int = 0
    pfr: int = 0
    limp: int = 0
    three_bet: int = 0
    three_bet_chances: int = 0
    post_aggr: int = 0      # postflop bets and raises
    post_passive: int = 0   # postflop calls and checks
    shown: list = field(default_factory=list)   # (hand class, what they did preflop, position)
    loose_shows: int = 0

    def pct(self, k, n=None):
        n = self.hands if n is None else n
        return k / n if n else 0.0

    @property
    def kind(self):
        if self.hands < MIN_HANDS and not self.loose_shows:
            return "Unknown"
        vpip, pfr = self.pct(self.vpip), self.pct(self.pfr)
        if self.loose_shows and (vpip >= 0.25 or self.hands < MIN_HANDS):
            return "Wild" if pfr >= 0.6 * vpip else "Passive"
        if self.hands < MIN_HANDS:
            return "Unknown"
        if vpip < 0.14:
            return "Nit"
        if vpip <= 0.30 and pfr >= 0.6 * vpip:
            return "Reg"
        if pfr >= 0.55 * vpip and vpip > 0.30:
            return "Wild"
        if vpip > 0.30 or self.pct(self.limp) >= 0.08:
            return "Passive"
        return "Reg"


def _preflop_roles(h):
    """{name: (voluntarily played, raised, limped, 3-bet, had a 3-bet chance, first action)}."""
    out = {}
    raises = 0
    for a in h.actions:
        if a.street != "preflop":
            continue
        r = out.setdefault(a.name, {"vpip": False, "pfr": False, "limp": False, "3b": False,
                                    "3b_chance": False, "first": None})
        if r["first"] is None:
            r["first"] = (a.act, raises, a.allin)
            if raises == 1:
                r["3b_chance"] = True
            if a.act == "calls" and raises == 0:
                r["limp"] = True
        if a.act in ("calls", "raises", "bets"):
            r["vpip"] = True
        if a.act == "raises":
            r["pfr"] = True
            if raises == 1:
                r["3b"] = True
            raises += 1
    return out


def profiles(hands):
    """{(tournament, name): Profile} for every opponent, from the hands they were dealt in."""
    prof = {}
    for h in hands:
        pos = h.positions()
        roles = _preflop_roles(h)
        for _, n, _ in h.seats:
            if n == h.hero:
                continue
            p = prof.setdefault((h.tournament, n), Profile(h.tournament, n))
            p.hands += 1
            r = roles.get(n)
            if r:
                p.vpip += r["vpip"]
                p.pfr += r["pfr"]
                p.limp += r["limp"]
                p.three_bet += r["3b"]
                p.three_bet_chances += r["3b_chance"]
            for a in h.actions:
                if a.name == n and a.street not in ("preflop",):
                    if a.act in ("bets", "raises"):
                        p.post_aggr += 1
                    elif a.act in ("calls", "checks"):
                        p.post_passive += 1
            if n in h.shown and len(h.shown[n]) == 2 and r:
                hc = hand_class(*h.shown[n])
                act, before, allin = r["first"]
                p.shown.append((hc, act + (" all-in" if allin else ""), pos.get(n, "")))
                weak = TOP.get(hc, 1.0) > WEAK_SHOWN
                where = pos.get(n, "")
                deep = h.stacks.get(n, 0.0) / h.bb >= SHORT_BB
                raised_first = act == "raises" and before == 0
                # Standard plays don't count: wide jams when short, blind defence.
                if weak and raised_first and deep and (where in EARLY or allin):
                    p.loose_shows += 1
                elif (weak and act == "calls" and before >= 1 and TOP.get(hc, 1.0) > 0.6
                      and where not in ("SB", "BB") and deep):
                    p.loose_shows += 1   # cold-called a raise with trash
    return prof


# ------------------------------------------------------------------ your results vs types

def invested(h, name):
    """Chips `name` put into the pot in hand h (blinds, antes, calls, bets, raises, less any
    uncalled bet returned)."""
    total = h.posts.get(name, 0.0)
    street_in = defaultdict(float)
    blind = h.posts.get(name, 0.0) - h.antes.get(name, 0.0)
    street_in["preflop"] = blind
    for a in h.actions:
        if a.name != name:
            continue
        if a.act in ("calls", "bets"):
            street_in[a.street] += a.amount
            total += a.amount
        elif a.act == "raises":
            add = a.to - street_in[a.street]
            street_in[a.street] = a.to
            total += add
    return total - h.returned.get(name, 0.0)


def hero_vs_types(hands, prof):
    """{type: [hands, net bb]} over hands where you played voluntarily against exactly one
    opponent who also played voluntarily."""
    res = {t: [0, 0.0] for t in TYPES}
    for h in hands:
        roles = _preflop_roles(h)
        if not roles.get(h.hero, {}).get("vpip"):
            continue
        opp = [n for n, r in roles.items() if n != h.hero and r["vpip"]]
        if len(opp) != 1:
            continue
        p = prof.get((h.tournament, opp[0]))
        t = p.kind if p else "Unknown"
        net = h.collected.get(h.hero, 0.0) - invested(h, h.hero)
        res[t][0] += 1
        res[t][1] += net / h.bb
    return res


def mistakes_vs_types(spots, prof):
    """Push/fold spots facing a jam, by the jammer's type: [spots, mistakes, bb lost]."""
    res = {t: [0, 0, 0.0] for t in TYPES}
    for s in spots:
        if s.kind != "call" or s.played == "other":
            continue
        p = prof.get((s.hand.tournament, s.villain))
        t = p.kind if p else "Unknown"
        res[t][0] += 1
        if s.loss_bb > 0.1:
            res[t][1] += 1
            res[t][2] += s.loss_bb
    return res


def report(hands, max_bb=25.0):
    prof = profiles(hands)
    counts = defaultdict(int)
    for p in prof.values():
        counts[p.kind] += 1
    vs = hero_vs_types(hands, prof)
    mis = mistakes_vs_types(H.review(hands, max_bb), prof)
    tours = len({h.tournament for h in hands})
    out = ["# Opponent types", "",
           f"{len(hands)} hands, {tours} tournaments, {len(prof)} opponent profiles "
           f"(one per opponent per tournament; GG's codes don't carry over between tournaments). "
           f"Typed from at least {MIN_HANDS} hands seen, or a loose showdown.", "",
           "| Type | Profiles | Pots you played vs them (heads-up) | Your result | bb / pot | "
           "Jams you faced | Your call/fold mistakes | bb lost |",
           "|---|---|---|---|---|---|---|---|"]
    for t in TYPES:
        n, net = vs[t]
        js, jm, jl = mis[t]
        out.append(f"| {t} | {counts[t]} | {n} | {net:+.1f} bb | "
                   f"{(net / n if n else 0):+.2f} | {js} | {jm} | {jl:.1f} |")
    loose = sorted((p for p in prof.values() if p.loose_shows), key=lambda p: -p.loose_shows)
    if loose:
        out += ["", "## Loose showdowns (what typed them)", ""]
        for p in loose[:10]:
            shows = ", ".join(f"{hc} ({act}, {pos})" for hc, act, pos in p.shown[:3])
            out.append(f"- {p.name} (#{p.tournament}, {p.kind}, VPIP {100 * p.pct(p.vpip):.0f}% "
                       f"over {p.hands} hands): {shows}")
    out += ["", "Results in pots are chip results (luck included): a few hundred pots per type "
            "is still a small sample. The mistakes column is the cleaner signal."]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Opponent types from your GG hands.")
    ap.add_argument("paths", nargs="+", help=".txt hand histories, folders or PokerCraft .zip")
    ap.add_argument("--min-hands", type=int, default=MIN_HANDS,
                    help=f"hands seen before an opponent gets a type (default {MIN_HANDS})")
    ap.add_argument("--out", help="write the report to this Markdown file")
    a = ap.parse_args(argv)
    globals()["MIN_HANDS"] = a.min_hands
    hands = [h for t in H.read_paths(a.paths) for h in H.parse(t)]
    text = report(hands)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"Report written to {a.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
