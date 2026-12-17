"""An approximate model for multiway preflop spots your solver sims don't cover.

    python solver/multiway_model.py --check 40        # model vs Monker where both exist
    python solver/multiway_model.py --overcall 40 BTN UTG CO

What it is: for one decision, everyone else plays the ranges from your sims (my_ranges/)
and your hand's expected value is worked out for each option. It is a best response to
fixed ranges, not an equilibrium, and the pot after the flop is split by an equity-
realisation model (the one solver/shortstack8.py tuned to your 15 bb Monker sim):

  * equity: exact three-way all-in equity (solver/equity3.py) against the opener's and the
    caller's ranges, with your cards removed from theirs (their cards from each other
    aren't). A fourth player (the BB calling too) takes 3/4 of their average three-way
    equity off everyone else's share: right when everyone is equal, rough otherwise.
  * realisation: strong hands, suited and connected hands, and the player in position keep
    more of their equity; at low stack-to-pot ratios everyone keeps nearly all of it.
  * players behind you: each squeezes as often as your sims say (you then fold), and the BB
    calls as often as your sims say. Nobody else flats.

So the charts are a guide, as rough as that model: good for "is this hand close to a call
or nowhere near", not for exact frequencies. --check shows how close it gets to Monker's
own BB calls, the one multiway call your sims have.

What it can't do: depth only matters through the stack-to-pot ratio, which tops out by
about 25 bb behind, so it has no implied odds: 100 bb plays like 60 bb, and small pairs'
set value deep is understated. And limped pots: with a made-up limper range it rates
limping behind with almost anything as profitable, because it can't see how badly weak
hands play after the flop, so it isn't used for them.
"""

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

POS = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN", "SB", "BB"]
PIPS = "23456789TJQKA"
EQ3_FILE = ROOT / "solver" / "preflop_equity3.npy"


def playability(h):
    """Hand-shape factor, as in solver/mccfr8.py and solver/shortstack8.py."""
    if len(h) == 2:
        return 1.0 if PIPS.index(h[0]) >= 4 else 0.98
    hi, lo = PIPS.index(h[0]), PIPS.index(h[1])
    gap = hi - lo
    if h[2] == "s":
        return {1: 1.15, 2: 1.10, 3: 1.05}.get(gap, 1.04 if h[0] == "A" else 1.02)
    if h[0] in "AKQJ" and h[1] in "KQJT":
        return 0.97
    if h[0] == "A":
        return 0.90
    if gap == 1:
        return 0.95
    return 0.85 if gap >= 3 else 0.92


def load_eq3(build=True):
    if not EQ3_FILE.exists() and build:
        from solver import equity3
        equity3.build()
    return np.load(EQ3_FILE).astype(np.float32) if EQ3_FILE.exists() else None


class Model:
    # Realisation parameters: the shape of solver/shortstack8.py's, fitted (--check) so the
    # model's BB calls match your Monker sims at 20, 40 and 60 bb (about 90% of hands agree).
    oop, r_lo, r_slope, r_pivot, spr_full = 0.80, 0.70, 0.5, 0.55, 2.5
    dead_ante = 1.0      # the big blind ante (1 bb in total, as in your sims)

    def __init__(self, depth, table=None, eq3=None, range_depth=None):
        d = np.load(ROOT / "solver" / "preflop_equity.npz")
        self.names = [str(n) for n in d["names"]]
        self.idx = {h: i for i, h in enumerate(self.names)}
        self.E, self.W = d["equity"], d["weight"].astype(np.float64)
        self.combos = np.array([6 if len(h) == 2 else 4 if h[2] == "s" else 12
                                for h in self.names], float)
        self.EQ3 = load_eq3() if eq3 is None else eq3
        if table is None:
            import range_book
            table = range_book.load_table()
        self.table = table
        self.S = float(depth)
        # Ranges come from the nearest depth your sims have (100 bb: the 60 bb ranges)
        self.rd = range_depth or self.nearest(depth)
        eqr = self.E @ self.combos / 1326.0
        base = np.clip(self.r_lo + self.r_slope * (eqr - self.r_pivot), self.r_lo, 1.05)
        self.real = base * np.array([playability(h) for h in self.names])

    def nearest(self, depth):
        ds = {d for spot in ("CO", "BTN", "UTG") for d in self.table.get(spot, {})}
        return min(ds, key=lambda d: abs(d - depth))

    # ---------------------------------------------------------------- ranges
    def vec(self, freqs):
        v = np.zeros(len(self.names))
        for h, f in freqs.items():
            if h in self.idx:
                v[self.idx[h]] = float(f)
        return v

    def acts(self, spot):
        return self.table.get(spot, {}).get(self.rd, {})

    def open_range(self, pos):
        """Opens that aren't all-in, and the open size in bb."""
        acts = self.acts(pos)
        v = sum((self.vec(f) for a, f in acts.items() if a != "allin"), np.zeros(len(self.names)))
        return v, self.open_size(pos)

    def open_size(self, pos):
        import re
        acts = [a for a in self.acts(pos) if a.startswith("raise_")]
        m = re.match(r"raise_([\d.]+)pct$", min(acts) if acts else "")
        if not m:
            return 2.0
        return round(1 + float(m.group(1)) / 100 * (3.0 if pos == "SB" else 3.5), 2)

    def call_range(self, spot):
        return self.vec(self.acts(spot).get("call", {}))

    def share(self, v):
        """Share of all hands a range plays."""
        return float(v @ self.combos / 1326.0)

    def aggr(self, spot):
        """How often a seat raises or jams in a spot (share of all hands)."""
        return sum(self.share(self.vec(f)) for a, f in self.acts(spot).items() if a != "call")

    # ---------------------------------------------------------------- equity
    def eq2(self, X):
        """Your equity against one range, for every hand of yours (card removal)."""
        w = X[None, :] * self.W
        return (w * self.E).sum(1) / np.maximum(w.sum(1), 1e-12)

    def eq3(self, X, Y):
        """Your three-way equity against two ranges, for every hand of yours."""
        wx = X[None, :] * self.W
        wy = Y[None, :] * self.W
        wx /= np.maximum(wx.sum(1, keepdims=True), 1e-12)
        wy /= np.maximum(wy.sum(1, keepdims=True), 1e-12)
        inner = np.einsum("abc,ac->ab", self.EQ3, wy.astype(np.float32))
        return (wx * inner).sum(1)

    def realised(self, eq, pot, behind_stack, ip):
        """Your share of a pot that sees a flop: equity tilted by realisation."""
        k = min(1.0, max(0.0, behind_stack / pot) / self.spr_full)
        r_me = 1 - (1 - self.real * (1.0 if ip else self.oop)) * k
        r_op = 1 - (1 - (self.oop if ip else 1.0)) * k
        a = eq * r_me
        return a / np.maximum(a + (1 - eq) * r_op, 1e-12)

    # ---------------------------------------------------------------- spots
    def dead(self, in_pot):
        return self.dead_ante + (0.5 if "SB" not in in_pot else 0) + (1.0 if "BB" not in in_pot else 0)

    def vs_open_caller(self, hero, opener, caller):
        """EV in bb of calling (vs folding) for each hand, facing an open and one call.
        Seats behind you that may squeeze or call come from the sims."""
        R_o, size = self.open_range(opener)
        R_c = self.call_range(f"{caller}_{opener}r")
        if R_o.sum() == 0 or R_c.sum() == 0:
            return None
        e3 = self.eq3(R_o, R_c)
        blind = hero in ("SB", "BB")
        put_in = size - (1.0 if hero == "BB" else 0.5 if hero == "SB" else 0.0)
        behind = [p for p in POS[POS.index(hero) + 1:]]
        p_sq, p_bb_call, R_bb = 0.0, 0.0, None
        for p in behind:
            spot = f"{p}_{opener}r_{caller}c"
            p_sq = 1 - (1 - p_sq) * (1 - self.aggr(spot))
            if p == "BB":
                R_bb = self.call_range(spot)
                p_bb_call = self.share(R_bb) / max(1e-9, 1 - self.aggr(spot))
        stack = self.S - size
        ip = hero not in ("SB", "BB") and POS.index(hero) > POS.index(caller)
        # three-way: opener, caller, you
        pot3 = 3 * size + self.dead({opener, caller, hero})
        ev3 = pot3 * self.realised(e3, pot3, stack, ip)
        ev = ev3
        if R_bb is not None and R_bb.sum() > 0:
            e_bb = float((e3 * R_bb * self.combos).sum()
                         / max((R_bb * self.combos).sum(), 1e-12))
            pot4 = 4 * size + self.dead({opener, caller, hero, "BB"})
            ev4 = pot4 * self.realised(e3 * (1 - 0.75 * e_bb), pot4, stack, ip)
            ev = (1 - p_bb_call) * ev3 + p_bb_call * ev4
        return (1 - p_sq) * ev - put_in, {"open": size, "squeezed": p_sq, "bb_calls": p_bb_call,
                                          "pot": pot3, "ip": ip, "blind": blind}

    def vs_open(self, hero, opener):
        """EV of calling one open heads-up (for checking the model against the sims)."""
        R_o, size = self.open_range(opener)
        e2 = self.eq2(R_o)
        put_in = size - (1.0 if hero == "BB" else 0.5 if hero == "SB" else 0.0)
        pot = 2 * size + self.dead({opener, hero})
        ip = hero not in ("SB", "BB")
        return pot * self.realised(e2, pot, self.S - size, ip) - put_in

    def vs_open_two_callers(self, opener, c1, c2):
        """EV of the BB calling an open and two calls (the sims have this only at 15 bb).
        The second caller is given the same seat's heads-up call range."""
        R_o, size = self.open_range(opener)
        R1, R2 = self.call_range(f"{c1}_{opener}r"), self.call_range(f"{c2}_{opener}r")
        if R_o.sum() == 0 or R1.sum() == 0 or R2.sum() == 0:
            return None
        e3 = self.eq3(R_o, R1)
        e_c2 = float((e3 * R2 * self.combos).sum() / max((R2 * self.combos).sum(), 1e-12))
        eq4 = e3 * (1 - 0.75 * e_c2)
        pot = 4 * size + self.dead({opener, c1, c2, "BB"})
        return pot * self.realised(eq4, pot, self.S - size, False) - (size - 1.0)


def check(m, verbose=False):
    """Model vs Monker for the BB: heads-up against each open and against open + caller."""
    rows = []
    for o in POS[:6]:
        spot = f"BB_{o}r"
        if not m.acts(spot):
            continue
        ev = m.vs_open("BB", o)
        mon = sum(m.vec(f) for f in m.acts(spot).values())
        rows.append((spot, ev, mon))
        for c in POS[POS.index(o) + 1:6]:
            spot = f"BB_{o}r_{c}c"
            if not m.acts(spot):
                continue
            res = m.vs_open_caller("BB", o, c)
            if res is None:
                continue
            mon = sum(m.vec(f) for f in m.acts(spot).values())
            rows.append((spot, res[0], mon))
    out = []
    for spot, ev, mon in rows:
        model = (ev > 0).astype(float)
        ms, mm = m.share(model), m.share(mon)
        agree = float(((model > 0.5) == (mon > 0.5)) @ m.combos / 1326.0)
        out.append((spot, ms, mm, agree))
        if verbose:
            print(f"{spot:14} model plays {100 * ms:5.1f}%  Monker {100 * mm:5.1f}%  "
                  f"same call/fold for {100 * agree:5.1f}% of hands")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", type=float, help="compare with the sims at this depth")
    ap.add_argument("--overcall", nargs=4, metavar=("DEPTH", "HERO", "OPENER", "CALLER"))
    a = ap.parse_args()
    if a.check:
        m = Model(a.check)
        res = check(m, verbose=True)
        print(f"average agreement {100 * np.mean([r[3] for r in res]):.1f}%")
    if a.overcall:
        d, hero, o, c = a.overcall
        m = Model(float(d))
        ev, info = m.vs_open_caller(hero, o, c)
        good = [(m.names[i], ev[i]) for i in np.argsort(-ev) if ev[i] > 0]
        print(info)
        print(" ".join(f"{h} {v:+.2f}" for h, v in good))


if __name__ == "__main__":
    main()
