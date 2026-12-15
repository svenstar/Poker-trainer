"""Short-stack preflop solver for 8-max tournaments with a big blind ante (3-14 bb).

Writes charts for every 1 bb step into my_ranges/ (the same format as your Monker sims,
so the trainer, the coach and the range book use them like any other sim):

    python solver/shortstack8.py                    # solve 3..14 bb, write my_ranges/
    python solver/shortstack8.py --show 10          # print the 10 bb charts, write nothing
    python solver/shortstack8.py --pushfold --show 8   # pure push/fold Nash (no min-raise, no limp)

The game (chip EV, no ICM, no rake): everyone starts the hand with S bb; small blind 0.5,
big blind 1, and the big blind also posts a 1 bb ante (GG's big blind ante), so the big
blind has S - 1 bb left to play with. Every 1 bb step from 3 to 14 bb is solved.

Actions:
  first in (UTG ... BTN):   fold, min-raise to 2 bb (from 5 bb), all-in
  first in (SB):            fold, limp, min-raise to 2 bb (from 5 bb), all-in
  facing an all-in:         fold, call (and behind a caller: fold, overcall)
  facing a min-raise:       fold, all-in; the big blind can also call
  opener facing a re-jam:   fold, call
  BB facing the SB's limp:  check, all-in;  SB then folds or calls

Simplifications (the usual ones for short-stack charts, e.g. most free push/fold
calculators):
  - After an all-in and a call, each player behind may overcall (three-way pots, exact
    three-way equities from solver/equity3.py); the first overcall closes the action (no
    four-way pots). Once someone re-jams over a min-raise, only the opener acts again.
  - Only the big blind may flat a min-raise; cold calls from other seats are left out (at
    these depths solvers play them very little, and without squeezes behind they'd look
    better than they are).
  - Card removal: each opponent's hand is weighed against yours with the exact 169x169
    combo counts, but the folded players' cards aren't removed.
  - Pots that see a flop (BB calls a min-raise, SB limps and BB checks) are split by
    the same equity-realisation model as solver/mccfr8.py (position, hand shape, hand
    strength; at low stack-to-pot ratios everyone keeps nearly all their equity). That's
    the one modelled part: all-in pots use exact preflop equity, so the push/fold-only
    game (--pushfold) is an exact Nash equilibrium of the game above.

Algorithm: CFR+ over all 169 hand types at once (numpy), linear averaging. The output
prints each node's remaining regret ("exploitability") in milli-bb per hand: how much a
player could still win by changing that one decision. Results are rounded for reading:
frequencies under 4% are dropped (a near-pure fold or jam) and the rest kept to 2 places,
so you can apply your own 70/30 rule to the mixed hands.
"""

import argparse
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

POS = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN", "SB", "BB"]
SB, BB = 6, 7
DEPTHS = list(range(3, 15))
OPEN_TO = 2.0
OPEN_FROM = 8          # min-raises are an option from this stack depth up (below 8 bb a
                       # min-raise commits a quarter or more of the stack: jam or fold
                       # is as good and much simpler, and the solver mixes them at random)
MIN_SHOW = 0.04        # frequencies below this are rounded away in the written charts
PIPS = "23456789TJQKA"


def load_equity():
    d = np.load(ROOT / "solver" / "preflop_equity.npz")
    return [str(n) for n in d["names"]], d["equity"], d["weight"]


def playability(h):
    """Same hand-shape factor as solver/mccfr8.py."""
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


class Game:
    # Realisation model: the shape of solver/mccfr8.py's, with oop and r_lo tuned so that at
    # 15 bb (0.125 antes, as in your Monker sim) the solver lands closest to my_ranges/@15.
    oop, r_lo, r_slope, r_pivot, spr_full = 0.90, 0.40, 2.6, 0.40, 2.5

    def __init__(self, S, names, E, W, opens=True, limps=True, ante=1.0, eq3=None,
                 bb_ante=True):
        self.ante = float(ante)
        # bb_ante False: the same ante as dead money, but paid by everyone (0.125 bb each, as
        # in the Monker sims), so the BB keeps its whole stack.
        self.bb_ante = bb_ante
        bb_part = self.ante if bb_ante else 0.0
        self.EQ3 = eq3          # three-way equities (solver/equity3.py): overcalls; None: none
        self.S, self.names, self.E, self.W = float(S), names, E, W
        self.n = len(names)
        self.wsum = W.sum(1)
        self.Wn = W / self.wsum[:, None]          # P(villain type k | your type h)
        self.WnE = self.Wn * E                      # ... times your equity
        self.freq = self.wsum / self.wsum.sum()     # how often each type is dealt
        self.cap = [self.S] * 7 + [self.S - bb_part]      # chips each seat can put in (BB: after ante)
        self.posted = [0.0] * 6 + [0.5, 1.0 + bb_part]
        self.opens = opens and S >= OPEN_FROM
        self.limps = limps
        combos = np.array([6 if len(h) == 2 else 4 if h[2] == "s" else 12 for h in names])
        eqr = E @ combos / 1326.0
        self.base = np.clip(self.r_lo + self.r_slope * (eqr - self.r_pivot), self.r_lo, 1.05)
        self.play = np.array([playability(h) for h in names])
        # Postflop pots: opener i vs a calling BB (opener in position unless it's the SB),
        # and SB limp / BB check.
        self.SHo = {}
        for i in range(7):
            pot = 2 * OPEN_TO + self.dead({i, BB})
            spr = (min(self.cap[i], self.cap[BB]) - OPEN_TO) / pot
            self.SHo[i] = self.shares(spr, ip=(i != SB))
        self.SHl = self.shares((self.cap[BB] - 1) / (2 + self.ante), ip=False)   # SB's share, BB in position
        self.nodes = {}
        self.build()

    def dead(self, players):
        """Dead money in a pot between `players`: the ante plus blinds of seats not in it."""
        return self.ante + (0.5 if SB not in players else 0) + (1.0 if BB not in players else 0)

    def tri(self, X, Y):
        """sum over b, c of X[a, b] * Y[a, c] * EQ3[a, b, c], for every hand a: your share
        of three-way pots against the two opponents' (weighted) hands."""
        Y = Y.astype(np.float32)[:, :, None]
        return (np.matmul(self.EQ3, Y)[:, :, 0] * X).sum(1)

    def af(self, seat):
        return self.ante if seat == BB and self.bb_ante else 0.0

    def shares(self, spr, ip):
        """Pot share of the row hand against the column hand when the pot sees a flop."""
        k = min(1.0, spr / self.spr_full)
        r = self.base * self.play
        r_me = 1 - (1 - r * (1.0 if ip else self.oop)) * k
        r_op = 1 - (1 - r * (self.oop if ip else 1.0)) * k
        a = self.E * r_me[:, None]
        b = (1 - self.E) * r_op[None, :]
        return a / (a + b)

    # ----- nodes: name -> list of actions -----
    def build(self):
        for i in range(7):
            acts = ["fold"] + (["limp"] if i == SB and self.limps else []) + \
                   (["raise"] if self.opens else []) + ["allin"]
            self.nodes[POS[i]] = acts
            for j in range(i + 1, 8):
                self.nodes[f"{POS[j]}_{POS[i]}a"] = ["fold", "call"]
                if self.EQ3 is not None:
                    for k in range(j + 1, 8):
                        self.nodes[f"{POS[k]}_{POS[i]}a_{POS[j]}c"] = ["fold", "call"]
                if self.opens:
                    self.nodes[f"{POS[j]}_{POS[i]}r"] = (["fold", "call", "allin"] if j == BB
                                                         else ["fold", "allin"])
                    self.nodes[f"{POS[i]}_{POS[i]}r_{POS[j]}a"] = ["fold", "call"]
        if self.limps:
            self.nodes["BB_SBc"] = ["call", "allin"]
            self.nodes["SB_SBc_BBa"] = ["fold", "call"]
        self.regret = {k: np.zeros((self.n, len(a))) for k, a in self.nodes.items()}
        self.avg = {k: np.zeros((self.n, len(a))) for k, a in self.nodes.items()}

    def parent(self, node):
        """(node, action) a player took earlier to reach `node`, or None (a first decision)."""
        parts = node.split("_")
        if node == "SB_SBc_BBa":
            return "SB", "limp"
        if len(parts) == 3 and parts[1] == parts[0] + "r":
            return parts[0], "raise"
        return None

    def current(self):
        out = {}
        for k, r in self.regret.items():
            tot = r.sum(1, keepdims=True)
            out[k] = np.where(tot > 0, r / np.where(tot > 0, tot, 1), 1.0 / r.shape[1])
        return out

    def average(self):
        out = {}
        for k, a in self.avg.items():
            tot = a.sum(1, keepdims=True)
            u = np.zeros_like(a)
            u[:, 0] = 1.0     # never reached: first action (fold / check)
            out[k] = np.where(tot > 0, a / np.where(tot > 0, tot, 1), u)
        return out

    def col(self, st, node, act):
        return st[node][:, self.nodes[node].index(act)]

    # ----- counterfactual values of every action at every node -----
    def values(self, st):
        """{node: (cfv [169 x actions], own reach [169])}."""
        Wn, WnE, E = self.Wn, self.WnE, self.E
        out = {}
        for i in range(7):
            o = POS[i]
            vals = {"fold": np.full(self.n, -self.posted[i])}
            steal = self.dead({i})
            # --- all-in first in ---
            rem, v = np.ones(self.n), np.zeros(self.n)
            F_jam = self.col(st, o, "allin")
            rho = F_jam.copy()                 # opener's reach seen by each responder
            for j in range(i + 1, 8):
                node = f"{POS[j]}_{o}a"
                C = self.col(st, node, "call")
                c = Wn @ C
                m = min(self.cap[i], self.cap[j])
                pot = 2 * m + self.dead({i, j})
                r_reach = Wn @ rho
                # Overcalls (three-way pots; the first overcaller closes the action).
                # none: nobody behind overcalls; M[x, z]: overcall hands z weighted by how
                # often that overcaller is reached and by its main pot; side / inv: the
                # side pot (only when the BB overcalls with its ante-shorter stack) and what
                # the two jammers put in, weighted the same way.
                none = np.ones(self.n)
                M = np.zeros((self.n, self.n))
                side = np.zeros(self.n)
                V = None
                overs = range(j + 1, 8) if self.EQ3 is not None else ()
                for k in overs:
                    onode = f"{POS[k]}_{o}a_{POS[j]}c"
                    O = self.col(st, onode, "call")
                    p = Wn @ O
                    m3 = min(self.cap[i], self.cap[j], self.cap[k])
                    main3 = 3 * m3 + self.dead({i, j, k})
                    side3 = 2 * (self.S - m3)
                    M += (none * main3)[:, None] * Wn * O[None, :]
                    side += none * p * side3
                    # overcaller k: against the jam (rho) and the call (C) that reach it
                    if V is None:
                        k_reach = (Wn @ rho) * c
                        V = self.tri(Wn * rho[None, :], Wn * C[None, :])
                    out[onode] = (np.stack([-k_reach * self.posted[k],
                                            V * main3 - k_reach * (m3 + self.af(k))], 1),
                                  np.ones(self.n))
                    none = none * (1 - p)
                over = 1 - none          # P(someone overcalls), by the hero's hand
                three_i = 0.0
                three_j = 0.0
                if len(overs):
                    three_i = self.tri(Wn * C[None, :], M) + (WnE @ C) * side - \
                        c * over * self.S
                    three_j = self.tri(Wn * rho[None, :], M) + (WnE @ rho) * side - \
                        r_reach * over * self.S
                v += rem * (none * ((WnE @ C) * pot - c * (m + self.af(i))) + three_i)
                # responder j: fold / call against the jams that reach it
                call = none * (WnE @ rho * pot - r_reach * (m + self.af(j))) + three_j
                out[node] = (np.stack([-r_reach * self.posted[j], call], 1), np.ones(self.n))
                rem = rem * (1 - c)
                rho = rho * (1 - c)
            v += rem * steal
            vals["allin"] = v
            # --- min-raise first in ---
            if self.opens:
                F_open = self.col(st, o, "raise")
                rem, v = np.ones(self.n), np.zeros(self.n)
                rho = F_open.copy()
                for j in range(i + 1, 8):
                    m = min(self.cap[i], self.cap[j])
                    pot = 2 * m + self.dead({i, j})
                    xnode = f"{o}_{o}r_{POS[j]}a"
                    X = st[xnode]
                    rnode = f"{POS[j]}_{o}r"
                    R = st[rnode]
                    Rj = R[:, -1]                               # jam
                    jp = Wn @ Rj
                    callv = (WnE @ Rj) * pot - jp * m
                    foldv = -jp * OPEN_TO
                    out[xnode] = (np.stack([rem * foldv, rem * callv], 1), F_open)
                    v += rem * (X[:, 0] * foldv + X[:, 1] * callv)
                    # responder j against the opens that reach it
                    r_reach = Wn @ rho
                    win = OPEN_TO + self.dead({i, j}) - self.af(j)
                    jam = (Wn @ (rho * X[:, 0])) * win + \
                        (WnE @ (rho * X[:, 1])) * pot - \
                        (Wn @ (rho * X[:, 1])) * (m + self.af(j))
                    fold = -r_reach * self.posted[j]
                    if j == BB:
                        Bc = R[:, 1]
                        bpot = 2 * OPEN_TO + self.dead({i, BB})
                        SH = self.SHo[i]
                        v += rem * ((Wn * SH) @ Bc * bpot - (Wn @ Bc) * OPEN_TO)
                        v += rem * (Wn @ R[:, 0]) * steal
                        call = ((Wn * (1 - SH).T) @ rho) * bpot - r_reach * (OPEN_TO + self.af(BB))
                        out[rnode] = (np.stack([fold, call, jam], 1), np.ones(self.n))
                    else:
                        out[rnode] = (np.stack([fold, jam], 1), np.ones(self.n))
                    rem = rem * (1 - jp)
                    rho = rho * (1 - jp)
                vals["raise"] = v
            # --- SB limp ---
            if i == SB and self.limps:
                L, Y = st["BB_SBc"], st["SB_SBc_BBa"]
                F_limp = self.col(st, o, "limp")
                m = self.cap[BB]
                pot = 2 * m + self.ante
                lj = Wn @ L[:, 1]
                lpot = 2 + self.ante
                checkv = (Wn * self.SHl) @ L[:, 0] * lpot - (Wn @ L[:, 0]) * 1.0
                callv = (WnE @ L[:, 1]) * pot - lj * m
                foldv = -lj * 1.0
                out["SB_SBc_BBa"] = (np.stack([foldv, callv], 1), F_limp)
                vals["limp"] = checkv + Y[:, 0] * foldv + Y[:, 1] * callv
                rr = Wn @ F_limp
                check = ((Wn * (1 - self.SHl).T) @ F_limp) * lpot - rr * (1 + self.af(BB))
                jam = (Wn @ (F_limp * Y[:, 0])) * 1.0 + \
                    (WnE @ (F_limp * Y[:, 1])) * pot - \
                    (Wn @ (F_limp * Y[:, 1])) * (m + self.af(BB))
                out["BB_SBc"] = (np.stack([check, jam], 1), np.ones(self.n))
            out[o] = (np.stack([vals[a] for a in self.nodes[o]], 1), np.ones(self.n))
        return out

    def solve(self, iters=4000):
        for t in range(1, iters + 1):
            st = self.current()
            vals = self.values(st)
            for k, (cfv, reach) in vals.items():
                ev = (st[k] * cfv).sum(1, keepdims=True)
                self.regret[k] = np.maximum(0.0, self.regret[k] + cfv - ev)
                self.avg[k] += t * reach[:, None] * st[k]
        return self

    def exploitability(self):
        """Per node: how much (milli-bb per hand dealt) a player gains by best-responding
        at that one node against everyone's average strategy. Weighted by how often the
        node is reached (the folds in front are ignored: an upper bound)."""
        st = self.average()
        vals = self.values(st)
        out = {}
        for k, (cfv, reach) in vals.items():
            ev = (st[k] * cfv).sum(1)
            gain = (cfv.max(1) - ev) * reach
            out[k] = 1000 * float((gain * self.freq).sum())
        return out


def pretty(names, rng):
    """'AA,KK:0.5,...' for the range files (2 places, tiny frequencies dropped)."""
    return ",".join(f"{h}" if f >= 0.995 else f"{h}:{f:.2f}" for h, f in zip(names, rng)
                    if f >= MIN_SHOW)


def rounded(strat):
    """Drop frequencies under MIN_SHOW and renormalise each hand."""
    s = np.where(strat >= MIN_SHOW, strat, 0.0)
    tot = s.sum(1, keepdims=True)
    return np.where(tot > 0, s / np.where(tot > 0, tot, 1), strat)


FILE_ACTION = {"raise": f"raise_{OPEN_TO:g}bb", "allin": "allin", "call": "call", "limp": "call"}


def write(game, folder, depth):
    """One file per (spot, action) as solver/import_ranges8.py reads them. Folds are left
    out (the rest of each hand). Returns the file names written."""
    st = game.average()
    out = []
    for node, acts in game.nodes.items():
        s = rounded(st[node])
        parent = game.parent(node)
        if parent is not None:
            # Hands that never take the action before this one: their strategy here is noise
            # (they never get here), so they're left out (= fold).
            p_node, p_act = parent
            s = np.where((rounded(st[p_node])[:, game.nodes[p_node].index(p_act)] >= MIN_SHOW)
                         [:, None], s, 0.0)
        for a_i, a in enumerate(acts):
            if a == "fold":
                continue
            text = pretty(game.names, s[:, a_i])
            if not text:
                continue
            fn = f"{node}@{depth:g}__{FILE_ACTION[a]}.txt"
            (folder / fn).write_text(text + "\n", encoding="utf-8")
            out.append(fn)
    return out


def share(game, rng):
    return float((rng * game.freq).sum())


def summary(game):
    st = game.average()
    lines = []
    for i in range(7):
        o = POS[i]
        parts = [f"{a} {share(game, st[o][:, k]):5.1%}" for k, a in enumerate(game.nodes[o])
                 if a != "fold"]
        lines.append(f"  {o:5s} first in: " + ", ".join(parts))
    return "\n".join(lines)


def grid(names, rng, mark):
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
    return f"{mark}\n" + "\n".join(rows)


COMPARE = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN", "SB", "BB_BTNr", "BB_COr", "BB_SBr",
           "BB_SBc", "SB_BTNr", "BTN_COr", "BB_BTNa", "BB_SBa"]


def compare(game, depth):
    """Share of all hands per action: this solve vs the sim in my_ranges/ at `depth`."""
    import contextlib
    import io
    from solver.import_ranges8 import load_folder
    with contextlib.redirect_stdout(io.StringIO()):
        sims = load_folder(ROOT / "my_ranges")
    st = game.average()
    idx = {h: k for k, h in enumerate(game.names)}
    print(f"{depth:g} bb, share of all hands: this solver / your sim")
    for spot in COMPARE:
        sim = sims.get(spot, {}).get(float(depth), {})
        cells = []
        for k, a in enumerate(game.nodes.get(spot, [])):
            if a == "fold":
                continue
            key = "raise" if a == "raise" else "call" if a in ("limp", "call") else a
            theirs = sum(sum(r.get(h, 0) * game.freq[idx[h]] for h in game.names)
                         for name, r in sim.items() if name.split("_")[0] == key)
            cells.append(f"{a} {share(game, st[spot][:, k]):4.0%} / {theirs:4.0%}")
        others = [name for name in sim if name.split("_")[0] not in
                  {"raise", "call", "allin"} or (name.startswith("raise") and
                                                  "raise" not in game.nodes.get(spot, []))]
        extra = f"   (sim also: {', '.join(others)})" if others else ""
        print(f"  {spot:8s} " + ",  ".join(cells) + extra)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--show", type=float, help="solve one depth and print its charts")
    ap.add_argument("--depths", type=float, nargs="*", default=DEPTHS)
    ap.add_argument("--iters", type=int, default=4000)
    ap.add_argument("--pushfold", action="store_true", help="jam or fold only (no min-raise, no limp)")
    ap.add_argument("--no-overcalls", action="store_true",
                    help="heads-up all-ins only (no three-way pots; much faster)")
    ap.add_argument("--each-ante", action="store_true",
                    help="0.125 bb ante from every player instead of the BB ante")
    ap.add_argument("--compare", type=float, metavar="BB",
                    help="solve at this depth with 0.125 bb antes and compare with your sim "
                         "at that depth in my_ranges/ (e.g. --compare 15)")
    ap.add_argument("--out", default=str(ROOT / "my_ranges"))
    args = ap.parse_args()
    names, E, W = load_equity()
    eq3 = None
    if not args.no_overcalls:
        from solver import equity3
        eq3 = equity3.load()
        if eq3 is None:
            print("no C compiler for the three-way equity table: solving without overcalls")
    kw = dict(opens=not args.pushfold, limps=not args.pushfold, eq3=eq3,
              bb_ante=not (args.each_ante or args.compare))
    if args.compare:
        compare(Game(args.compare, names, E, W, **kw).solve(args.iters), args.compare)
        return
    if args.show:
        g = Game(args.show, names, E, W, **kw).solve(args.iters)
        ex = g.exploitability()
        print(f"{args.show:g} bb, worst node {max(ex.values()):.2f} mbb/hand "
              f"(total {sum(ex.values()):.2f})")
        print(summary(g))
        st = g.average()
        print("(capitals: 70%+ of the time, lower case: 30-70%)")
        for node in [p for p in POS[:7]]:
            for k, a in enumerate(g.nodes[node]):
                if a != "fold":
                    print("\n" + grid(names, st[node][:, k], f"{node} first in: {a}"))
        for node in ["BB_SBa", "BB_BTNa", "BB_UTGa", "BB_SBc", "BB_BTNr", "BTN_COr"]:
            if node in g.nodes:
                for k, a in enumerate(g.nodes[node]):
                    if a != "fold":
                        print("\n" + grid(names, st[node][:, k], f"{node}: {a}"))
        return
    folder = Path(args.out)
    folder.mkdir(exist_ok=True)
    for S in args.depths:
        g = Game(S, names, E, W, **kw).solve(args.iters)
        ex = g.exploitability()
        files = write(g, folder, S)
        print(f"{S:g} bb: {len(files)} files, worst node {max(ex.values()):.2f} mbb/hand, "
              f"total {sum(ex.values()):.2f}", flush=True)
        print(summary(g), flush=True)


if __name__ == "__main__":
    main()
