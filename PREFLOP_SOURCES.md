# Preflop ranges: where each depth comes from

The trainer's bots play the ranges in `my_ranges/` (8-max, big blind ante), and any charts in `study_ranges/` override them spot by spot. Without your own charts, the sources are:

| Depth | Source | Tree |
|---|---|---|
| 15, 20, 30, 40 bb | MonkerSolver sims | open 29% pot (2 bb), 3-bet 80% pot, then call or jam |
| 50 bb | MonkerSolver sim, **exported before it finished** (a snapshot) | same as 40 bb |
| 60 bb | MonkerSolver sim | two open sizes (40% / 83% pot), 3-bets 50% / 80%, 4-bets |

The range browser and range book (`range_book.py`) show the source next to each depth.

## Is the 50 bb snapshot usable? (checked 15 Dec 2026)

The original Monker save isn't available, so the solve can't be resumed. To check the snapshot, the trainer's own preflop solver (`solver/mccfr8.py`, chip EV, 8-max, 2 bb opens) was run in the cloud at 40 and 50 bb: 2 seeds × 1.5M iterations each. The question was whether it could tell a 50 bb snapshot that's off apart from one that's fine.

**First in and facing an open:** share of all hands played.

| Spot | Monker 40 | Monker 50 | Monker 60 | mccfr 40 | mccfr 50 |
|---|---|---|---|---|---|
| UTG open | 19.6% | 18.3% | 17.2% | 12.9% | 12.3% |
| CO open | 39.3% | 40.3% | 38.0% | 26.2% | 26.2% |
| BTN open | 52.7% | 55.6% | 53.8% | 36.6% | 37.6% |
| BTN vs CO open | 24.3% | 25.7% | 25.1% | 21.3% | 21.2% |
| BB vs BTN open | 91.8% | 92.4% | 78.8% | 74.9% | 75.7% |

**Facing a 3-bet after your open:** share of your opening range that continues (call or jam).

| Spot | Monker 40 | Monker 50 | Monker 60 | mccfr 40 | mccfr 50 |
|---|---|---|---|---|---|
| CO vs BTN 3-bet | 77.7% | 81.0% | 64.5% | 84.0% | 83.1% |
| BTN vs BB 3-bet | 66.1% | 69.2% | 59.4% | 85.0% | 83.2% |
| BTN vs SB 3-bet | 62.4% | 68.5% | 53.1% | 84.0% | 82.4% |
| UTG vs BB 3-bet | 74.3% | 75.2% | 64.4% | 90.2% | 89.6% |
| CO vs BB 3-bet | 68.0% | 72.1% | 61.7% | 86.5% | 85.5% |

What this shows:

- **The free solver can't arbitrate.** At 40 bb, where the Monker sim is finished, the free solver already differs from Monker by 10–40% of hands per spot. It opens much tighter (CO 26% against 39%), 3-bets smaller (2.65x against 80% pot) and defends wider against 3-bets. Its 50 bb result differs from Monker 50 by the same amount, so it says nothing about whether the snapshot is off.
- **Monker 50 fits between its neighbours.** Opens and blind defence match 40 bb within 1–3%. Against 3-bets it continues 1–6% more of its opens than at 40 bb, which is the direction you'd expect with deeper stacks (better implied odds). The 60 bb sim isn't directly comparable because it uses a different tree with bigger opens and 4-bets.
- **Decision:** the trainer keeps using the Monker 50 bb snapshot. It's marked as a snapshot in the browser. If you're unsure about a 3-bet defence spot at 50 bb, compare it with the 40 bb chart. A finished 50 bb Monker sim (`solver/monker_import8.py 50bb.zip --depth 50`) would replace it.

To rerun the check: `solver/mccfr8.py` at 50 bb with 1.5M iterations per seed, with the solver's open set to 2 bb
(`Solver.open_to = 2.0`; by default it opens 2.3 bb deeper than 40 bb). That takes about 25 minutes per seed.
