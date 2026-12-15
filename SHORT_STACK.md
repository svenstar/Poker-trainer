# Short-stack charts: 3 to 14 bb, 8-max, big blind ante

Every 1 bb step from 3 to 14 bb is in `my_ranges/` (files `*@3__*` ... `*@14__*`), next to
your Monker sims at 15 bb and deeper. The trainer, the coach, Drill (pick the new **3-14**
stack depth) and the range book (`python range_book.py`) use them like any other sim.

They come from `solver/shortstack8.py`, a free solver in this repo. You can check it and run
it again yourself: nothing paid and nothing to install beyond Python, numpy and a C compiler.

## What's covered

| Situation | Spots | Options |
|---|---|---|
| First in, UTG to BTN | `UTG`, `CO`, ... | fold, all-in; from 8 bb also a min-raise to 2 bb |
| First in, SB | `SB` | fold, limp, all-in (min-raise from 8 bb: the solver never uses it) |
| Facing a first-in jam | `BB_BTNa`, `BTN_COa`, ... (every seat vs every jammer) | fold, call |
| Overcalling a jam and a call | `BB_BTNa_SBc`, ... | fold, call |
| Facing a min-raise | `BTN_COr`, `SB_UTGr`, ... | fold, jam (the BB can also call: `BB_COr`) |
| Your min-raise, then a jam | `CO_COr_BTNa`, `UTG_UTGr_BBa`, ... | fold, call |
| BB vs a SB limp | `BB_SBc` | check, jam |
| Your SB limp, then the BB jams | `SB_SBc_BBa` | fold, call |

Folds aren't written (each file is one action; what's left of a hand is a fold).
Frequencies under 4% are dropped and the rest kept to two places, so mixed hands are easy
to see: use your 70/30 rule on them.

## The game it solves

- 8 players, everyone starts the hand with the same stack. Blinds 0.5 / 1, and the big
  blind posts a 1 bb ante (GG's big blind ante), so the big blind plays with 1 bb less.
- Chip EV: no ICM, no bounties. Near the bubble or at a final table, use the ICM tools.
- All-in pots use exact preflop equity with card removal (two-way from the 169 x 169
  table, three-way from `solver/equity3.py`, built the first time it's needed).

Simplifications (the usual ones in free short-stack charts):

- At most three players in an all-in pot: after a jam and a call, the first overcall
  closes the action. At 3 bb that's too few (pots often go four ways there), so at 3 bb
  every seat jams about the same 60%; from 4 bb up position matters as it should.
- Only the big blind flats a min-raise; other seats fold or jam over it.
- Below 8 bb there's no min-raise: a 2 bb raise is a quarter of the stack or more, and
  the solver only mixed it with the jam at random when it was allowed.
- Pots that see a flop (the BB calls a min-raise, the SB limps and the BB checks) aren't
  solved postflop: they're split by an equity-realisation model (position, hand shape,
  hand strength, stack-to-pot ratio). That's the only modelled part, so the min-raise and
  limp charts are less exact than the jam and call charts. Its two settings were tuned so
  that at 15 bb the solver comes closest to your Monker 15 bb sim (see below).

## How it was checked

1. **Exact push/fold:** with no ante and folded to the SB, it reproduces the heads-up
   push/fold Nash of `solver/pushfold.py` (SB jams 58.1% at 10 bb, BB calls 37.6%: the
   published numbers). `tests/test_shortstack8.py` checks this.
2. **Convergence:** at every depth, no single decision can win more than about 0.2
   milli-bb per hand by changing (printed when you run it).
3. **Your Monker 15 bb sim** (solved at 15 bb with 0.125 bb antes from every player, as
   in that sim; `python solver/shortstack8.py --compare 15` prints this). Share of all
   hands, solver / Monker:

| Spot | Action | Solver | Monker |
|---|---|---|---|
| UTG first in | min-raise | 15% | 15% |
| LJ first in | min-raise / jam | 17% / 3% | 15% / 5% |
| HJ first in | min-raise / jam | 17% / 7% | 16% / 7% |
| CO first in | min-raise / jam | 18% / 12% | 16% / 13% |
| BTN first in | min-raise / jam | 17% / 22% | 17% / 21% |
| SB first in | limp / jam | 50% / 44% | 57% / 27% |
| BB vs BTN min-raise | call / jam | 58% / 17% | 57% / 16% |
| BB vs CO min-raise | call / jam | 61% / 13% | 59% / 15% |
| BB vs SB min-raise | call / jam | 59% / 30% | 73% / 18% |
| BB vs SB limp | check / jam | 69% / 31% | 57% / 21% (+ 23% small raise) |
| SB vs BTN min-raise | jam | 31% | 23% |
| BTN vs CO min-raise | jam | 21% | 14% |
| BB vs BTN jam | call | 27% | 25% |
| BB vs SB jam | call | 35% | 30% |

UTG to BTN, the BB's defence and the calls of jams match within 1-5 points. The blind-vs-blind lines are the
weakest part: Monker's BB can also make a small raise over a limp, which this tree leaves
out, so here the SB jams more and limps less than in Monker. Treat the SB limp charts as a
guide, not as exact.

## First-in summary (share of all hands, %)

Jam, then `r` min-raise and `l` limp where used.

| bb | UTG | UTG1 | LJ | HJ | CO | BTN | SB |
|---|---|---|---|---|---|---|---|
| 3 | 61 | 61 | 61 | 60 | 60 | 62 | 100 |
| 4 | 35 | 40 | 40 | 43 | 48 | 56 | 94 |
| 5 | 26 | 30 | 32 | 39 | 44 | 54 | 86 |
| 6 | 24 | 28 | 32 | 36 | 42 | 51 | 82 |
| 7 | 22 | 25 | 30 | 33 | 40 | 50 | 81 |
| 8 | 21 | 24 | 28 | 33 | 38 | 47 | 77 |
| 9 | 19 | 22 | 25 | 31 | 35 | 46 | 73 / l 4 |
| 10 | 17 | 20 | 24 | 30 | 35 | 44 | 66 / l 13 |
| 11 | 12 / r 4 | 19 | 22 | 28 | 33 | 43 | 60 / l 21 |
| 12 | 4 / r 10 | 9 / r 8 | 16 / r 5 | 26 | 33 | 42 | 54 / l 27 |
| 13 | 1 / r 13 | 4 / r 13 | 7 / r 13 | 15 / r 10 | 32 | 40 | 51 / l 31 |
| 14 | 0 / r 14 | 1 / r 16 | 3 / r 16 | 8 / r 16 | 19 / r 12 | 32 / r 8 | 47 / l 36 |

The pattern: from about 11 bb the early seats switch from jamming to min-raising their
strong hands (and still jam some small pairs and suited aces); late seats keep jamming
down to 12-13 bb. The SB starts limping a mix of traps and weak hands from about 9 bb.

## Run it again

    python solver/equity3.py                           # three-way equities, once (a few minutes)
    python solver/shortstack8.py --show 10             # print the 10 bb charts, write nothing
    python solver/shortstack8.py                       # solve 3-14 bb into my_ranges/ (~45 min on one core)
    python solver/shortstack8.py --depths 9 10         # only some depths
    python solver/shortstack8.py --pushfold --show 8   # pure jam / fold Nash, no min-raise or limp
    python solver/shortstack8.py --compare 15          # against your Monker sim at 15 bb

To run several depths at once, start one copy per depth (`--depths 3`, `--depths 4`, ...).
Don't run it while the GG client is open.

One difference in the trainer: Drill and Play deal hands with a 0.125 bb ante from every
player (the Full MTT mode uses GG's big blind ante). The pot is the same; only the big
blind's stack is 1 bb bigger there, so its calls are very slightly off in Drill.
