"""Every graded decision you make, kept across sessions: a report per spot and the weights
for "Drill my leaks".

The trainer appends one line per graded decision (Play, Drill, Spots, Flop sim, Final
table) to decision_log.jsonl; hand_history.py --log adds the push/fold spots from your
GGPoker hands. A spot is (situation, position, depth band), e.g. "Vs open · BB · 10-25 bb".

    python decision_log.py                 the report (Markdown) for everything logged
    python decision_log.py --days 30       only the last 30 days
    python decision_log.py --out report.md
    python decision_log.py --hands 5       your last 5 hands in full (hand_log.jsonl)
"""

import argparse
import datetime
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

FILE = Path(__file__).resolve().parent / "decision_log.jsonl"
HAND_FILE = Path(__file__).resolve().parent / "hand_log.jsonl"   # every hand you played
BANDS = ((10, "under 10 bb"), (25, "10-25 bb"), (50, "25-50 bb"), (1e9, "50+ bb"))
MIN_ACCEPT = 0.15     # Drill my leaks: even your best spots still come up sometimes
RECENT_DAYS = 14      # the trend compares the last two weeks with before


def band(depth):
    if depth is None:
        return "?"
    for top, name in BANDS:
        if depth <= top:
            return name
    return BANDS[-1][1]


def spot_key(spot, position, depth):
    return f"{spot} · {position} · {band(depth)}"


def record(mode, street, spot, position, depth, hand, you, best, right, loss_bb=None,
           source="trainer", ref=None, path=None, graded_by=None, extra=None):
    """Append one decision. Never raises: a full disk mustn't stop a hand."""
    rec = {"t": datetime.datetime.now().isoformat(timespec="seconds"), "src": source,
           "mode": mode, "street": street, "spot": spot, "pos": position,
           "depth": None if depth is None else round(float(depth), 1), "hand": hand,
           "you": you, "best": best, "right": bool(right)}
    if loss_bb is not None:
        rec["loss_bb"] = round(float(loss_bb), 3)
    if ref:
        rec["ref"] = ref
    if graded_by:     # "ranges" (preflop), "solve" (a flop solve), "bot" (no solve: not graded)
        rec["graded_by"] = graded_by
    if extra:
        rec.update(extra)
    try:
        with open(path or FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    _CACHE.clear()
    return rec


def record_hand(rec, path=None):
    """Append one whole hand (cards, board, actions, result) to hand_log.jsonl."""
    rec = {"t": datetime.datetime.now().isoformat(timespec="seconds"), **rec}
    try:
        with open(path or HAND_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    return rec


def load_hands(path=None, last=None):
    out = []
    try:
        lines = Path(path or HAND_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines[-last:] if last else lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out


def hand_text(h):
    """One hand as text, the way a hand history reads."""
    head = f"{h['t']}  {h.get('mode', '')}"
    if h.get("event"):
        head += f"  \u00b7  {h['event']}"
    out = [head]
    for p in h.get("players", []):
        you = "  <- you" if p.get("you") else ""
        out.append(f"  {p['pos']:<5} {p['stack_bb']:>6.1f} bb  {' '.join(p.get('cards') or [])}"
                   f"  {p.get('name', '')}{you}")
    street = None
    for a in h.get("actions", []):
        if a["street"] != street:
            street = a["street"]
            n = {"flop": 3, "turn": 4, "river": 5}.get(street)
            board = f"  [{' '.join(h.get('board', [])[:n])}]" if n else ""
            out.append(f" {street.upper()}{board}")
        amt = f" {a['bb']:g} bb" if a.get("bb") else ""
        out.append(f"   {a['pos']:<5} {a['action']}{amt}")
    for d in h.get("decisions", []):
        mark = {True: "right", False: "WRONG", None: "not graded"}[d.get("right")]
        out.append(f"  you ({d['street']}): {d['you']}  \u00b7  reference {d['best']}  "
                   f"\u00b7  {mark} ({d.get('graded_by', '?')})")
    res = h.get("result_bb")
    if res is not None:
        out.append(f"  result: {res:+.1f} bb")
    return "\n".join(out)


def load(path=None, days=None, ungraded=False):
    """The logged decisions. Postflop decisions with no solve for the flop (graded_by
    "bot": only the bot's own guess) aren't grades: left out unless ungraded=True."""
    p = Path(path or FILE)
    out = []
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    since = (datetime.datetime.now() - datetime.timedelta(days=days)) if days else None
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if since and datetime.datetime.fromisoformat(r["t"]) < since:
            continue
        if r.get("graded_by") == "bot" and not ungraded:
            continue
        out.append(r)
    return out


def logged_refs(path=None):
    """The refs (e.g. GG hand ids) already in the log: imports skip them."""
    return {r["ref"] for r in load(path) if r.get("ref")}


def summarize(recs, now=None):
    """Per spot: decisions, right, accuracy, bb lost (where known), recent vs earlier
    accuracy. Sorted worst first (by weakness)."""
    now = now or datetime.datetime.now()
    cut = now - datetime.timedelta(days=RECENT_DAYS)
    g = defaultdict(lambda: {"n": 0, "right": 0, "loss": 0.0, "rn": 0, "rr": 0, "on": 0, "or": 0,
                             "hands": defaultdict(int)})
    for r in recs:
        k = spot_key(r["spot"], r["pos"], r.get("depth"))
        a = g[k]
        a["n"] += 1
        a["right"] += r["right"]
        a["loss"] += r.get("loss_bb", 0.0) or 0.0
        recent = datetime.datetime.fromisoformat(r["t"]) >= cut
        a["rn" if recent else "on"] += 1
        a["rr" if recent else "or"] += r["right"]
        if not r["right"] and r.get("hand"):
            a["hands"][r["hand"]] += 1
    rows = []
    for k, a in g.items():
        rows.append({"spot": k, "n": a["n"], "right": a["right"], "acc": a["right"] / a["n"],
                     "loss_bb": a["loss"], "weakness": weakness(a["n"], a["right"]),
                     "recent": a["rr"] / a["rn"] if a["rn"] else None,
                     "earlier": a["or"] / a["on"] if a["on"] else None,
                     "missed": sorted(a["hands"], key=lambda h: -a["hands"][h])[:5]})
    rows.sort(key=lambda r: (-r["weakness"], -r["n"]))
    return rows


def weakness(n, right):
    """Your miss rate in a spot, smoothed so a spot seen twice doesn't count as 0% or 100%."""
    return (n - right + 1) / (n + 2)


# ------------------------------------------------------------------ Drill my leaks

_CACHE = {}


def weights(path=None):
    """{spot key: chance a Drill decision in that spot is kept}: your weakest spot 1.0, the
    others by their miss rate against it (at least MIN_ACCEPT); spots never played 0.5 of
    the weakest's, so new spots still come up."""
    key = str(path or FILE)
    if key not in _CACHE:
        rows = summarize(load(path))
        top = max((r["weakness"] for r in rows), default=0.5)
        _CACHE[key] = ({r["spot"]: max(MIN_ACCEPT, r["weakness"] / top) for r in rows},
                       max(MIN_ACCEPT, 0.5 / top) if top else 1.0)
    return _CACHE[key]


def keep(spot, position, depth, rng=random, path=None):
    """Drill my leaks: play this decision (True) or let it be auto-played (False)."""
    w, unseen = weights(path)
    return rng.random() < w.get(spot_key(spot, position, depth), unseen)


# ------------------------------------------------------------------ the report

def _pct(v):
    return "-" if v is None else f"{100 * v:.0f}%"


def report(recs, min_n=3):
    if not recs:
        return "# Your decisions\n\nNothing logged yet: play some hands in the trainer.\n"
    rows = summarize(recs)
    n = len(recs)
    right = sum(r["right"] for r in recs)
    by_mode = defaultdict(lambda: [0, 0])
    for r in recs:
        m = by_mode["GG hands" if r.get("src") == "gg" else r["mode"]]
        m[0] += 1
        m[1] += r["right"]
    first, last = recs[0]["t"][:10], recs[-1]["t"][:10]
    out = ["# Your decisions", "",
           f"{n} graded decisions ({first} to {last}), {100 * right / n:.0f}% matching the "
           f"solver / bot.", "",
           "| Mode | Decisions | Right |", "|---|---|---|"]
    for m, (k, ok) in sorted(by_mode.items(), key=lambda x: -x[1][0]):
        out.append(f"| {m} | {k} | {100 * ok / k:.0f}% |")
    weak = [r for r in rows if r["n"] >= min_n]
    out += ["", f"## Weakest spots (at least {min_n} decisions)", "",
            "| Spot | Decisions | Right | Last 2 weeks | Before | bb lost | Hands you missed most |",
            "|---|---|---|---|---|---|---|"]
    for r in weak[:15]:
        out.append(f"| {r['spot']} | {r['n']} | {_pct(r['acc'])} | {_pct(r['recent'])} | "
                   f"{_pct(r['earlier'])} | {r['loss_bb']:.1f} | {', '.join(r['missed']) or '-'} |")
    if not weak:
        out.append("| (not enough decisions per spot yet) | | | | | | |")
    best = sorted((r for r in rows if r["n"] >= min_n and r["acc"] >= 0.7),
                  key=lambda r: r["weakness"])[:5]
    if best:
        out += ["", "## Strongest spots", ""]
        out += [f"- {r['spot']}: {_pct(r['acc'])} of {r['n']}" for r in best]
    out += ["", "\"Drill my leaks\" (Drill > Spot) deals the spots at the top of the first "
            "table more often."]
    return "\n".join(out) + "\n"


def report_text(recs, min_n=3):
    """The report as plain text with aligned columns (the trainer's My report window)."""
    out = []
    for line in report(recs, min_n).splitlines():
        if line.startswith("|---"):
            continue
        out.append(line)
    rows = [l for l in out if l.startswith("|")]
    if not rows:
        return "\n".join(l.lstrip("#").strip() for l in out) + "\n"
    # Align each table's columns.
    text, table = [], []

    def flush():
        if not table:
            return
        cells = [[c.strip() for c in r.strip("|").split("|")] for r in table]
        widths = [max(len(r[k]) for r in cells if k < len(r)) for k in range(len(cells[0]))]
        for r in cells:
            text.append("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip())
        table.clear()
    for line in out:
        if line.startswith("|"):
            table.append(line)
            continue
        flush()
        text.append(line.lstrip("#").strip().upper() if line.startswith("#") else line)
    flush()
    return "\n".join(text) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Report on every graded decision you've logged.")
    ap.add_argument("--days", type=int, help="only the last N days")
    ap.add_argument("--min", type=int, default=3, help="decisions a spot needs to be listed")
    ap.add_argument("--out", help="write the report to this Markdown file")
    ap.add_argument("--hands", type=int, help="print your last N hands (hand_log.jsonl)")
    a = ap.parse_args(argv)
    if a.hands:
        sys.stdout.write("\n\n".join(hand_text(h) for h in load_hands(last=a.hands)) + "\n")
        return
    text = report(load(days=a.days), a.min)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
        print(f"Report written to {a.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
