"""Sanity audit of every preflop chart the range book shows (range_book.py).

    python range_audit.py                 -> prints the report
    python range_audit.py --out audit.md

Checks, biggest findings first:
  sums       a hand's action frequencies add up to more than 100%
  order      a worse hand plays more often than a better hand in the same family
             (kicker one up, top card one up, connector one up, pair one up), among the
             hands that reach the spot (after your open: the hands you open). Only for
             first in, vs jam and vs 3-bet jam: there a better hand should never play
             less. (Facing opens and 3-bets, A5s 3-betting while A9s folds is a bluff
             choice, not an error, so those situations are left out.)
  position   at the same depth a later seat opens a narrower range than an earlier one
  depth      a seat's first-in range, or the BB's defence vs the BTN, jumps between
             neighbouring depths by more than the step size would explain
"""

import argparse
from collections import defaultdict

import range_book as R

ORDER_SITS = ("First in", "Vs jam", "Vs 3-bet jam")
OPENERS = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN"]


def play(acts, h):
    """How often the hand doesn't fold (0..1), and the raw sum of the actions."""
    total = sum(float(a.get(h, 0.0)) for a in acts.values())
    return min(1.0, total), total


def kind(r, c):
    return "p" if r == c else "s" if r < c else "o"


def connector(r, c):
    return min(r, c) > 0 and abs(r - c) <= 3


def stronger(r, c):
    """Cells one step better in the hand's families (same rules as the quiz's quirks)."""
    k = kind(r, c)
    if k == "p":
        dirs = [(-1, -1)]
    elif k == "s":
        dirs = [(0, -1), (-1, 0), (-1, -1)]
    else:
        dirs = [(-1, 0), (0, -1), (-1, -1)]
    for dr, dc in dirs:
        rr, cc = r + dr, c + dc
        if not (0 <= rr < 13 and 0 <= cc < 13) or kind(rr, cc) != k:
            continue
        if dr and dc and k != "p" and not (connector(r, c) and connector(rr, cc)):
            continue
        if not (dr and dc) and connector(r, c) and (dr if k == "s" else dc):
            continue
        yield rr, cc


def first_in_share(acts):
    return sum(play(acts, h)[0] * R.combos(h) for row in R.hand_grid() for h in row) / 1326


def audit(table):
    grid = R.hand_grid()
    idx = R.index(table, R.MAIN)
    out = defaultdict(list)          # check -> [(size, text)]
    for d in sorted(idx):
        for sit, heroes in idx[d].items():
            for hero, lines in heroes.items():
                for line, spot in lines.items():
                    acts = table[spot][d]
                    reach = R.reach(table, spot, d)
                    name = f"{d:g} bb {hero} {line if sit != 'First in' else 'first in'}"
                    for r in range(13):
                        for c in range(13):
                            h = grid[r][c]
                            p, tot = play(acts, h)
                            if tot > 1.01:
                                out["sums"].append((tot - 1, f"{name}: {h} adds up to {tot:.0%}"))
                            if sit not in ORDER_SITS:
                                continue
                            if reach and reach.get(h, 0) < R.REACHED:
                                continue        # you never get here with this hand
                            for rr, cc in stronger(r, c):
                                better = grid[rr][cc]
                                if reach and reach.get(better, 0) < R.REACHED:
                                    continue
                                gap = p - play(acts, better)[0]
                                if gap >= 0.3:
                                    out["order"].append((gap, f"{name}: {h} plays {p:.0%} but "
                                                         f"the better {better} {play(acts, better)[0]:.0%}"))
        fi = idx[d].get("First in", {})
        shares = {p: first_in_share(table[fi[p]["First in"]][d]) for p in OPENERS
                  if p in fi and "First in" in fi[p]}
        seats = [p for p in OPENERS if p in shares]
        for a, b in zip(seats, seats[1:]):
            if shares[b] + 0.01 < shares[a]:
                out["position"].append((shares[a] - shares[b], f"{d:g} bb: {b} opens "
                                        f"{shares[b]:.1%}, less than {a} {shares[a]:.1%}"))
    # Depth: first-in share per seat, and BB vs BTN open, across neighbouring depths.
    series = defaultdict(dict)
    for d in idx:
        for hero, lines in idx[d].get("First in", {}).items():
            series[f"{hero} first in"][d] = first_in_share(table[lines["First in"]][d])
        bb = idx[d].get("Vs open", {}).get("BB", {}).get("vs BTN open")
        if bb:
            series["BB vs BTN open"][d] = first_in_share(table[bb][d])
    for label, s in series.items():
        ds = sorted(s)
        for a, b in zip(ds, ds[1:]):
            jump = abs(s[b] - s[a])
            # Ranges move a lot below 15 bb (jam or fold); allow 3 points per bb there,
            # and 1.5 points per 5 bb deeper, plus 4 points of noise.
            allow = 0.04 + (0.03 * (b - a) if b <= 15 else 0.015 * (b - a) / 5)
            if jump > allow:
                out["depth"].append((jump - allow, f"{label}: {s[a]:.1%} at {a:g} bb -> "
                                     f"{s[b]:.1%} at {b:g} bb"))
    for v in out.values():
        v.sort(reverse=True)
    return out


def report(out, top=15):
    lines = ["# Range audit", ""]
    names = {"sums": "Frequencies over 100%", "order": "Hand order (a worse hand plays more)",
             "position": "Position (a later seat opens less)", "depth": "Depth jumps"}
    for k, title in names.items():
        v = out.get(k, [])
        lines.append(f"## {title}: {len(v)}")
        lines += [f"- {t}" for _, t in v[:top]]
        if len(v) > top:
            lines.append(f"- ... and {len(v) - top} more")
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Sanity audit of every preflop chart.")
    ap.add_argument("--out")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    text = report(audit(R.load_table()), a.top)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    print(text)


if __name__ == "__main__":
    main()
