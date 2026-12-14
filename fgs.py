"""Future game simulation (FGS): ICM that looks one hand ahead.

Plain ICM values the stacks as if the tournament ended right now. It doesn't see that the
blinds are coming: a short stack about to post the big blind is worth less than ICM says,
and a short stack that just paid them is worth more. FGS values the stacks after the hand
by playing the next hand first and taking ICM after it:

  * the button moves one seat (everyone moves one position towards the blinds; the old
    first-to-act player posts the big blind next);
  * the next hand is played push/fold at the ICM equilibrium (icm_study.solve_jam for each
    player in turn: first in jams or folds, the players behind call or fold), so the
    blinds and the antes are stolen, called or walked as often as the equilibrium says;
  * each player's FGS equity = their average ICM equity over those outcomes.

So this is a one-hand FGS with push/fold play in the future hand (tools such as HRC
and ICMIZER simulate more hands, with their own models). It is the most useful at short
stacks (under ~15 bb), where blind pressure matters the most.

Stacks are in big blinds, blinds 0.5/1 and the big blind ante of icm_study.ANTE, like
the rest of the ICM study.
"""

import icm_study as I

FGS_ITERS = 15      # fictitious-play rounds for the future hand (the solver default is 40)


class _Capture:
    """A value function that records the stacks it is asked about, in call order."""

    def __init__(self):
        self.seen = []

    def __call__(self, stacks, who):
        self.seen.append(list(stacks))
        return {i: 0.0 for i in who}


def _outcomes(stacks, k):
    """Stacks after the next hand's lines when player k jams first in: (steal, fold to the
    big blind, {caller: (jammer wins, jammer loses)})."""
    cap = _Capture()
    sp = I.Spot(stacks, cap, k)
    steal, fold = cap.seen[0], cap.seen[1]
    lines, rest = {}, cap.seen[2:]
    for n, i in enumerate(sp.behind):
        lines[i] = (rest[3 * n], rest[3 * n + 1])
    return steal, fold, lines


def next_hand(stacks, payouts, iters=FGS_ITERS, cache=None):
    """Each player's average ICM equity after one more hand, played push/fold at the ICM
    equilibrium. stacks: in preflop order (the big blind last) for the hand just played."""
    n = len(stacks)
    alive = [i for i in range(n) if stacks[i] > 1e-9]
    eq_now = I.icm(stacks, payouts)
    if len(alive) <= 2:   # heads-up or decided: plain ICM
        return eq_now
    # The next hand: the button moves on, so the order rotates by one.
    order = alive[1:] + alive[:1]
    st = [stacks[i] for i in order]
    m = len(st)
    pays = list(payouts)[:m]
    key = (tuple(round(x, 3) for x in st), tuple(pays))
    if cache is not None and key in cache:
        eq = cache[key]
    else:
        val = I.icm_value(pays)
        eq = [0.0] * m
        reach = 1.0
        fold_to_bb = None
        for k in range(m - 1):
            if reach < 1e-9:
                break
            res = I.solve_jam(st, val, k, iters=iters)
            L = res["lines"]
            steal, fold, lines = _outcomes(st, k)
            if k == m - 2:
                fold_to_bb = fold
            dist = [(L["steal"], steal)]
            for i, (p, e) in L["called"].items():
                win, lose = lines[i]
                dist += [(p * e, win), (p * (1 - e), lose)]
            for p, after in dist:
                if p > 0:
                    v = I.icm(after, pays)
                    for j in range(m):
                        eq[j] += reach * p * v[j]
            reach *= 1 - L["jam"]
        if reach > 1e-12 and fold_to_bb is not None:   # everyone folds: the big blind's walk
            v = I.icm(fold_to_bb, pays)
            for j in range(m):
                eq[j] += reach * v[j]
        if cache is not None:
            cache[key] = eq
    out = list(eq_now)   # (the players already out keep their plain ICM share)
    for pos, i in enumerate(order):
        out[i] = eq[pos]
    return out


def fgs(stacks, payouts):
    """FGS equity of every player (same units as payouts)."""
    return next_hand(stacks, payouts)


def fgs_value(payouts, iters=FGS_ITERS):
    """A value function for icm_study's solvers (solve_jam, solve_call, risk_premiums)."""
    cache = {}

    def value(stacks, who):
        eq = next_hand(stacks, payouts, iters, cache)
        return {i: eq[i] for i in who}
    return value
