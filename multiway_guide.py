"""A one-page guide to multiway preflop spots, built from your solver ranges.

    python multiway_guide.py                  # writes multiway_guide.html
    python multiway_guide.py --out guide.html

Two spots, at every depth your sims have:
  * You face an open and one caller: squeeze, call (the big blind only) or fold.
  * You opened, someone called, and a player behind squeezes: continue or fold.

The charts average every opener (and caller) of a group: early openers (UTG, UTG1, LJ)
and late openers (HJ, CO, BTN, SB), so one chart covers a family of spots. Hands played
at least 70% of the time count as "do it", 30-70% as "either is fine" (the 70/30 rule).

Your MonkerSolver trees give only the big blind the option to flat behind a caller:
everyone else squeezes or folds. That is a common simplification, so the guide marks the
overcall and limper rules as rules of thumb, not solver output. Where the three-way equity
table is there (solver/equity3.py, built once), the page adds the approximate model's charts
(solver/multiway_model.py) for overcalls and for the BB against an open and two callers;
--no-model leaves them out.
"""

import argparse
import html
import json
from pathlib import Path

import range_book as rb

HERE = Path(__file__).resolve().parent
EARLY = ("UTG", "UTG1", "LJ")
GROUPS = (("early", "an early opener (UTG, UTG1, LJ)"), ("late", "a late opener (HJ, CO, BTN)"))
DO, MIXED = 0.7, 0.3
COL = {"Squeeze": "#e3b23c", "4-bet": "#e48b3b", "All-in": "#c8478a", "Call": "#2ea873",
       "Fold": rb.COLOURS["Fold"]}


def _tokens(spot):
    parts = spot.split("_")
    toks = [rb.TOKEN.match(t) for t in parts[1:]]
    if parts[0] not in rb.POSITIONS or not all(toks):
        return None, None
    return parts[0], [(m.group(1), m.group(2)) for m in toks]


def group_of(pos):
    return "early" if pos in EARLY else "late"


def vs_open_caller(table, depth):
    """{hero: {group: [spot]}}: an open, exactly one caller, then you."""
    out = {}
    for spot, depths in table.items():
        if depth not in depths:
            continue
        hero, toks = _tokens(spot)
        if (hero and len(toks) == 2 and toks[0][1] == "r" and toks[1][1] == "c"
                and hero not in (toks[0][0], toks[1][0])):
            out.setdefault(hero, {}).setdefault(group_of(toks[0][0]), []).append(spot)
    return out


def opener_vs_squeeze(table, depth):
    """{hero: [spot]}: you opened, one player called, a player behind raised."""
    out = {}
    for spot, depths in table.items():
        if depth not in depths:
            continue
        hero, toks = _tokens(spot)
        if (hero and len(toks) == 3 and toks[0] == (hero, "r") and toks[1][1] == "c"
                and toks[2][1] == "r"):
            out.setdefault(hero, []).append(spot)
    return out


def average(table, spots, depth, raise_name="Squeeze"):
    """The spots' strategies averaged, as {label: {hand: frequency}}."""
    acc = {}
    for spot in spots:
        for a, hands in table[spot][depth].items():
            lab = "Call" if a == "call" else "All-in" if a == "allin" else raise_name
            d = acc.setdefault(lab, {})
            for h, f in hands.items():
                d[h] = d.get(h, 0.0) + float(f) / len(spots)
    return acc


def share(freqs):
    return sum(f * rb.combos(h) for h, f in freqs.items()) / 1326


def _runs(items, order):
    """Split items (in `order`) into runs of neighbours: [[a, b, c], [e], ...]."""
    runs, last = [], None
    for x in sorted(items, key=order.index):
        if last is not None and order.index(x) == order.index(last) + 1:
            runs[-1].append(x)
        else:
            runs.append([x])
        last = x
    return runs


def compress(hands):
    """'99+ 55-22 AJs+ K9s-K6s AQo+' style text for a set of hand types."""
    hands, ranks, out = set(hands), rb.RANKS, []
    for run in _runs([r for r in ranks if r + r in hands], ranks):
        if run[0] == "A" and len(run) >= 2:
            out.append(run[-1] * 2 + "+")
        elif len(run) >= 3:
            out.append(f"{run[0] * 2}-{run[-1] * 2}")
        else:
            out += [r + r for r in run]
    for suit in ("s", "o"):
        for i, hi in enumerate(ranks):
            kicks = [k for k in ranks[i + 1:] if hi + k + suit in hands]
            for run in _runs(kicks, ranks):
                if run[0] == ranks[i + 1] and len(run) >= 2:
                    out.append(hi + run[-1] + suit + "+")
                elif len(run) >= 3:
                    out.append(f"{hi}{run[0]}{suit}-{hi}{run[-1]}{suit}")
                else:
                    out += [hi + k + suit for k in run]
    return " ".join(out) or "nothing"


def summary(acc, aggressive):
    """(hands to play >= 70%, hands to mix, share of hands played)."""
    hands = [h for row in rb.hand_grid() for h in row]
    total = {h: sum(acc.get(lab, {}).get(h, 0.0) for lab in acc) for h in hands}
    aggr = {h: sum(acc.get(lab, {}).get(h, 0.0) for lab in aggressive) for h in hands}
    return ([h for h in hands if aggr[h] >= DO],
            [h for h in hands if MIXED < aggr[h] < DO],
            [h for h in hands if total[h] >= DO],
            [h for h in hands if MIXED < total[h] < DO],
            sum(total[h] * rb.combos(h) for h in hands) / 1326)


ORDER = ("All-in", "4-bet", "Squeeze", "Call")


def _labels(acc):
    return [lab for lab in ORDER if lab in acc]


def grid(acc):
    rows = []
    for row in rb.hand_grid():
        cells = []
        for h in row:
            mix = [(lab, acc[lab].get(h, 0.0)) for lab in _labels(acc)
                   if acc[lab].get(h, 0.0) > 0.01]
            played = min(1.0, sum(f for _, f in mix))
            if played < 0.99:
                mix.append(("Fold", 1 - played))
            bars = "".join(f'<span style="width:{100 * f:.0f}%;background:{COL[lab]}"></span>'
                           for lab, f in mix)
            tip = ", ".join(f"{lab} {100 * f:.0f}%" for lab, f in mix)
            cells.append(f'<div class="c{"" if played > 0.01 else " n"}" title="{h}: {tip}">'
                         f"{bars}<b>{h}</b></div>")
        rows.append("".join(cells))
    return '<div class="grid">' + "".join(rows) + "</div>"


def legend(acc):
    parts = [f'<span><i style="background:{COL[lab]}"></i>{lab} {100 * share(acc[lab]):.1f}%</span>'
             for lab in _labels(acc) if share(acc[lab]) >= 0.0005]
    fold = 1 - sum(share(acc[lab]) for lab in acc)
    parts.append(f'<span><i style="background:{COL["Fold"]}"></i>Fold {100 * fold:.0f}%</span>')
    return '<div class="legend">' + "".join(parts) + "</div>"


def _card(title, acc, rule, spots):
    n = len(spots)
    return (f'<div class="card"><h3>{title}</h3>{legend(acc)}{rule}{grid(acc)}'
            f'<p class="note">Average of {n} spot{"" if n == 1 else "s"}.</p></div>')


def _hands():
    return [h for row in rb.hand_grid() for h in row]


def caller_rule(acc):
    """The text rule for an open + a caller: squeeze list, and for the BB the calls or folds,
    whichever list is shorter."""
    sq, sqm, cont, _, played = summary(acc, ("Squeeze", "All-in"))
    rule = f"<p><b>Squeeze (or jam):</b> {compress(sq)}"
    if sqm:
        rule += f"<br><b>Either squeeze or {'call' if 'Call' in acc else 'fold'}:</b> {compress(sqm)}"
    if "Call" in acc:
        calls = [h for h in cont if h not in sq and h not in sqm]
        folds = [h for h in _hands() if h not in cont and h not in sq and h not in sqm]
        fold_text, call_text = compress(folds), compress(calls)
        if len(fold_text) < len(call_text):
            rule += f"<br><b>Fold:</b> {fold_text}<br><b>Call</b> the rest"
        else:
            rule += f"<br><b>Call:</b> {call_text}<br><b>Fold</b> the rest"
    else:
        rule += "<br><b>Fold</b> the rest"
    return rule + f". You play {100 * played:.0f}% of hands.</p>"


def depth_section(table, depth):
    out = []
    voc = vs_open_caller(table, depth)
    if voc:
        out.append("<h2>You face an open and one caller</h2>")
        for hero in rb.POSITIONS:
            for g, gname in GROUPS:
                spots = voc.get(hero, {}).get(g)
                if spots:
                    acc = average(table, spots, depth)
                    out.append(_card(f"{hero} vs {gname} + a caller", acc, caller_rule(acc), spots))
    ovs = opener_vs_squeeze(table, depth)
    if ovs:
        out.append("<h2>You opened, got called, and someone squeezes</h2>")
        for hero in rb.POSITIONS:
            spots = ovs.get(hero)
            if not spots:
                continue
            acc = average(table, spots, depth, raise_name="4-bet")
            _, _, cont, contm, played = summary(acc, ())
            first_in = table.get(hero, {}).get(depth, {})
            opens = sum(share(v) for a, v in first_in.items() if a != "allin")
            hu = [s for s in table if s.startswith(f"{hero}_{hero}r_") and s.count("_") == 2
                  and s.endswith("r") and depth in table[s]]
            hu_cont = (sum(sum(share(v) for v in table[s][depth].values()) for s in hu) / len(hu)
                       if hu else 0)
            ratio = ""
            if opens:
                ratio = f" You keep {100 * played / opens:.0f}% of your opens"
                ratio += (f", against {100 * hu_cont / opens:.0f}% versus a heads-up 3-bet."
                          if hu_cont else ".")
            rule = (f"<p><b>Continue:</b> {compress(cont)}"
                    + (f"<br><b>Either:</b> {compress(contm)}" if contm else "")
                    + f"<br><b>Fold</b> the rest.{ratio}</p>")
            out.append(_card(f"{hero} opened, a caller, then a squeeze", acc, rule, spots))
    return "\n".join(out)



def model_section(table, depth, model):
    """Charts from solver/multiway_model.py for the spots the sims leave out: overcalls
    behind a caller (CO, BTN, SB) and the BB against an open and two callers."""
    voc = vs_open_caller(table, depth)
    hands = _hands()
    out = ['<h2>Model charts: overcalls and two callers</h2><p class="note">Not solver output: '
           "an approximate model (opponents on your sims' ranges, equity plus realisation, "
           "matched to your sims' BB calls). Use it for 'close or nowhere near'.</p>"]
    for hero in ("CO", "BTN", "SB"):
        for g, gname in GROUPS:
            spots = voc.get(hero, {}).get(g)
            if not spots:
                continue
            evs = []
            for spot in spots:
                _, o, c = spot.split("_")
                res = model.vs_open_caller(hero, o[:-1], c[:-1])
                if res is not None:
                    evs.append(res[0])
            if not evs:
                continue
            ev = sum(evs) / len(evs)
            sims = average(table, spots, depth)
            sq = {h: sum(sims.get(lab, {}).get(h, 0.0) for lab in ("Squeeze", "All-in"))
                  for h in hands}
            acc = {"Squeeze": {h: sq[h] for h in hands if sq[h] > 0},
                   "Call": {h: 1 - sq[h] for i, h in enumerate(model.names)
                            if ev[i] > 0 and sq[h] < 0.5}}
            calls = sorted(acc["Call"], key=lambda h: -ev[model.idx[h]])
            close = [h for h in calls if ev[model.idx[h]] < 0.1]
            rule = (f"<p><b>Squeeze (sims):</b> {compress([h for h in hands if sq[h] >= 0.5])}"
                    f"<br><b>Call (model):</b> {compress(calls) if calls else 'nothing'}"
                    + (f"<br><b>Barely worth it</b> (under 0.1 bb): {compress(close)}" if close else "")
                    + "<br><b>Fold</b> the rest.</p>")
            out.append(_card(f"{hero} vs {gname} + a caller: overcall?", acc, rule, evs))
    # The BB against an open and two callers
    for g, gname in GROUPS:
        evs = []
        openers = [p for p in rb.POSITIONS[:6] if group_of(p) == g]
        for o in openers:
            later = rb.POSITIONS[rb.POSITIONS.index(o) + 1:6]
            for i, c1 in enumerate(later):
                for c2 in later[i + 1:]:
                    ev = model.vs_open_two_callers(o, c1, c2)
                    if ev is not None:
                        evs.append(ev)
        if not evs:
            continue
        ev = sum(evs) / len(evs)
        calls = [h for i, h in enumerate(model.names) if ev[i] > 0]
        acc = {"Call": {h: 1.0 for h in calls}}
        folds = [h for h in hands if h not in calls]
        text = (f"<b>Fold:</b> {compress(folds)}<br><b>Call</b> the rest"
                if len(compress(folds)) < len(compress(calls)) else
                f"<b>Call:</b> {compress(calls)}<br><b>Fold</b> the rest")
        rule = (f"<p>{text}. Squeeze your best hands as against one caller. "
                f"You play {100 * share(acc['Call']):.0f}% of hands.</p>")
        out.append(_card(f"BB vs {gname} + two callers (model)", acc, rule, evs))
    return "\n".join(out)

SUMMARY = """
<div class="card rules"><h3>The short version</h3>
<p><b>Open and a caller in front of you (not in the BB):</b> squeeze or fold, no flat calls.
Squeeze about 6-10% of hands: roughly 99+, ATs+, KTs+, AQo+ against an early opener; add
77-88, A8s-A9s, QTs+, AJo against a late opener or from the SB.</p>
<p><b>In the BB against an open and a caller:</b> you get a great price, so play wide (50-70%
of hands at 20-40 bb, 40-50% at 60 bb). Squeeze the top (about TT+, AQ+, KJs);
fold the weak offsuit hands.</p>
<p><b>You opened, got a caller, and someone squeezes:</b> keep only about 30% of your opens
(against 50-70% versus a heads-up 3-bet): about 99+, AJs+, KTs+, AQo+, tighter from early
seats. The caller behind you makes everything else a fold.</p>
<p><b>Open and two callers, in the BB (model):</b> don't widen because of the price: call
about as wide as against one caller at 20-40 bb, tighter at 60 bb.</p>
<p class="note">Pick your depth above for the exact charts. The 50 bb sim is an unfinished
snapshot. Charts marked "model" are approximate; 100 bb plays like 60 bb there.</p></div>
"""

RULES = """
<h2>Rules of thumb (not from the solver)</h2>
<div class="card rules">
<p><b>Overcalling behind a caller.</b> Your sims only let the big blind flat here. The
model charts (pick a depth) find overcalls worth only 1-2% of hands, all close to zero:
mostly 66-88 and a few suited broadways on the BTN. So squeeze or fold is nearly right.
Small pairs 22-55 don't make it at 20-60 bb; the model can't see their set value at 100 bb,
so there a BTN overcall with them is your call. From the SB: squeeze or fold.</p>
<p><b>Against limpers</b> (no model: with a guessed limper range it rated limping behind
with almost anything as profitable, which it isn't). Raise to 3 bb plus 1 bb per limper with roughly the top half of
your open range from that seat. Limp behind only from the BTN or SB, at 40 bb or more, with
small pairs and suited connectors. In the BB, raise your strong hands and check the rest.</p>
<p><b>After the flop, three or more players.</b> A raise or check-raise means two pair or
better. With one pair, call once at most, and never get all in. Don't jam draws into two
players. These three rules cover your eight biggest multiway losses.</p>
</div>
"""

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Multiway preflop guide</title>
<style>
:root{--bg:#0f1115;--card:#181c23;--text:#e8eaf0;--dim:#8b93a3;--accent:#8b7cf6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);padding:10px 12px 8px;
border-bottom:1px solid #232834}h1{font-size:17px;margin:0 0 6px}
.row{display:flex;flex-wrap:wrap;gap:6px}button{background:var(--card);color:var(--dim);
border:0;border-radius:7px;padding:6px 10px;font:inherit;font-size:13px;cursor:pointer}
button.on{background:var(--accent);color:#fff}main{padding:10px 12px 40px;max-width:760px;
margin:0 auto}h2{font-size:16px;margin:18px 0 8px}h3{font-size:15px;margin:0 0 4px}
.card{background:var(--card);border-radius:12px;padding:10px;margin:0 0 14px;
break-inside:avoid}.card p{margin:6px 0}.note{color:var(--dim);font-size:12px}
.legend{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:12px;color:var(--dim)}
.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:4px;
vertical-align:-1px}.grid{display:grid;grid-template-columns:repeat(13,1fr);gap:2px;
margin-top:6px}.c{position:relative;aspect-ratio:1.25;border-radius:3px;overflow:hidden;
background:#13161c;display:flex}.c span{flex:none;height:100%}.c b{position:absolute;
inset:0;display:flex;align-items:center;justify-content:center;
font-size:clamp(8px,2.3vw,12px);font-weight:600;color:#fff;text-shadow:0 0 2px #000}
.c.n b{color:#3a4150;text-shadow:none}.depth{display:none}.depth.on{display:block}
.rules p{margin:8px 0}
@media print{header{position:static}.depth{display:block;page-break-before:always}
body{background:#fff;color:#000}.card{background:#fff;border:1px solid #ccc}}
</style></head><body>
<header><h1>Multiway preflop guide</h1><div class="row" id="tabs">__TABS__</div>
<div class="note">From your MonkerSolver sims. Squeeze = re-raise after an open and a call.
70/30 rule: play hands shown 70%+ of the time; 30-70% either way is fine.</div></header>
<main>__SUMMARY__
__BODY__
__RULES__</main>
<script>
const tabs=[...document.querySelectorAll("#tabs button")];
function show(d){tabs.forEach(b=>b.classList.toggle("on",b.dataset.d===d));
document.querySelectorAll(".depth").forEach(s=>s.classList.toggle("on",s.dataset.d===d))}
tabs.forEach(b=>b.onclick=()=>show(b.dataset.d));show(__FIRST__);
</script></body></html>
"""


def depths_with_spots(table):
    ds = set()
    for spot, depths in table.items():
        hero, toks = _tokens(spot)
        if hero and len(toks) == 2 and toks[0][1] == "r" and toks[1][1] == "c":
            ds.update(d for d in depths if d and d >= 15)
    return sorted(ds)


def write_page(table, out, depths=None, model=None):
    """model: a function depth -> solver.multiway_model.Model, or None for no model charts."""
    depths = depths or depths_with_spots(table)
    tabs, body = [], []
    for d in depths:
        key = f"{d:g}"
        tabs.append(f'<button data-d="{key}">{key} bb</button>')
        src = html.escape(rb.SOURCES.get(int(d), "your ranges"))
        body.append(f'<section class="depth" data-d="{key}"><p class="note">{key} bb: {src}.</p>'
                    f"{depth_section(table, d)}"
                    f"{model_section(table, d, model(d)) if model and d >= 20 else ''}</section>")
    first = json.dumps(f"{depths[len(depths) // 2]:g}") if depths else '""'
    page = (PAGE.replace("__TABS__", "".join(tabs)).replace("__BODY__", "\n".join(body))
            .replace("__SUMMARY__", SUMMARY).replace("__RULES__", RULES).replace("__FIRST__", first))
    Path(out).write_text(page, encoding="utf-8")
    return len(depths), len(page)


def main():
    ap = argparse.ArgumentParser(description="Multiway preflop guide from your ranges.")
    ap.add_argument("--out", default=str(HERE / "multiway_guide.html"))
    ap.add_argument("--no-model", action="store_true",
                    help="leave out the model's overcall and two-caller charts")
    a = ap.parse_args()
    table = rb.load_table()
    model = None
    if not a.no_model:
        from solver.multiway_model import Model, load_eq3
        eq3 = load_eq3()          # built once (a few minutes, needs a C compiler)
        if eq3 is not None:
            model = lambda d: Model(d, table=table, eq3=eq3)    # noqa: E731
    n, size = write_page(table, a.out, model=model)
    print(f"{n} depths written to {a.out} ({size / 1e3:.0f} kB)")


if __name__ == "__main__":
    main()
