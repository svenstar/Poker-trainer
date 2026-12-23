"""Every preflop range the trainer plays, to look through: by stack depth, situation, your
position and the line before you.

The ranges are your sims in my_ranges/ plus your charts in study_ranges/ (the charts win
where both have a spot), the same ones the trainer's bots play. In the trainer: the
"Ranges" button (Drill > Setup) opens the browser. As a page for your phone or to print:

    python range_book.py                    -> range_book.html (main situations, every depth)
    python range_book.py --all-lines        also multiway and 4-bet lines (a much bigger page)
    python range_book.py --out ~/Desktop/ranges.html

Situations: first in (RFI), facing an open, facing a 3-bet after your open, facing a
first-in all-in, facing a 3-bet all-in after your open, facing limps, facing an open
plus a caller (in these Monker trees only the BB may flat behind a caller; other seats
squeeze or fold), facing a squeeze after your open; "other lines" are the rest (4-bets,
jams with callers...).

The page has three tabs. Charts: the ranges. Quiz: pick depths, situations and positions
(none picked = all), get dealt a hand in one of those spots and tap your action. It's
graded on the chart at once with the 70/30 rule (an action at 70% or more is the only right
one, one under 30% is wrong, in between either is fine) and shows the chart with your hand
marked. "Transitions" deals one hand through a ladder (down the stack 60 to 7 bb, across
positions first in, or late-position battles down the stack) and then shows where the
right action flips. "Border hands" deals mostly hands near the edge of the range, so trash folds come
up rarely; "Weak spots first" deals the spots you miss most more often. Stats: accuracy by
situation, position, depth and spot, with the hands you miss. It's all kept in the
browser (localStorage). Open the page as range_book.html#quiz to start in the quiz.
After your own open (vs 3-bet, vs 3-bet jam) the hands you don't open are faded on the
chart and never dealt: the solver's answer for them is noise. Solver quirks (a dot on the
chart) also accept the action of the hand's family neighbours; see quirk() in the page.
range_audit.py checks every chart for order, position and depth oddities.
"""

import argparse
import contextlib
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDERS = ("my_ranges", "study_ranges")      # later ones win, as in the trainer
# Depths left out of the page: the 50 bb sim is an unfinished snapshot (PREFLOP_SOURCES.md);
# between 40 and 60 bb use the nearer of those charts. --show-depth 50 puts it back.
HIDDEN_DEPTHS = (50.0,)
RANKS = "AKQJT98765432"
POSITIONS = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN", "SB", "BB"]
SITUATIONS = ["First in", "Vs open", "Vs 3-bet", "Vs jam", "Vs 3-bet jam", "Vs limp",
              "Vs open + caller", "Vs squeeze", "Other lines"]
MAIN = SITUATIONS[:-1]
TOKEN = re.compile(r"^(UTG1|UTG|LJ|HJ|CO|BTN|SB|BB)([rca])$")
# Where each depth's ranges come from (my_ranges/README.txt): shown with the charts.
SOURCES = {
    15: "MonkerSolver sim", 20: "MonkerSolver sim", 30: "MonkerSolver sim",
    40: "MonkerSolver sim",
    50: "MonkerSolver sim, exported before it finished (a snapshot): see PREFLOP_SOURCES.md",
    60: "MonkerSolver sim (two open sizes, 4-bets)",
}
COLOURS = {"Fold": "#4f6fa6", "Call": "#2ea873", "Raise": "#e3b23c", "All-in": "#c8478a"}


def hand_grid():
    """The 13x13 chart's hand types, row by row (pairs on the diagonal, suited above)."""
    rows = []
    for r, a in enumerate(RANKS):
        row = []
        for c, b in enumerate(RANKS):
            row.append(a + b if r == c else (a + b + "s" if r < c else b + a + "o"))
        rows.append(row)
    return rows


def combos(h):
    return 6 if len(h) == 2 else 4 if h[2] == "s" else 12


def load_table(folders=None):
    """{spot: {depth: {action: {hand type: frequency}}}} from the range folders."""
    from solver.import_ranges8 import load_folder
    table = {}
    for name in folders or FOLDERS:
        folder = HERE / name if not Path(name).is_absolute() else Path(name)
        if folder.is_dir():
            with contextlib.redirect_stdout(io.StringIO()):
                for spot, depths in load_folder(folder).items():
                    table.setdefault(spot, {}).update(depths)
    return table


def classify(spot):
    """(situation, your position, line label) for a spot name like 'BB_BTNr' or 'CO'."""
    parts = spot.split("_")
    hero, toks = parts[0], parts[1:]
    m = [TOKEN.match(t) for t in toks]
    if hero not in POSITIONS or not all(m):
        return None
    toks = [(x.group(1), x.group(2)) for x in m]
    if not toks:
        return "First in", hero, "First in"
    if len(toks) == 1 and toks[0][1] == "r" and toks[0][0] != hero:
        return "Vs open", hero, f"vs {toks[0][0]} open"
    if len(toks) == 1 and toks[0][1] == "a":
        return "Vs jam", hero, f"vs {toks[0][0]} jam"
    if len(toks) == 2 and toks[0] == (hero, "r") and toks[1][1] == "r":
        return "Vs 3-bet", hero, f"vs {toks[1][0]} 3-bet"
    if len(toks) == 2 and toks[0] == (hero, "r") and toks[1][1] == "a":
        return "Vs 3-bet jam", hero, f"vs {toks[1][0]} 3-bet jam"
    if len(toks) == 2 and toks[0][1] == "r" and toks[0][0] != hero and toks[1][1] == "c":
        return "Vs open + caller", hero, f"vs {toks[0][0]} open, {toks[1][0]} calls"
    if (len(toks) == 3 and toks[0] == (hero, "r") and toks[1][1] == "c"
            and toks[2][1] == "r"):
        return "Vs squeeze", hero, f"vs {toks[2][0]} squeeze ({toks[1][0]} called)"
    if all(a == "c" for _, a in toks):
        return "Vs limp", hero, "vs " + ", ".join(p for p, _ in toks) + (
            " limp" if len(toks) == 1 else " limps")
    words, raises = [], 0
    for p, a in toks:
        if a == "r":
            raises += 1
            words.append(f"{p} {['opens', '3-bets', '4-bets', '5-bets'][min(raises, 4) - 1]}")
        elif a == "c":
            words.append(f"{p} {'calls' if raises else 'limps'}")
        else:
            words.append(f"{p} jams")
    return "Other lines", hero, ", ".join(words)


def action_label(a):
    if a == "call":
        return "Call"
    if a == "allin":
        return "All-in"
    m = re.match(r"raise_([\d.]+)(pct|bb)$", a)
    if m:
        return f"Raise {m.group(1)}{'% pot' if m.group(2) == 'pct' else ' bb'}"
    return a.title()


def colour(label, k=0):
    if label.startswith(("Raise", "Open")):
        return ["#e3b23c", "#e48b3b", "#d9663f"][min(k, 2)]
    return COLOURS.get(label, "#888888")


def open_label(a, hero):
    """First in: Monker's pot-% open as 'Open to 2 bb' (blinds 0.5 / 1, a 1 bb big blind
    ante: the pot after calling is 3.5 bb, 3 bb from the small blind)."""
    m = re.match(r"raise_([\d.]+)pct$", a)
    if not m:
        return action_label(a)
    pot = 3.0 if hero == "SB" else 3.5
    return f"Open to {1 + float(m.group(1)) / 100 * pot:.2g} bb"


def chart(acts, spot=None):
    """One spot at one depth: {"actions": [(label, colour, share of hands)], "cells":
    {hand: [(label, freq)]}, "range": share of hands played}. Fold is what's left."""
    raise_k = 0
    labels = {}
    first_in = spot is not None and "_" not in spot
    for a in sorted(acts, key=lambda a: (a != "call", a == "allin", a)):
        lab = open_label(a, spot) if first_in else action_label(a)
        labels[a] = (lab, colour(lab, raise_k))
        raise_k += lab.startswith(("Raise", "Open"))
    cells, share = {}, {lab: 0.0 for lab, _ in labels.values()}
    share["Fold"] = 0.0
    for row in hand_grid():
        for h in row:
            mix = [(labels[a][0], float(acts[a].get(h, 0.0))) for a in labels
                   if acts[a].get(h, 0.0) > 0.001]
            played = min(1.0, sum(f for _, f in mix))
            if played < 0.999:
                mix.append(("Fold", 1.0 - played))
            cells[h] = mix
            for lab, f in mix:
                share[lab] += f * combos(h) / 1326
    actions = [(lab, col, share[lab]) for lab, col in labels.values()] + [
        ("Fold", COLOURS["Fold"], share["Fold"])]
    return {"actions": actions, "cells": cells, "range": 1.0 - share["Fold"]}


REACHED = 0.05     # a hand you open less often than this never really faces the 3-bet


def reach(table, spot, depth):
    """After your own open (vs 3-bet, vs 3-bet jam, ...): how often you open each hand at
    this depth (the non-all-in raises of your first-in chart), else None. The solver's
    answer for a hand you never open is noise, so those hands aren't dealt in the quiz."""
    hero, _, rest = spot.partition("_")
    if not rest.startswith(hero + "r"):
        return None
    acts = table.get(hero, {}).get(depth)
    if not acts:
        return None
    opens = [a for a in acts if a.startswith("raise")]
    return {h: min(1.0, sum(float(acts[a].get(h, 0.0)) for a in opens))
            for row in hand_grid() for h in row}


def index(table, situations=None):
    """{depth: {situation: {hero: {line: spot}}}} for the spots with a depth."""
    out = {}
    for spot, depths in table.items():
        c = classify(spot)
        if c is None or (situations and c[0] not in situations):
            continue
        sit, hero, line = c
        for d in depths:
            if d and d > 0:
                out.setdefault(float(d), {}).setdefault(sit, {}).setdefault(hero, {})[line] = spot
    return out


def _line_key(line):
    pos = [p for p in POSITIONS if p in line]
    return ([POSITIONS.index(p) for p in pos], line)


# ------------------------------------------------------------------ the page

def page_data(table, situations=None):
    idx = index(table, situations)
    data = {}
    for d in sorted(idx):
        dd = data.setdefault(f"{d:g}", {})
        for sit in SITUATIONS:
            for hero in POSITIONS:
                lines = idx[d].get(sit, {}).get(hero)
                if not lines:
                    continue
                for line in sorted(lines, key=_line_key):
                    ch = chart(table[lines[line]][d], lines[line])
                    labs = [a[0] for a in ch["actions"]]
                    cells = {h: [[labs.index(l), round(f, 2)] for l, f in mix if f >= 0.005]
                             for h, mix in ch["cells"].items()}
                    rc = reach(table, lines[line], d)
                    entry = {"line": line, "spot": lines[line],
                         "actions": [[l, c, round(s, 3)] for l, c, s in ch["actions"]],
                         "range": round(ch["range"], 3), "cells": cells}
                    if sit in ("First in", "Vs jam", "Vs 3-bet jam"):
                        entry["mono"] = 1
                    if rc:
                        entry["out"] = [h for h, v in rc.items() if v < REACHED]
                    dd.setdefault(sit, {}).setdefault(hero, []).append(entry)
    return data


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>Preflop range book</title>
<meta name="claude:search" content="A preflop range book and quiz for 8-max tournament poker with a big blind ante, 3 to 60 big blinds. Browse 13x13 hand charts by stack depth, situation and position, or drill: you're dealt a hand in a chosen spot, tap fold, call, raise or all-in, and it's graded on the chart with accuracy stats. Also known as a preflop trainer or range chart viewer.">
<style>
:root{--bg:#0f1115;--card:#181c23;--text:#e8eaf0;--dim:#8b93a3;--accent:#8b7cf6;
--good:#2ea873;--ok:#e3b23c;--bad:#d9534f}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif;
-webkit-tap-highlight-color:transparent}
header{position:sticky;top:0;z-index:2;background:var(--bg);padding:10px 12px 6px;
border-bottom:1px solid #232834}
h1{font-size:17px;margin:0 0 6px;display:flex;align-items:center;gap:10px}
.row{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0}
.lbl{color:var(--dim);font-size:12px;width:100%;margin-top:6px}
button{background:var(--card);color:var(--dim);border:0;border-radius:7px;padding:6px 10px;
font:inherit;font-size:13px;cursor:pointer}button.on{background:var(--accent);color:#fff}
.tabs{margin-left:auto;display:flex;gap:4px}.tabs button{padding:5px 12px}
main{padding:10px 12px 40px;max-width:760px;margin:0 auto}
.chart{background:var(--card);border-radius:12px;padding:10px;margin:0 0 14px;break-inside:avoid}
.chart h2{font-size:15px;margin:0 0 4px}.legend{display:flex;flex-wrap:wrap;gap:4px 12px;
font-size:12px;color:var(--dim);margin-bottom:8px}.legend i{display:inline-block;width:11px;
height:11px;border-radius:3px;margin-right:4px;vertical-align:-1px}
.grid{display:grid;grid-template-columns:repeat(13,1fr);gap:2px}
.c{position:relative;aspect-ratio:1.25;border-radius:3px;overflow:hidden;background:#13161c;
display:flex}.c span{flex:none;height:100%}.c b{position:absolute;inset:0;display:flex;
align-items:center;justify-content:center;font-size:clamp(8px,2.3vw,12px);font-weight:600;
color:#fff;text-shadow:0 0 2px #000}.c.n b{color:#3a4150;text-shadow:none}
.c.hl{outline:3px solid #fff;outline-offset:-1px;z-index:1;overflow:visible}
.c.u{opacity:.28}.c.q::after{content:"";position:absolute;top:2px;right:2px;width:5px;height:5px;border-radius:50%;
background:#fff;box-shadow:0 0 0 1px #000}
#tip{position:fixed;bottom:10px;left:50%;transform:translateX(-50%);background:#232834;
padding:8px 12px;border-radius:8px;font-size:13px;display:none;z-index:3}
.note{color:var(--dim);font-size:12px}
/* quiz */
.hidden{display:none!important}
.q-spot{background:var(--card);border-radius:12px;padding:12px;text-align:center}
.q-ctx{font-size:16px;font-weight:600}.q-sub{color:var(--dim);font-size:12px;margin-top:2px}
.cards{display:flex;justify-content:center;gap:10px;margin:14px 0 6px}
.pc{width:62px;height:86px;border-radius:8px;background:#f4f4f6;display:flex;flex-direction:column;
align-items:center;justify-content:center;font-weight:700;line-height:1;box-shadow:0 2px 6px #0008}
.pc .r{font-size:34px}.pc .s{font-size:26px;margin-top:2px}
.htype{color:var(--dim);font-size:13px}
.acts{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin:12px 0}
.acts button{padding:16px 8px;font-size:16px;font-weight:600;color:#fff;border-radius:10px}
.acts button:disabled{opacity:.45}.acts button.pick{opacity:1;outline:3px solid #fff}
.fb{border-radius:10px;padding:10px 12px;margin:0 0 10px;font-size:15px}
.fb.good{background:#1d3b2d}.fb.ok{background:#3b351d}.fb.bad{background:#3e2222}
.fb b{font-size:16px}
.bar{display:flex;gap:14px;justify-content:center;color:var(--dim);font-size:13px;margin:8px 0}
.bar b{color:var(--text)}
.next{width:100%;padding:14px;font-size:16px;background:var(--accent);color:#fff;margin:0 0 12px}
table{width:100%;border-collapse:collapse;font-size:13px}td,th{padding:6px 4px;text-align:left;
border-bottom:1px solid #232834}th{color:var(--dim);font-weight:500}td.n{text-align:right;
white-space:nowrap}.pct{font-weight:600}
details{background:var(--card);border-radius:10px;padding:8px 10px;margin:0 0 10px}
summary{cursor:pointer;color:var(--dim)}
@media print{header{position:static}button:not(.on){display:none}#tip{display:none}
body{background:#fff;color:#000}.chart{background:#fff;border:1px solid #ccc}}
</style></head><body>
<header><h1>Preflop range book<span class="tabs"><button id="tabC">Charts</button>
<button id="tabQ">Quiz</button><button id="tabS">Stats</button></span></h1>
<div id="hdrC"><div class="row" id="depths"></div><div class="row" id="sits"></div>
<div class="row" id="heroes"></div><div class="note" id="info"></div></div>
</header>
<main id="out"></main>
<main id="quiz" class="hidden">
<details id="setup"><summary>Spots to practise: <span id="setsum"></span></summary>
<div id="qlbox" class="hidden"><div class="lbl">My leaks (from your hands: only these spots,
the costliest most often; the filters below are ignored while it's on)</div>
<div class="row" id="ql"></div><div class="note" id="qllist"></div></div>
<div class="lbl">Transitions: the same hand step by step, then where the right action flips
(down the stack: 60 to 7 bb; across positions: UTG to SB first in; battles: CO, BTN and the
blinds, down the stack). While one is on, the other filters only pick the start spot.</div>
<div class="row" id="qt"></div>
<div class="lbl">Stack depth (none picked = all)</div><div class="row" id="qd"></div>
<div class="row" id="qdg"></div>
<div class="lbl">Situation</div><div class="row" id="qs"></div>
<div class="lbl">Your position</div><div class="row" id="qp"></div>
<div class="lbl">Opponent (the opener, 3-bettor, jammer or limper; first in has none)</div><div class="row" id="qv"></div>
<div class="lbl">Dealing</div><div class="row" id="qo"></div>
<div class="note" id="qpool"></div></details>
<div class="bar"><span>Streak <b id="sk">0</b></span><span>Best <b id="bk">0</b></span>
<span>Today <b id="td">0/0</b></span></div>
<div id="qbody"></div></main>
<main id="stats" class="hidden"></main>
<div id="tip"></div>
<script>
const DATA = __DATA__;
const SITS = __SITS__, POS = __POS__, SRC = __SRC__, LEAKS = __LEAKS__;
const GRID = __GRID__;
const DEPTHS = Object.keys(DATA).sort((a,b)=>a-b);
let st = {d: DEPTHS[0], s: "First in", h: "All", tab: "C"};
const $ = id => document.getElementById(id);
function btns(el, items, cur, f){el.innerHTML="";for(const it of items){const b=
document.createElement("button");b.textContent=it;if(it===cur)b.className="on";
b.onclick=()=>f(it);el.appendChild(b)}}
function render(){
  const D = DATA[st.d] || {};
  btns($("depths"), DEPTHS.map(k=>k+" bb"), st.d+" bb",
       v=>{st.d=v.split(" ")[0];render()});
  btns($("sits"), SITS.filter(s=>D[s]), st.s, v=>{st.s=v;st.h="All";render()});
  const S = D[st.s] || {};
  btns($("heroes"), ["All"].concat(POS.filter(p=>S[p])), st.h,
       v=>{st.h=v;render()});
  const out = $("out"); out.innerHTML = "";
  let n = 0;
  for (const p of POS){ if (!S[p] || (st.h!=="All" && st.h!==p)) continue;
    for (const c of S[p]){ n++; out.appendChild(card(p, c, st.s, st.d)); } }
  $("info").textContent = n + " charts at " + st.d +
    " bb (" + (SRC[st.d] || "your ranges") + "). Tap a hand for its mix. Print (Cmd+P) to keep the charts shown.";
}
function mixText(c, mix){return mix.map(m=>c.actions[m[0]][0]+" "+Math.round(100*m[1])+"%").join(", ")}
function card(p, c, sit, d, mark){
  const div = document.createElement("div"); div.className = "chart";
  const title = sit==="First in" ? p+" first in" : p+" "+c.line;
  div.innerHTML = "<h2>"+title+" · "+d+" bb</h2><div class='legend'>"+
    c.actions.filter(a=>a[2]>0.0005).map(a=>"<span><i style='background:"+a[1]+"'></i>"+a[0]+
    " "+(100*a[2]).toFixed(1)+"%</span>").join("")+(GRID.flat().some(x=>quirk(c,x))?"<span>&#9679; solver quirk: either is fine</span>":"")+(c.out&&c.out.length?"<span>faded: hands you don't open, never here</span>":"")+"<span>plays "+(100*c.range).toFixed(1)+
    "% of hands</span></div>";
  const g = document.createElement("div"); g.className="grid";
  for (const row of GRID) for (const h of row){
    const cell = document.createElement("div"); const mix = c.cells[h]||[];
    const live = mix.filter(m=>c.actions[m[0]][0]!=="Fold");
    const q = quirk(c, h);
    cell.className = "c"+(live.length?"":" n")+(h===mark?" hl":"")+(q?" q":"")+(isOut(c,h)?" u":"");
    for (const [k,f] of mix){const s=document.createElement("span");s.style.width=(100*f)+"%";
      s.style.background=c.actions[k][1];cell.appendChild(s)}
    const b=document.createElement("b");b.textContent=h;cell.appendChild(b);
    cell.onclick=()=>{const t=$("tip");t.textContent=h+": "+mixText(c, mix)+(q?". Solver quirk: "+
      q.extra.map(i=>c.actions[i][0]).join(" / ")+" is fine too, like "+q.via.join(", "):"");
      t.style.display="block";clearTimeout(t._t);t._t=setTimeout(()=>t.style.display="none",2500)};
    g.appendChild(cell);}
  div.appendChild(g); return div;
}

// ---------------------------------------------------------------- quiz
// Grading (the 70/30 rule): an action the chart takes 70% or more of the time is the only
// right answer; otherwise every action at 30% or more is right; under 30% is wrong.
const HI = 0.7, LO = 0.3;
function freqs(c, h){
  const f = c.actions.map(()=>0);
  for (const [k,v] of (c.cells[h]||[])) f[k] += v;
  if (!(c.cells[h]||[]).length) f[c.actions.length-1] = 1;   // no entry: a pure fold
  return f;
}
function rightSet(f){
  let s = f.map((v,i)=>v>=HI?i:-1).filter(i=>i>=0);
  if (!s.length) s = f.map((v,i)=>v>=LO?i:-1).filter(i=>i>=0);
  if (!s.length) { const m = Math.max(...f); s = f.map((v,i)=>v===m?i:-1).filter(i=>i>=0); }
  return s;
}
// Solver quirks: a hand played unlike its natural neighbours in the same family (A2s folds
// while A3s and A4s open; 87s folds while 98s opens and 76s mixes). Families are lines in
// the chart: same top card with the kicker one up / down (suited or offsuit), same gap
// with both cards one up / down (pairs, and connectors and gappers up to K-high with at
// most two gaps). At the bottom of a line (x2, 22, 32s) the next two hands up count; the
// top of a row (KQs, 87o) has no stronger neighbour, so it is left as it is. If both neighbours on a line play an action at 30%+ and
// 60%+ on average while this hand plays it under 30%, that action is fine here too.
const LINES = {p: [[-1,-1]], s: [[0,-1],[-1,-1]], o: [[-1,0],[-1,-1]]};
function kind(r, c){ return r===c ? "p" : r<c ? "s" : "o"; }
function connector(r, c){ const t = Math.min(r,c), gap = Math.abs(r-c); return t > 0 && gap <= 3; }
function along(h, dr, dc){
  const [r,c] = CELL[h], k = kind(r,c), out = [];
  if (dr && dc && k !== "p" && !connector(r,c)) return null;
  const ok = (rr, cc) => GRID[rr] && GRID[rr][cc] && kind(rr,cc)===k &&
    (!(dr && dc) || k === "p" || connector(rr,cc));
  for (const sg of [1,-1]) out.push(ok(r+sg*dr, c+sg*dc) ? GRID[r+sg*dr][c+sg*dc] : null);
  if (out[0] && out[1]) return out;
  // Only the weak end of a line (no hand below): out[0] is the stronger side.
  if (out[0] && !out[1] && ok(r+2*dr, c+2*dc)) return [out[0], GRID[r+2*dr][c+2*dc]];
  return null;
}
// The chart must stay monotone: a hand may only play an action looser than the chart says
// if every hand one step stronger in any family (kicker up, top card up, connector up,
// bigger pair; top card up only for non-connectors) plays it too, and may only fold where the chart plays it if every hand one
// step weaker folds. So 42s can't get an open while 43s folds, nor 52s while 62s folds.
function steps(h, sg){
  const [r,c] = CELL[h], k = kind(r,c), out = [];
  const dirs = k === "p" ? [[-1,-1]] : k === "s" ? [[0,-1],[-1,0],[-1,-1]] : [[-1,0],[0,-1],[-1,-1]];
  for (const [dr,dc] of dirs){ const rr = r+sg*dr, cc = c+sg*dc;
    if (!GRID[rr] || !GRID[rr][cc] || kind(rr,cc) !== k) continue;
    if (dr && dc && k !== "p" && !(connector(r,c) && connector(rr,cc))) continue;
    // Top card up turns a connector into a gapper (87s -> 97s): not stronger, so skipped.
    if (!(dr && dc) && connector(r,c) && (k === "s" ? dr : dc)) continue;
    out.push(GRID[rr][cc]); }
  return out;
}
function monotone(c, h, i){
  const fold = c.actions[i][0] === "Fold";
  return steps(h, fold ? -1 : 1).every(x => freqs(c, x)[i] >= LO);
}
// After your own open, hands you never open (c.out) never reach the spot: not dealt, dimmed.
function isOut(c, h){ if (!c._out) c._out = new Set(c.out || []); return c._out.has(h); }
function quirk(c, h){
  if (!c._q) c._q = {};
  if (h in c._q) return c._q[h];
  const f = freqs(c, h), own = rightSet(f); let res = null;
  if (isOut(c, h)) return c._q[h] = null;
  const add = (i, via) => { res = res || {extra: [], via: []};
    if (!res.extra.includes(i)) res.extra.push(i);
    for (const x of via) if (!res.via.includes(x)) res.via.push(x); };
  // First in and calling jams: a better hand should never play less than a worse one. If
  // a hand one step worse in the family plays an action 70%+ and this one under 30%, the
  // chart is out of order here (often a rare line the solver barely visited): either is fine.
  if (c.mono) for (const w of steps(h, -1)){ if (isOut(c, w)) continue;
    const fw = freqs(c, w);
    f.forEach((v,i)=>{ if (!own.includes(i) && v < LO && fw[i] >= HI && c.actions[i][0] !== "Fold") add(i, [w]); }); }
  for (const [dr,dc] of LINES[kind(...CELL[h])]){
    const nb = along(h, dr, dc); if (!nb || nb.some(x=>isOut(c, x))) continue;
    const fa = freqs(c, nb[0]), fb = freqs(c, nb[1]);
    f.forEach((v,i)=>{ if (own.includes(i) || v >= LO) return;
      if (fa[i] >= LO && fb[i] >= LO && (fa[i]+fb[i])/2 >= 0.6 && monotone(c, h, i)) add(i, nb); });
  }
  return c._q[h] = res;
}
// Raise sizes (and all-in) at 20 bb and deeper: the solver splits hands between a jam and
// a normal raise (or two open sizes) that are worth about the same, so AKo jams while AQo
// 3-bets small. There the raises count as one action: if raising together passes the 70/30
// rule, every raise size the chart uses in this spot is right.
const aggr = c => c.actions.map((a,i)=>/^(Raise|Open|All-in)/.test(a[0]) && a[2] > 0.005 ? i : -1).filter(i=>i>=0);
function grade(c, h, k, d){
  const f = freqs(c, h), raw = rightSet(f), q = quirk(c, h);
  let ok = q ? raw.concat(q.extra) : raw, size = null;
  const A = aggr(c);
  if (+d >= 20 && A.length > 1 && A.includes(k) && !ok.includes(k)){
    const tot = A.reduce((s,i)=>s+f[i], 0), merged = f.map((v,i)=>A.includes(i) ? 0 : v);
    merged[A[0]] = tot;
    if (rightSet(merged).includes(A[0])) { size = A.filter(i=>f[i] > 0.005 || i === k); ok = ok.concat([k]); }
  }
  return {right: ok.includes(k), mixed: ok.length > 1, ok, f, q, raw, size};
}
const COMBOS = h => h.length===2 ? 6 : h[2]==="s" ? 4 : 12;
const CELL = {}; GRID.forEach((row,r)=>row.forEach((h,c)=>CELL[h]=[r,c]));
function topAct(c, h){const f = freqs(c,h); return f.indexOf(Math.max(...f));}
// A border hand: mixed (no action at 90%+), or a neighbour in the chart is played otherwise.
function isBorder(c, h){
  const f = freqs(c,h); if (Math.max(...f) < 0.9) return true;
  const [r,col] = CELL[h], t = f.indexOf(Math.max(...f));
  for (const [dr,dc] of [[-1,0],[1,0],[0,-1],[0,1]]){
    const row = GRID[r+dr]; if (!row || !row[col+dc]) continue;
    if (topAct(c, row[col+dc]) !== t) return true;
  }
  return false;
}
const GROUPS = {"Short 3-14": d=>+d<15, "Mid 15-30": d=>+d>=15&&+d<=30, "Deep 40+": d=>+d>=40};
const OPTS = {border: "Border hands", weak: "Weak spots first", auto: "Auto next when right"};
const LS = k => { try { return localStorage.getItem(k); } catch(e) { return null; } };
let cfg = Object.assign({d:[], s:[], p:[], v:[], border:true, weak:false, auto:true, leaks:false, ladder:""},
  JSON.parse(LS("rbq_cfg")||"{}"));
// Stats from before solver quirks were graded as right are dropped (keys rbq_stats / rbq_run).
try { localStorage.removeItem("rbq_stats"); localStorage.removeItem("rbq_run"); } catch(e) {}
let stats = JSON.parse(LS("rbq2_stats")||"{}");
let run = Object.assign({streak:0, best:0, day:"", dn:0, dr:0},
  JSON.parse(LS("rbq2_run")||"{}"));
const today = new Date().toLocaleDateString("sv");
if (run.day !== today) { run.day = today; run.dn = 0; run.dr = 0; }
function save(){ try { localStorage.setItem("rbq_cfg",JSON.stringify(cfg));
  localStorage.setItem("rbq2_stats",JSON.stringify(stats));localStorage.setItem("rbq2_run",JSON.stringify(run)); } catch(e) {} }
// The other players in a chart's line ("vs BTN open" -> BTN, "vs UTG, LJ limps" -> UTG, LJ).
function villains(c){ return c.line.split(",").join(" ").split(" ").filter(t=>POS.includes(t)); }
function leakOf(d, s, p, c){
  return LEAKS.find(L=>+d>=L.lo && +d<=L.hi && s===L.s &&
    (Array.isArray(L.p) ? L.p.includes(p) : p===L.p) &&
    (!L.v.length || villains(c).some(v=>L.v.includes(v))));
}
function pool(){
  const out = [];
  if (cfg.leaks && LEAKS.length){
    for (const d of DEPTHS) for (const s of SITS){ const S = (DATA[d]||{})[s]; if (!S) continue;
      for (const p of POS){ if (!S[p]) continue;
        for (const c of S[p]){ const L = leakOf(d, s, p, c);
          if (L) out.push({d, s, p, c, key: d+"|"+c.spot, L}); } } }
    // Each family gets its rank's share, however many charts it has.
    const n = new Map(); for (const x of out) n.set(x.L, (n.get(x.L)||0) + 1);
    for (const x of out) x.w = x.L.w / n.get(x.L);
    return out;
  }
  for (const d of DEPTHS){ if (cfg.d.length && !cfg.d.includes(d)) continue;
    for (const s of SITS){ if (s==="Other lines" || (cfg.s.length && !cfg.s.includes(s))) continue;
      const S = (DATA[d]||{})[s]; if (!S) continue;
      for (const p of POS){ if (!S[p] || (cfg.p.length && !cfg.p.includes(p))) continue;
        for (const c of S[p]){ if (cfg.v.length && !villains(c).some(v=>cfg.v.includes(v))) continue;
          out.push({d, s, p, c, key: d+"|"+c.spot}); } } } }
  return out;
}
function toggle(list, v){const i=list.indexOf(v); if(i<0) list.push(v); else list.splice(i,1);}
function chips(el, items, on, f, lab){el.innerHTML="";for(const it of items){
  const b=document.createElement("button");b.textContent=lab?lab(it):it;
  if(on(it))b.className="on";b.onclick=()=>{f(it);save();setup();};el.appendChild(b)}}
function setup(){
  if (LEAKS.length){ $("qlbox").classList.remove("hidden");
    chips($("ql"), ["My leaks"], ()=>cfg.leaks, ()=>{cfg.leaks=!cfg.leaks});
    $("qllist").innerHTML = LEAKS.map(L=>L.rank+". "+L.label).join("<br>"); }
  chips($("qt"), Object.keys(LADDERS), t=>cfg.ladder===t, t=>{cfg.ladder = cfg.ladder===t ? "" : t; lad = null;},
    t=>LADDERS[t]);
  chips($("qd"), DEPTHS, d=>cfg.d.includes(d), d=>toggle(cfg.d,d), d=>d);
  chips($("qdg"), Object.keys(GROUPS), g=>{const ds=DEPTHS.filter(GROUPS[g]);
    return ds.length && ds.every(d=>cfg.d.includes(d)) && cfg.d.length===ds.length;},
    g=>{const ds=DEPTHS.filter(GROUPS[g]); cfg.d = ds;});
  chips($("qs"), SITS.filter(s=>s!=="Other lines"), s=>cfg.s.includes(s), s=>toggle(cfg.s,s));
  chips($("qp"), POS, p=>cfg.p.includes(p), p=>toggle(cfg.p,p));
  chips($("qv"), POS, v=>cfg.v.includes(v), v=>toggle(cfg.v,v));
  chips($("qo"), Object.keys(OPTS), o=>cfg[o], o=>{cfg[o]=!cfg[o]}, o=>OPTS[o]);
  const P = pool();
  $("qpool").textContent = P.length + " charts in the mix." + (P.length?"":" Nothing fits: take a filter off.");
  const sum = x => x.length ? x.join(", ") : "all";
  if (cfg.ladder){ $("setsum").textContent = "transitions: " + LADDERS[cfg.ladder].toLowerCase(); bar(); return; }
  if (cfg.leaks && LEAKS.length){ $("setsum").textContent = "my leaks ("+LEAKS.length+" spot families)"; bar(); return; }
  $("setsum").textContent = (cfg.d.length? cfg.d.map(d=>d).join("/")+" bb" : "all depths")+
    " · "+sum(cfg.s)+" · "+sum(cfg.p)+(cfg.v.length?" · vs "+cfg.v.join(", "):"");
  bar();
}
function bar(){$("sk").textContent=run.streak;$("bk").textContent=run.best;
  $("td").textContent=run.dr+"/"+run.dn;}
function pickW(items, w){let t=0; const ws=items.map(x=>{const v=Math.max(0,w(x)); t+=v; return v;});
  let r=Math.random()*t; for(let i=0;i<items.length;i++){r-=ws[i]; if(r<=0) return items[i];}
  return items[items.length-1];}
const SUITS = [["s","♠","#1a1a1a"],["h","♥","#d22d2d"],["d","♦","#2563c9"],["c","♣","#1c8c3c"]];
function deal(h){const sh=SUITS.slice().sort(()=>Math.random()-.5);
  if (h.length===2) return [[h[0],sh[0]],[h[1],sh[1]]];
  return h[2]==="s" ? [[h[0],sh[0]],[h[1],sh[0]]] : [[h[0],sh[0]],[h[1],sh[1]]];}
let cur = null;
function nextHand(){
  if (cfg.ladder) return ladderNext();
  const P = pool(); const body = $("qbody");
  if (!P.length){ body.innerHTML = "<p class='note'>No charts fit these filters.</p>"; $("setup").open=true; return; }
  // Spots: every chart equally often, or the ones you miss more (unplayed count as weak).
  const spot = pickW(P, x=>(x.w || 1) * (()=>{ if(!cfg.weak) return 1; const r=stats[x.key];
    return r ? 0.2 + (r.n - r.r + 1)/(r.n + 2) * 3 : 2; })());
  const hands = GRID.flat();
  const h = pickW(hands, x=>isOut(spot.c, x) ? 0 : COMBOS(x) * (cfg.border ? (isBorder(spot.c, x) ? 1 : 0.04) : 1));
  cur = {spot, h, cards: deal(h), done: false, t: Date.now()};
  draw();
}
function ctx(sp){ return sp.s==="First in" ? sp.p+" · first in" : sp.p+" · "+sp.c.line; }
function draw(){
  const {spot, h, cards} = cur, c = spot.c, body = $("qbody");
  body.innerHTML = "";
  const box = document.createElement("div"); box.className = "q-spot";
  box.innerHTML = "<div class='q-ctx'>"+spot.d+" bb · "+ctx(spot)+"</div><div class='q-sub'>"+
    (lad && cur.lad ? "Step "+(lad.i+1)+" of "+lad.steps.length+" · " : "")+
    spot.s+" · 8-max, big blind ante"+(SRC[spot.d]?" · "+SRC[spot.d]:"")+"</div><div class='cards'>"+
    cards.map(([r,s])=>"<div class='pc' style='color:"+s[2]+"'><span class='r'>"+(r==="T"?"10":r)+
    "</span><span class='s'>"+s[1]+"</span></div>").join("")+"</div><div class='htype'>"+h+"</div>";
  const acts = document.createElement("div"); acts.className = "acts";
  c.actions.forEach((a,k)=>{ if (a[2] <= 0.0005 && a[0]!=="Fold") return;
    const b = document.createElement("button"); b.textContent = a[0]; b.style.background = a[1];
    b.dataset.k = k; b.onclick = ()=>answer(k); acts.appendChild(b); });
  // Fold first, the way the client shows it.
  const fb = [...acts.children].find(b=>c.actions[b.dataset.k][0]==="Fold");
  if (fb) acts.prepend(fb);
  box.appendChild(acts); body.appendChild(box);
}
function answer(k){
  // A tap in the first moment after a new hand is dealt is a leftover tap: ignore it.
  if (!cur || cur.done || Date.now() - cur.t < 350) return; cur.done = true;
  const {spot, h} = cur, c = spot.c, g = grade(c, h, k, spot.d);
  const r = stats[spot.key] || (stats[spot.key] = {n:0, r:0, d:spot.d, s:spot.s, p:spot.p, line:spot.c.line});
  r.n++; r.r += g.right; run.dn++; run.dr += g.right;
  run.streak = g.right ? run.streak + 1 : 0; run.best = Math.max(run.best, run.streak);
  const hk = (r.h = r.h || {}); if (!g.right) hk[h] = (hk[h]||0) + 1;
  save(); bar();
  for (const b of document.querySelectorAll(".acts button")){ b.disabled = true;
    if (+b.dataset.k === k) b.classList.add("pick"); }
  const body = $("qbody"), fb = document.createElement("div");
  const okNames = g.ok.map(i=>c.actions[i][0]).join(" or ");
  fb.className = "fb " + (g.right ? (g.mixed ? "ok" : "good") : "bad");
  const pc = i => c.actions[i][0] + " (" + Math.round(100*g.f[i]) + "%)";
  const qk = (g.q && g.q.extra.includes(k)) || g.size;
  fb.innerHTML = (g.right ? "<b>Right</b>: you " + pc(k) + (qk || g.raw.length < 2 ? "" : g.mixed ? ". A mix: " + okNames +
    " are both fine" : "") : "<b>Wrong</b>: you " + pc(k) + ". Right: " + g.ok.map(pc).join(" or ")) +
    "<br>" + h + ": " + mixText(c, c.cells[h]||[]) + (g.q ? "<br><span class='note'>Solver quirk (compare " +
    g.q.via.join(", ") + "): " + g.q.extra.map(i=>c.actions[i][0]).join(" / ") +
    " counts as right too. Raw chart: " + g.raw.map(pc).join(" or ") + "</span>" : "") +
    (g.size ? "<br><span class='note'>Raise size: " + g.size.map(pc).join(" and ") +
    " are worth about the same this deep, so any of them is right.</span>" : "");
  body.appendChild(fb);
  let last = false;
  if (lad && cur.lad){ lad.res.push({k, g, step: lad.steps[lad.i]}); lad.i++; last = lad.i >= lad.steps.length; }
  const nb = document.createElement("button"); nb.className = "next";
  nb.textContent = lad && cur.lad ? (last ? "Next ladder" : "Next step") : "Next hand";
  nb.onclick = nextHand; body.appendChild(nb);
  if (last){ body.insertBefore(ladderSummary(), nb); lad = null; }
  body.appendChild(card(spot.p, c, spot.s, spot.d, h));
  if (last) nb.scrollIntoView({block:"nearest"});
  else if (g.right && cfg.auto) cur.timer = setTimeout(()=>{ if (cur && cur.done && cur.h===h) nextHand(); }, 1100);
  else nb.scrollIntoView({block:"nearest"});
}
document.addEventListener("keydown", e=>{
  if (st.tab!=="Q" || !cur) return;
  if (cur.done && (e.key===" "||e.key==="Enter")) { clearTimeout(cur.timer); nextHand(); e.preventDefault(); return; }
  const bs = [...document.querySelectorAll(".acts button")], i = +e.key - 1;
  if (!cur.done && i>=0 && i<bs.length) bs[i].click();
});

// ---------------------------------------------------------------- transitions
// One hand through a ladder of spots: down the stack (same spot, 60 bb to 7 bb), across the
// table (first in, UTG to SB, one depth) or a late-position battle down the stack. After the
// last step a summary shows where the right action changes.
const LADDERS = {depth: "Down the stack", pos: "Across positions", battle: "Late-position battles"};
const LADDER_D = [60, 40, 30, 20, 15, 10, 7];
const BATTLES = [["CO vs BTN", "Vs open", "BTN", "vs CO open"], ["CO vs BTN", "Vs 3-bet", "CO", "vs BTN 3-bet"],
  ["BTN vs blinds", "Vs open", "SB", "vs BTN open"], ["BTN vs blinds", "Vs open", "BB", "vs BTN open"],
  ["BTN vs blinds", "Vs 3-bet", "BTN", "vs SB 3-bet"], ["BTN vs blinds", "Vs 3-bet", "BTN", "vs BB 3-bet"],
  ["SB vs BB", "First in", "SB", "First in"], ["BB vs SB", "Vs open", "BB", "vs SB open"],
  ["BB vs SB", "Vs limp", "BB", "vs SB limp"]];
let lad = null;
function findChart(d, s, p, line){
  const L = ((DATA[d]||{})[s]||{})[p] || []; return L.find(c=>c.line===line) || null; }
function nearDepths(want){
  // The nearest depth that has charts for each wanted depth, each used once, deepest first.
  const have = DEPTHS.map(Number), out = [];
  for (const w of want){ const n = have.reduce((a,b)=>Math.abs(b-w)<Math.abs(a-w)?b:a);
    if (Math.abs(n-w) <= Math.max(2, w*0.2) && !out.includes(n)) out.push(n); }
  return out.map(String);
}
function topLabel(c, h){
  const f = freqs(c, h), ok = rightSet(f);
  return ok.map(i=>c.actions[i][0]).join(" / ");
}
function buildLadder(){
  const kind = cfg.ladder, starts = [];
  if (kind === "pos"){
    const ds = (cfg.d.length ? cfg.d : nearDepths([60, 40, 30, 20, 15, 10]));
    for (const d of ds){
      const steps = POS.slice(0, 7).map(p=>({d, s: "First in", p, c: findChart(d, "First in", p, "First in")}))
        .filter(x=>x.c);
      if (steps.length >= 4) starts.push({title: d+" bb first in, UTG to SB", steps});
    }
  } else {
    let lines = [];
    if (kind === "battle") lines = BATTLES.map(b=>({name: b[0], s: b[1], p: b[2], line: b[3]}));
    else for (const d of DEPTHS) for (const s of SITS){ if (s==="Other lines") continue;
      if (cfg.s.length && !cfg.s.includes(s)) continue;
      for (const p of POS){ if (cfg.p.length && !cfg.p.includes(p)) continue;
        for (const c of ((DATA[d]||{})[s]||{})[p]||[])
          if (!lines.some(x=>x.s===s && x.p===p && x.line===c.line)) lines.push({s, p, line: c.line}); } }
    const ds = nearDepths(LADDER_D);
    for (const L of lines){
      const steps = ds.map(d=>({d, s: L.s, p: L.p, c: findChart(d, L.s, L.p, L.line)})).filter(x=>x.c);
      if (steps.length >= 3) starts.push({title: (L.name ? L.name+": " : "")+L.p+" "+
        (L.line==="First in" ? "first in" : L.line)+", "+steps[0].d+" to "+steps[steps.length-1].d+" bb", steps});
    }
  }
  if (!starts.length) return null;
  const pick = starts[Math.floor(Math.random()*starts.length)];
  // A hand that's dealt in every step, preferring one whose right action changes on the way.
  const hands = GRID.flat().filter(h=>pick.steps.every(x=>!isOut(x.c, h)));
  const flips = h=>{ let n = 0, prev = null; for (const x of pick.steps){ const t = topLabel(x.c, h);
    if (prev !== null && t !== prev) n++; prev = t; } return n; };
  const h = pickW(hands, x=>COMBOS(x) * (flips(x) ? 1 : 0.03));
  return {title: pick.title, steps: pick.steps, i: 0, h, cards: deal(h), res: []};
}
function ladderNext(){
  if (!lad){ lad = buildLadder();
    if (!lad){ $("qbody").innerHTML = "<p class='note'>No ladder fits these filters.</p>"; $("setup").open = true; return; } }
  const x = lad.steps[lad.i];
  cur = {spot: {d: x.d, s: x.s, p: x.p, c: x.c, key: x.d+"|"+x.c.spot}, h: lad.h, cards: lad.cards,
         done: false, t: Date.now(), lad: true};
  draw();
}
function ladderSummary(){
  const box = document.createElement("div"); box.className = "chart";
  const lab = x=>lad.steps.length && lad.steps.every(y=>y.p===lad.steps[0].p) ? x.step.d+" bb" : x.step.p;
  let flips = [], prev = null, right = 0;
  const rows = lad.res.map(x=>{ const c = x.step.c, t = topLabel(c, lad.h); right += x.g.right;
    if (prev !== null && t !== prev.t) flips.push(prev.l+" → "+lab(x)+": "+prev.t+" → "+t);
    prev = {t, l: lab(x)};
    return "<tr><td>"+lab(x)+"</td><td>"+c.actions[x.k][0]+"</td><td>"+t+"</td><td class='n'>"+
      (x.g.right ? "✓" : "✗")+"</td></tr>"; });
  box.innerHTML = "<h2>"+lad.h+": "+lad.title+"</h2><p>"+right+" of "+lad.res.length+" right. "+
    (flips.length ? "The right action changes at: <br>"+flips.join("<br>") : "The right action is the same all the way.")+
    "</p><table><tr><th>Step</th><th>You</th><th>Chart</th><th class='n'></th></tr>"+rows.join("")+"</table>";
  return box;
}

// ---------------------------------------------------------------- stats
function pct(r,n){return n? Math.round(100*r/n)+"%" : "–";}
function showStats(){
  const el = $("stats"); const rows = Object.entries(stats).map(([k,v])=>Object.assign({k},v));
  if (!rows.length){ el.innerHTML = "<p class='note'>No answers yet. Play some hands in Quiz.</p>"; return; }
  const tot = rows.reduce((a,r)=>[a[0]+r.r,a[1]+r.n],[0,0]);
  let html = "<p>All time: <b>"+tot[0]+" / "+tot[1]+"</b> right ("+pct(tot[0],tot[1])+
    "). Today "+run.dr+" / "+run.dn+". Best streak "+run.best+".</p>";
  const by = (f, title)=>{ const g = {};
    for (const r of rows){ const x = f(r); (g[x] = g[x] || [0,0]); g[x][0]+=r.r; g[x][1]+=r.n; }
    html += "<details open><summary>By "+title+"</summary><table>"+Object.entries(g)
      .sort((a,b)=>a[1][0]/a[1][1]-b[1][0]/b[1][1]).map(([x,[r,n]])=>"<tr><td>"+x+
      "</td><td class='n'>"+r+" / "+n+"</td><td class='n pct'>"+pct(r,n)+"</td></tr>").join("")+
      "</table></details>"; };
  by(r=>r.s, "situation"); by(r=>r.p, "position");
  by(r=>+r.d<15?"3-14 bb":+r.d<=30?"15-30 bb":"40-60 bb", "depth");
  const spots = rows.slice().sort((a,b)=>(a.r/a.n)-(b.r/b.n) || b.n-a.n);
  html += "<details open><summary>By spot (weakest first)</summary><table><tr><th>Spot</th>"+
    "<th class='n'>Right</th><th class='n'>%</th></tr>"+spots.map(r=>{
      const miss = Object.entries(r.h||{}).sort((a,b)=>b[1]-a[1]).slice(0,4).map(x=>x[0]).join(" ");
      return "<tr><td>"+r.d+" bb · "+(r.s==="First in"?r.p+" first in":r.p+" "+r.line)+
      (miss?"<div class='note'>missed: "+miss+"</div>":"")+"</td><td class='n'>"+r.r+" / "+r.n+
      "</td><td class='n pct'>"+pct(r.r,r.n)+"</td></tr>";}).join("")+"</table></details>";
  html += "<button id='rst'>Reset stats</button>";
  el.innerHTML = html;
  // Tap twice to clear (no confirm(): some viewers block it).
  $("rst").onclick = e=>{ const b = e.target;
    if (!b.dataset.armed){ b.dataset.armed = 1; b.textContent = "Tap again to clear all stats"; return; }
    stats = {}; run = {streak:0,best:0,day:today,dn:0,dr:0}; save(); bar(); showStats(); };
}
function tab(t){
  st.tab = t; for (const [x,id] of [["C","tabC"],["Q","tabQ"],["S","tabS"]]) $(id).className = t===x?"on":"";
  $("hdrC").classList.toggle("hidden", t!=="C"); $("out").classList.toggle("hidden", t!=="C");
  $("quiz").classList.toggle("hidden", t!=="Q"); $("stats").classList.toggle("hidden", t!=="S");
  if (t==="Q"){ setup(); if (!cur) nextHand(); }
  if (t==="S") showStats();
  try { localStorage.setItem("rbq_tab", t); } catch(e) {}
}
$("tabC").onclick=()=>tab("C"); $("tabQ").onclick=()=>tab("Q"); $("tabS").onclick=()=>tab("S");
render();
tab(location.hash==="#quiz" ? "Q" : location.hash==="#stats" ? "S" : (LS("rbq_tab")||"C"));
</script></body></html>
"""


SITUATION_NAMES = {"first in": "First in", "sb first in": "First in", "vs open": "Vs open",
                   "vs 3-bet": "Vs 3-bet", "vs 3-bet+": "Vs 3-bet", "vs jam": "Vs jam",
                   "vs 3-bet jam": "Vs 3-bet jam", "vs limp": "Vs limp",
                   "vs open +caller": "Vs open + caller", "vs open + caller": "Vs open + caller",
                   "vs squeeze": "Vs squeeze"}


def depth_band(band):
    """'<10', '10-15', '60+' -> (lowest, highest) depth in bb."""
    band = band.replace("&lt;", "<").strip()
    if band.startswith("<"):
        return 0.0, float(band[1:]) - 0.01
    if band.endswith("+"):
        return float(band[:-1]), 1000.0
    lo, hi = band.split("-")
    return float(lo), float(hi)


def load_leaks(path, top=10):
    """The quiz's "My leaks" families from a leak map (histories/leak_map.json): each is a
    depth band, your position, the situation and the openers, weighted by its rank."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out = []
    for g in data.get("top", [])[:top]:
        sit = SITUATION_NAMES.get(str(g.get("situation", "")).lower())
        if not sit:
            continue
        lo, hi = depth_band(g["depth_band"])
        dirs = g.get("direction") or {}
        main = max(dirs, key=dirs.get) if dirs else ""
        label = (f"{g['hero_position']} {sit.lower()} at {g['depth_band'].replace('&lt;', '<')} bb"
                 + (f": {g['mistakes']} of {g['decisions']} wrong, mostly {main}" if main else ""))
        out.append({"rank": g.get("rank", len(out) + 1), "label": label, "lo": lo, "hi": hi,
                    "s": sit, "p": g["hero_position"], "v": g.get("opener_positions") or [],
                    "w": max(1, top + 1 - g.get("rank", len(out) + 1))})
    return out


def extra_leak(text, rank=1, top=10):
    """'Vs limp|6-12|CO,BTN,SB|label' -> a My leaks family (any of those positions; an
    empty position list means every position)."""
    sit, band, pos, label = (text.split("|") + ["", "", "", ""])[:4]
    s = SITUATION_NAMES.get(sit.strip().lower())
    if not s:
        raise ValueError(f"unknown situation {sit!r}: one of {sorted(set(SITUATION_NAMES.values()))}")
    lo, hi = depth_band(band)
    p = [x.strip() for x in pos.split(",") if x.strip()] or POSITIONS[:]
    return {"rank": rank, "label": label.strip() or f"{s} at {band} bb", "lo": lo, "hi": hi,
            "s": s, "p": p, "v": [], "w": max(1, top + 1 - rank)}


def write_page(table, out, all_lines=False, leaks=None, hide=HIDDEN_DEPTHS):
    if hide:
        table = {spot: {d: v for d, v in depths.items() if d not in hide}
                 for spot, depths in table.items()}
        table = {spot: depths for spot, depths in table.items() if depths}
    data = page_data(table, None if all_lines else MAIN)
    depths = sorted(float(d) for d in data)
    for lk in leaks or []:
        # A band with no charts (say under 10 bb without the short-stack charts) uses the
        # nearest depth that has some, as the leak map's grading did.
        if depths and not any(lk["lo"] <= d <= lk["hi"] for d in depths):
            near = min(depths, key=lambda d: min(abs(d - lk["lo"]), abs(d - lk["hi"])))
            lk["lo"] = lk["hi"] = near
    html = (PAGE.replace("__DATA__", json.dumps(data, separators=(",", ":")))
            .replace("__LEAKS__", json.dumps(leaks or []))
            .replace("__SITS__", json.dumps(SITUATIONS if all_lines else MAIN))
            .replace("__POS__", json.dumps(POSITIONS))
            .replace("__SRC__", json.dumps({f"{d:g}": v for d, v in SOURCES.items()}))
            .replace("__GRID__", json.dumps(hand_grid())))
    Path(out).write_text(html, encoding="utf-8")
    n = sum(len(v) for d in data.values() for s in d.values() for v in s.values())
    return n, len(html)


def main():
    ap = argparse.ArgumentParser(description="Every preflop range as a page.")
    ap.add_argument("--out", default=str(HERE / "range_book.html"))
    ap.add_argument("--all-lines", action="store_true", help="also squeezes, 4-bets, ...")
    ap.add_argument("--leaks", metavar="LEAK_MAP_JSON",
                    help="add a 'My leaks' quiz option from a leak map (histories/leak_map.json)")
    ap.add_argument("--add-leak", action="append", default=[], metavar="SIT|BAND|POS|LABEL",
                    help="add a My leaks family, e.g. 'Vs limp|6-12|CO,BTN,SB|Jam over a "
                         "loose limper' (put first, weighted as the top leak)")
    ap.add_argument("--show-depth", type=float, action="append", default=[],
                    help="show a depth that is hidden by default (50: the unfinished sim)")
    a = ap.parse_args()
    print("Reading your ranges (my_ranges, study_ranges)...")
    leaks = load_leaks(a.leaks) if a.leaks else None
    if a.add_leak:
        extra = [extra_leak(t, rank=k + 1) for k, t in enumerate(a.add_leak)]
        for lk in leaks or []:
            lk["rank"] += len(extra)
        leaks = extra + (leaks or [])
    hide = tuple(d for d in HIDDEN_DEPTHS if d not in a.show_depth)
    n, size = write_page(load_table(), a.out, a.all_lines, leaks, hide)
    print(f"{n} charts written to {a.out} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
