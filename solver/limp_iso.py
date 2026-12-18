"""Jam-or-fold charts over a loose limper, 6-12 bb (8-max, big blind ante).

The spot: a loose-passive player (by default a 32/17 type: plays 32% of hands, raises 17%)
limps first in, everyone folds to you, and you have 6-12 bb. Shoving picks up the blinds,
the ante and the limp (3.5 bb) whenever everyone folds, and a loose limper's range is
weak and folds to the shove most of the time. These charts say which hands shove.

This is an exploit chart, not a solver equilibrium:
  - The limper limps a typical loose-passive range (LIMP_RANGE below, about 16% of hands:
    small pairs, suited aces and kings, suited connectors, offsuit broadways), plus a few
    traps (AA-QQ, AK limped 10% of the time). Change it with --limp-range, --trap.
  - The limper calls the shove with the hands that beat its price against your shoving
    range (a best response, found by fictitious play together with your range).
  - Players behind you call by the short-stack charts (my_ranges/<seat>_<you>a@<bb>__call
    from solver/shortstack8.py), counting card removal. When one of them calls, the
    limper is assumed to fold.
  - Only jam or fold: overlimping or a small iso-raise aren't modelled. At 6-12 bb a jam
    is the standard play over a weak limp anyway.
  - The big blind isn't covered (it can check for free).

    python solver/limp_iso.py                 # write my_ranges/<you>_<limper>c@<bb>__allin.txt
    python solver/limp_iso.py --show CO UTG 8 # print one chart
"""

import argparse
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

POS = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN", "SB", "BB"]
BLIND = {"SB": 0.5, "BB": 1.0}
ANTE = 1.0                      # big blind ante, dead money
DEPTHS = [6, 7, 8, 9, 10, 11, 12]
TRAP_HANDS = {"AA", "KK", "QQ", "AKs", "AKo"}
# What a 32/17-type player limps (it raises 88+, ATs+, KJs+, AJo+, KQo and the like).
LIMP_RANGE = ("22-77, A2s-A9s, K5s-K9s, Q8s-QTs, J8s-J9s, T8s-T9s, 97s-98s, 86s-87s, "
              "75s-76s, 65s, 54s, KJo, KTo, QJo, QTo, JTo")
RANKS = "AKQJT98765432"
MIN_SHOW = 0.05


def load_equity(path=ROOT / "solver" / "preflop_equity.npz"):
    d = np.load(path)
    return [str(n) for n in d["names"]], d["equity"], d["weight"]


def read_range(path, names):
    """'AA,KQs:0.5,...' -> frequency per hand type (missing = 0)."""
    out = np.zeros(len(names))
    idx = {n: k for k, n in enumerate(names)}
    for tok in path.read_text(encoding="utf-8").replace("\n", ",").split(","):
        tok = tok.strip()
        if not tok:
            continue
        h, _, f = tok.partition(":")
        if h in idx:
            out[idx[h]] = float(f) if f else 1.0
    return out


def expand(text):
    """'22-77, A2s-A9s, KJo' -> hand types."""
    out = []
    for item in re.split(r"[,\s]+", text.strip()):
        if not item:
            continue
        a, _, b = item.partition("-")
        if not b:
            out.append(a)
        elif len(a) == 2:                                   # pairs 22-77
            lo, hi = sorted((RANKS.index(a[0]), RANKS.index(b[0])))
            out += [RANKS[k] * 2 for k in range(lo, hi + 1)]
        else:                                               # A2s-A9s: same top card
            lo, hi = sorted((RANKS.index(a[1]), RANKS.index(b[1])))
            out += [a[0] + RANKS[k] + a[2] for k in range(lo, hi + 1)]
    return out


def limp_range(names, text=LIMP_RANGE, trap=0.10):
    """Frequency each hand type is limped."""
    hands = set(expand(text))
    bad = hands - set(names)
    if bad:
        raise ValueError(f"not hands: {sorted(bad)}")
    return np.array([1.0 if n in hands else trap if n in TRAP_HANDS else 0.0
                     for n in names])


class Spot:
    def __init__(self, hero, limper, S, names, E, W, callers, lim):
        self.hero, self.limper, self.S = hero, limper, float(S)
        self.names, self.E, self.W = names, E, W
        self.callers = callers           # [(seat, call frequency per hand)] in seat order
        self.lim = lim
        self.hb = BLIND.get(hero, 0.0)
        self.dead = ANTE + 1.0 + 1.5     # ante + limp + blinds, if everyone folds

    def hero_ev(self, c):
        """EV of shoving each hand (bb, counting the blind you posted), vs the limper's call
        frequencies c over its limping hands."""
        E, W, S = self.E, self.W, self.S
        ev = np.zeros(len(self.names))
        reach = np.ones(len(self.names))     # chance everyone so far behind has folded
        for seat, q in self.callers:
            w = W * q[None, :]
            pc = w.sum(1) / W.sum(1)
            eq = (w * E).sum(1) / np.where(w.sum(1) > 0, w.sum(1), 1)
            pot = 2 * S + ANTE + 1.0 + (1.5 - self.hb - BLIND.get(seat, 0.0))
            ev += reach * pc * (eq * pot - S)
            reach = reach * (1 - pc)
        wl = W * self.lim[None, :]
        wc = wl * c[None, :]
        pl = wc.sum(1) / np.where(wl.sum(1) > 0, wl.sum(1), 1)
        eql = (wc * E).sum(1) / np.where(wc.sum(1) > 0, wc.sum(1), 1)
        pot = 2 * S + ANTE + (1.5 - self.hb)
        ev += reach * (pl * (eql * pot - S) + (1 - pl) * (self.dead - self.hb))
        return ev

    def limper_call(self, jam):
        """Limper's best response: call the shove (all behind folded) when it beats -1."""
        E, W, S = self.E, self.W, self.S
        w = W * jam[:, None]                  # [hero hand, limper hand]
        tot = w.sum(0)
        eq = ((1 - E) * w).sum(0) / np.where(tot > 0, tot, 1)
        pot = 2 * S + ANTE + (1.5 - self.hb)
        return ((eq * pot - S) > -1.0).astype(float)

    def solve(self, iters=200):
        jam = np.ones(len(self.names))
        avg_c = self.limper_call(jam)
        avg_j = jam.copy()
        for t in range(1, iters + 1):
            c = self.limper_call(avg_j)
            avg_c += (c - avg_c) / (t + 1)
            j = (self.hero_ev(avg_c) > -self.hb).astype(float)
            avg_j += (j - avg_j) / (t + 1)
        self.call = avg_c
        self.ev = self.hero_ev(avg_c)
        return np.where(avg_j >= MIN_SHOW, avg_j, 0.0)


def build(hero, limper, S, names, E, W, lim, folder=ROOT / "my_ranges"):
    callers = []
    for seat in POS[POS.index(hero) + 1:]:
        f = folder / f"{seat}_{hero}a@{S:g}__call.txt"
        if not f.exists():
            raise FileNotFoundError(f"{f.name} missing: run solver/shortstack8.py first")
        callers.append((seat, read_range(f, names)))
    return Spot(hero, limper, S, names, E, W, callers, lim)


def pretty(names, rng):
    return ",".join(h if f >= 0.995 else f"{h}:{f:.2f}" for h, f in zip(names, rng)
                    if f >= MIN_SHOW)


def grid(names, rng):
    idx = {n: k for k, n in enumerate(names)}
    ranks = "AKQJT98765432"
    rows = []
    for r, a in enumerate(ranks):
        row = []
        for c, b in enumerate(ranks):
            h = a + b if r == c else (a + b + "s" if r < c else b + a + "o")
            f = rng[idx[h]]
            row.append(f"{h:>4}" if f >= 0.7 else f"{h.lower():>4}" if f >= 0.3 else "   .")
        rows.append(" ".join(row))
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--limp-range", default=LIMP_RANGE, help="hands the limper limps")
    ap.add_argument("--trap", type=float, default=0.10, help="share of AA-QQ/AK limped")
    ap.add_argument("--depths", type=float, nargs="*", default=DEPTHS)
    ap.add_argument("--show", nargs=3, metavar=("YOU", "LIMPER", "BB"))
    ap.add_argument("--out", default=str(ROOT / "my_ranges"))
    a = ap.parse_args()
    names, E, W = load_equity()
    lim = limp_range(names, a.limp_range, a.trap)
    freq = W.sum(1) / W.sum()
    if a.show:
        hero, limper, S = a.show[0], a.show[1], float(a.show[2])
        sp = build(hero, limper, S, names, E, W, lim)
        jam = sp.solve()
        print(f"{hero} vs {limper} limp at {S:g} bb: shove {float((jam * freq).sum()):.0%} "
              f"of hands; limper calls {float((sp.call * lim * freq).sum() / (lim * freq).sum()):.0%}"
              " of its limps")
        print(grid(names, jam))
        return
    out = Path(a.out)
    n = 0
    for S in a.depths:
        for li, limper in enumerate(POS[:6]):           # UTG..BTN limps (SB limp: shortstack8)
            for hero in POS[li + 1:7]:                  # you: after the limper, up to the SB
                jam = build(hero, limper, S, names, E, W, lim).solve()
                (out / f"{hero}_{limper}c@{S:g}__allin.txt").write_text(
                    pretty(names, jam) + "\n", encoding="utf-8")
                n += 1
    print(f"{n} charts written to {out}")


if __name__ == "__main__":
    main()
