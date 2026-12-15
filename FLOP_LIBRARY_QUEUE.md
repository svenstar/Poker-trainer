# Flop library: what was solved first, and what's left

Built on Sven's Mac with `solver/library_builder.py` and TexasSolver (built from source; see
`SOLVER.md` and `solver/texassolver_build/`), started 14 Dec 2026.

## Settings (all runs)

- Flop set: the 78-flop set (`--flops 78`, the default). The 187-flop set hasn't been started.
- Accuracy: 0.5% of the pot (`solve_spot.DEFAULT_ACCURACY`, `--accuracy 0.5`).
- Bet sizes: `solve_spot.DEFAULT_SIZES`: OOP flop 33%, IP flop 33% / 75%, raise 60%, turn 66%,
  river 75%, all-in threshold 0.67.

## The full queue

Every spot `pio_ranges/` has ranges for, at every depth:

| Depth | Spots |
|---|---|
| 20 bb | 14: 3BP_BB_vs_BTN, 3BP_BB_vs_CO, 3BP_BB_vs_SB, 3BP_SB_vs_BTN, SRP_BTN_vs_BB, SRP_CO_vs_BB, SRP_CO_vs_BTN, SRP_HJ_vs_BB, SRP_HJ_vs_BTN, SRP_HJ_vs_CO, SRP_LJ_vs_BB, SRP_SB_vs_BB, SRP_UTG1_vs_BB, SRP_UTG_vs_BB |
| 30, 40, 50, 60 bb | 16 each: the 14 above plus 3BP_BTN_vs_CO and LP_SB_vs_BB |

That's 78 spot/depth combinations × 78 flops = 6,084 flops. 780 of them (10 combinations) were
already in the library before this run, which left 5,304. On a 10-core Mac that's about 8–12 days.

## Solved first (trimmed, 14-15 Dec: finished, 990 flops)

The depths that come up most in MTTs on GG (20/30/40 bb) and the 7 most common spots:

    python3 solver/library_builder.py --depths 20,30,40 \
      --spots SRP_BTN_vs_BB,SRP_CO_vs_BB,SRP_SB_vs_BB,SRP_HJ_vs_BB,SRP_LJ_vs_BB,3BP_BB_vs_BTN,3BP_SB_vs_BTN

Expected to take about 30 h from 14 Dec evening. Rough times per flop: 20 bb SRP ~1.6 min,
20 bb 3BP ~0.2–0.5 min, 30–40 bb SRP 2–4 min.

## Running now (from 15 Dec, after the 20/30/40 bb run finished at 12:42)

Your GG hands showed that at 60+ bb only about half of the flops are heads-up, and the 7
spots above cover about a quarter of those (15 Dec, 1,597 hands). So the 100 bb run was cut down
to what you actually play, in this order:

1. **Deep 3-bet pots at 100 bb** (cheap, ~1-2 min per flop): BB vs BTN, SB vs BTN, BB vs CO,
   BTN vs CO, BB vs SB (390 flops, a few hours).
2. **BTN and CO vs BB at 100 bb** (~17 min per flop at 0.5%, 156 flops, about 44 h).
3. **The skipped 20/30/40 bb spots** (item 2 below), then **limped pots at 30/40 bb** (item 1).

`pio_ranges/100bb/` holds the **60 bb preflop ranges and sizes with 100 bb stacks** (40 bb more
behind): your sims stop at 60 bb. Replace them with `solver/pio_ranges.py --depths 100` once
you have 100 bb sims. Not queued at 100 bb: HJ/LJ/SB vs BB single-raised pots (rarely heads-up
that deep in your hands). Multiway pots can't be solved by TexasSolver (heads-up only).

    python3 solver/library_builder.py --depths 100 --spots 3BP_BB_vs_BTN,3BP_SB_vs_BTN,3BP_BB_vs_CO,3BP_BTN_vs_CO,3BP_BB_vs_SB
    python3 solver/library_builder.py --depths 100 --spots SRP_BTN_vs_BB,SRP_CO_vs_BB

## Skipped for now (run later)

1. **Limped pots, SB vs BB, at 30 and 40 bb** (`LP_SB_vs_BB`; 156 flops). These were in the first
   trimmed queue but were dropped because they take 8–10 min per flop (~22 h):

       python3 solver/library_builder.py --depths 30,40 --spots LP_SB_vs_BB

2. **The other spots at 20/30/40 bb**: 3BP_BB_vs_CO, 3BP_BB_vs_SB, 3BP_BTN_vs_CO (30/40),
   SRP_CO_vs_BTN, SRP_HJ_vs_BTN, SRP_HJ_vs_CO, SRP_UTG1_vs_BB, SRP_UTG_vs_BB:

       python3 solver/library_builder.py --depths 20,30,40 \
         --spots 3BP_BB_vs_CO,3BP_BB_vs_SB,3BP_BTN_vs_CO,SRP_CO_vs_BTN,SRP_HJ_vs_BTN,SRP_HJ_vs_CO,SRP_UTG1_vs_BB,SRP_UTG_vs_BB

3. **50 and 60 bb**, all 16 spots (deep stacks: slower, ~4–5 GB of memory per solve):

       python3 solver/library_builder.py --depths 50,60

4. **Everything**, in the builder's own order (most useful first). It skips flops already solved:

       python3 solver/library_builder.py

5. Later, the bigger flop set: add `--flops 187`.

Every run carries on where the last one stopped. Keep the Mac awake while it runs, e.g. with
`caffeinate -i -w <builder pid>`. Close the solver before opening the GGPoker client: GG doesn't
allow third-party poker software to be running alongside it. To stop:
`pkill -f solver/library_builder.py; pkill -f solver_bin/console_solver`.
