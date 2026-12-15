"""Every preflop range the trainer plays, to look through: by stack depth, situation, your
position and the line before you.

The ranges are your sims in my_ranges/ plus your charts in study_ranges/ (the charts win
where both have a spot), the same ones the trainer's bots play. In the trainer: the
"Ranges" button (Drill > Setup) opens the browser. As a page for your phone or to print:

    python range_book.py                    -> range_book.html (main situations, every depth)
    python range_book.py --all-lines        also multiway and 4-bet lines (a much bigger page)
    python range_book.py --out ~/Desktop/ranges.html

Situations: first in (RFI), facing an open, facing a 3-bet after your open, facing a
first-in all-in, facing a 3-bet all-in after your open, facing limps; "other lines" are
the rest (squeezes, calls behind, 4-bets...).
"""

import argparse
import contextlib
import io
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FOLDERS = ("my_ranges", "study_ranges")      # later ones win, as in the trainer
RANKS = "AKQJT98765432"
POSITIONS = ["UTG", "UTG1", "LJ", "HJ", "CO", "BTN", "SB", "BB"]
SITUATIONS = ["First in", "Vs open", "Vs 3-bet", "Vs jam", "Vs 3-bet jam", "Vs limp",
              "Other lines"]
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
                    dd.setdefault(sit, {}).setdefault(hero, []).append(
                        {"line": line, "spot": lines[line],
                         "actions": [[l, c, round(s, 3)] for l, c, s in ch["actions"]],
                         "range": round(ch["range"], 3), "cells": cells})
    return data


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Preflop range book</title>
<style>
:root{--bg:#0f1115;--card:#181c23;--text:#e8eaf0;--dim:#8b93a3;--accent:#8b7cf6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Inter,sans-serif}
header{position:sticky;top:0;z-index:2;background:var(--bg);padding:10px 12px 6px;
border-bottom:1px solid #232834}
h1{font-size:17px;margin:0 0 6px}.row{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0}
.lbl{color:var(--dim);font-size:12px;width:100%;margin-top:4px}
button{background:var(--card);color:var(--dim);border:0;border-radius:7px;padding:6px 10px;
font:inherit;font-size:13px;cursor:pointer}button.on{background:var(--accent);color:#fff}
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
#tip{position:fixed;bottom:10px;left:50%;transform:translateX(-50%);background:#232834;
padding:8px 12px;border-radius:8px;font-size:13px;display:none;z-index:3}
.note{color:var(--dim);font-size:12px}
@media print{header{position:static}button:not(.on){display:none}#tip{display:none}
body{background:#fff;color:#000}.chart{background:#fff;border:1px solid #ccc}}
</style></head><body>
<header><h1>Preflop range book</h1>
<div class="row" id="depths"></div><div class="row" id="sits"></div>
<div class="row" id="heroes"></div><div class="note" id="info"></div></header>
<main id="out"></main><div id="tip"></div>
<script>
const DATA = __DATA__;
const SITS = __SITS__, POS = __POS__, SRC = __SRC__;
const GRID = __GRID__;
let st = {d: Object.keys(DATA)[0], s: "First in", h: "All"};
function btns(el, items, cur, f){el.innerHTML="";for(const it of items){const b=
document.createElement("button");b.textContent=it;if(it===cur)b.className="on";
b.onclick=()=>f(it);el.appendChild(b)}}
function render(){
  const D = DATA[st.d] || {};
  btns(document.getElementById("depths"), Object.keys(DATA).map(k=>k+" bb"), st.d+" bb",
       v=>{st.d=v.split(" ")[0];render()});
  btns(document.getElementById("sits"), SITS.filter(s=>D[s]), st.s, v=>{st.s=v;st.h="All";render()});
  const S = D[st.s] || {};
  btns(document.getElementById("heroes"), ["All"].concat(POS.filter(p=>S[p])), st.h,
       v=>{st.h=v;render()});
  const out = document.getElementById("out"); out.innerHTML = "";
  let n = 0;
  for (const p of POS){ if (!S[p] || (st.h!=="All" && st.h!==p)) continue;
    for (const c of S[p]){ n++; out.appendChild(card(p, c)); } }
  document.getElementById("info").textContent = n + " charts at " + st.d +
    " bb (" + (SRC[st.d] || "your ranges") + "). Tap a hand for its mix. Print (Cmd+P) to keep the charts shown.";
}
function card(p, c){
  const div = document.createElement("div"); div.className = "chart";
  const title = st.s==="First in" ? p+" first in" : p+" "+c.line;
  div.innerHTML = "<h2>"+title+" \\u00b7 "+st.d+" bb</h2><div class='legend'>"+
    c.actions.filter(a=>a[2]>0.0005).map(a=>"<span><i style='background:"+a[1]+"'></i>"+a[0]+
    " "+(100*a[2]).toFixed(1)+"%</span>").join("")+"<span>plays "+(100*c.range).toFixed(1)+
    "% of hands</span></div>";
  const g = document.createElement("div"); g.className="grid";
  for (const row of GRID) for (const h of row){
    const cell = document.createElement("div"); const mix = c.cells[h]||[];
    const live = mix.filter(m=>c.actions[m[0]][0]!=="Fold");
    cell.className = "c"+(live.length?"":" n");
    for (const [k,f] of mix){const s=document.createElement("span");s.style.width=(100*f)+"%";
      s.style.background=c.actions[k][1];cell.appendChild(s)}
    const b=document.createElement("b");b.textContent=h;cell.appendChild(b);
    cell.onclick=()=>{const t=document.getElementById("tip");t.textContent=h+": "+
      mix.map(m=>c.actions[m[0]][0]+" "+Math.round(100*m[1])+"%").join(", ");
      t.style.display="block";clearTimeout(t._t);t._t=setTimeout(()=>t.style.display="none",2500)};
    g.appendChild(cell);}
  div.appendChild(g); return div;
}
render();
</script></body></html>
"""


def write_page(table, out, all_lines=False):
    data = page_data(table, None if all_lines else MAIN)
    html = (PAGE.replace("__DATA__", json.dumps(data, separators=(",", ":")))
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
    a = ap.parse_args()
    print("Reading your ranges (my_ranges, study_ranges)...")
    n, size = write_page(load_table(), a.out, a.all_lines)
    print(f"{n} charts written to {a.out} ({size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
