"""Turn and river solves on demand, for the Flop sim drill.

The flop is solved ahead of time (postflop/). When a drill hand reaches the turn, the two
ranges are narrowed by the flop line that was played (each hand's flop-start weight x how
often the flop solve plays the actions taken with it), and TexasSolver solves the turn
from there: that pot, those stacks, the real turn card, the same turn and river sizes as
the flop library. The opponent then plays the turn solve and your turn decisions are
graded against it, like on the flop. When the river comes, a second, small solve does the
same from the river (ranges narrowed again by the turn line).

Each solve is cached on disk (solver_runs/turns/), so a line seen before opens at once.
Without the solver (the phone / web build, or no solver_bin/), or if a solve fails or
takes too long, the bots play the turn and river as before.

A street solve works like a flop solve (flop_sims.FlopSim): the same node ids ("r:0:c:b182"),
action codes, per-hand strategies and ranges, in the same chips (100 per big blind)."""

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import flop_sims

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "solver_runs" / "turns"
STREETS = ("flop", "turn", "river")
DEFAULT_ACCURACY = 0.5        # % of the pot, as the flop library
TIMEOUT_S = {"turn": 120, "river": 60}
MIN_WEIGHT = 0.006            # (TexasSolver drops hands at 0.005 or less)
KEEP_LOADED = 40              # street solves kept in memory
KEEP_WEIGHT = 0.01            # your hand's least weight in a street solve (see StreetDirector)


def solver_installed():
    try:
        import solve_spot
    except Exception:          # noqa: BLE001  (no solver module in this build)
        return False
    return solve_spot.solver_path()[0] is not None


# ---------------------------------------------------------------- following a street's play

def street_line(sim, s, street, big_blind):
    """The street's actions so far as [(node id, action code)] in sim's tree, and the bets
    [OOP, IP] (solve chips) after them; None when the hand left the tree."""
    node, path = "r:0", []
    bets = [0.0, 0.0]
    for st, seat, a, amt in s.history:
        if st != street:
            continue
        n = sim.nodes.get(node)
        if n is None:
            return None
        code = sim.code_for(n, a, amt, big_blind)
        if code is None:
            return None
        path.append((node, code))
        me = 0 if n["player"] == "OOP" else 1
        bets = list(n["bets"])
        if code == "c":
            bets[me] = max(bets)
        elif code.startswith("b"):
            bets[me] = float(code[1:])
        node = f"{node}:{code}"
    return path, bets


def reach(sim, path):
    """Each hand's weight (0-1, sim.hands order) in both ranges after the actions in path."""
    w = {side: [x / 1000 for x in sim.d["ranges"][side]] for side in ("OOP", "IP")}
    for nid, code in path:
        n = sim.nodes[nid]
        k = n["actions"].index(code)
        side = w[n["player"]]
        for i, x in enumerate(side):
            if x <= 0:
                continue
            tot = sum(row[i] for row in n["strategy"])
            side[i] = x * n["strategy"][k][i] / tot if tot > 0 else 0.0
    return w


def next_spot(sim, s, street, big_blind):
    """What the next street's solve starts from, after `street` closed with a call or two
    checks: {pot, stack, ranges, line}; None if the hand left the tree, someone folded or
    nobody can bet any more."""
    got = street_line(sim, s, street, big_blind)
    if got is None or not got[0]:
        return None
    path, bets = got
    if path[-1][1] == "f" or bets[0] != bets[1]:
        return None
    matched = bets[0]
    pot = sim.d["pot"] + 2 * matched
    stack = sim.d["stack"] - matched
    if stack < 1:
        return None
    w = reach(sim, path)
    dead = set(s.board)
    ranges = {}
    for side, row in w.items():
        ranges[side] = [0.0 if (h[:2] in dead or h[2:] in dead) else x
                        for h, x in zip(sim.hands, row)]
        if sum(ranges[side]) <= 0:
            return None
    return {"pot": pot, "stack": stack, "ranges": ranges,
            "line": "-".join(code for _, code in path)}


# ---------------------------------------------------------------- the solver's input

def class_of(h):
    a, b = h[:2], h[2:]
    if flop_sims.RANKS.index(a[0]) < flop_sims.RANKS.index(b[0]):
        a, b = b, a
    if a[0] == b[0]:
        return a[0] + b[0]
    return a[0] + b[0] + ("s" if a[1] == b[1] else "o")


def range_text(hands, weights, exact=True):
    """TexasSolver's range: one entry per combo ("AhKd:0.35", the patched solver), or per
    hand class with the combos' average weight (any TexasSolver)."""
    if exact:
        return ",".join(f"{h}:{x:.3f}" for h, x in zip(hands, weights) if x >= MIN_WEIGHT)
    tot, n = {}, {}
    for h, x in zip(hands, weights):
        c = class_of(h)
        tot[c] = tot.get(c, 0.0) + x
        n[c] = n.get(c, 0) + 1
    return ",".join(f"{c}:{tot[c] / n[c]:.3f}" for c in sorted(tot) if tot[c] / n[c] >= MIN_WEIGHT)


def config_text(spot, board, sizes, accuracy, threads, out_name, exact=True, max_iter=1000):
    """The solver input for a turn (4 cards) or river (5 cards) solve, in solve chips."""
    hands = flop_sims.STD_HANDS
    lines = [f"set_pot {round(spot['pot'])}", f"set_effective_stack {round(spot['stack'])}",
             f"set_board {','.join(board)}",
             f"set_range_ip {range_text(hands, spot['ranges']['IP'], exact)}",
             f"set_range_oop {range_text(hands, spot['ranges']['OOP'], exact)}"]
    streets = ("turn", "river") if len(board) == 4 else ("river",)
    for who in ("oop", "ip"):
        for street in streets:
            b = [x for x in re.split(r"[\s,]+", sizes.get(street, "")) if x]
            if b:
                lines.append(f"set_bet_sizes {who},{street},bet,{','.join(b)}")
            lines.append(f"set_bet_sizes {who},{street},allin")
    th = float(sizes.get("allin_threshold") or 0.67)
    lines += [f"set_allin_threshold {th:g}", "build_tree", f"set_thread_num {int(threads)}",
              f"set_accuracy {float(accuracy):g}", f"set_max_iteration {int(max_iter)}",
              "set_print_interval 10", "set_use_isomorphism 1", "start_solve",
              "set_dump_rounds 1", f"dump_result {out_name}"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- a solved street

class StreetSolve(flop_sims.FlopSim):
    """A turn or river solve with the flop solve's interface (node_for follows this
    street's actions)."""

    def __init__(self, d, street):
        super().__init__(d)
        self.street = street
        self.board_dead = set(d["board"])

    def node_for(self, s, big_blind):
        if s.street != self.street:
            return None
        got = street_line(self, s, self.street, big_blind)
        if got is None:
            return None
        node = "r:0" + "".join(f":{c}" for _, c in got[0])
        return node if node in self.nodes else None


def convert(raw_json, cfg_txt, base, spot_in, street):
    """The solver's dump -> a StreetSolve's data (the flop library's format)."""
    from solver.tx_export import convert as tx_convert
    d = tx_convert(Path(raw_json), Path(cfg_txt), f"{base.depth:g}", base.spot)
    d["ranges"] = {side: [round(x * 1000) for x in row] for side, row in spot_in["ranges"].items()}
    d["street"] = street
    return d


# ---------------------------------------------------------------- running the solver

def _key(base, board, line):
    folder = f"{base.depth:g}bb_{base.spot}"
    return folder, f"{''.join(board)}_{line or 'x'}"


class Solver:
    """Runs street solves in the background and keeps them (memory and disk).
    get() -> StreetSolve, "pending", or None (no solver, it failed or timed out)."""

    def __init__(self, cache=CACHE, accuracy=DEFAULT_ACCURACY, threads=None, sizes=None):
        self.cache, self.accuracy = Path(cache), accuracy
        self.threads = threads or max(1, os.cpu_count() or 2)
        self.sizes = sizes
        self.jobs, self.lock = {}, threading.Lock()

    def _sizes(self):
        if self.sizes is not None:
            return self.sizes
        import solve_spot
        return solve_spot.DEFAULT_SIZES

    def request(self, base, board, spot_in, street):
        """Starts the solve (unless it's running, in memory or on disk); returns its key."""
        folder, name = _key(base, board, spot_in["line"])
        key = (folder, name)
        with self.lock:
            if key in self.jobs:
                return key
            done = self.cache / folder / f"{name}.solve.json"
            loaded = None
            if done.exists():
                try:
                    loaded = StreetSolve(json.loads(done.read_text()), street)
                except (OSError, ValueError, KeyError):
                    loaded = None
            if loaded is not None:
                self.jobs[key] = {"state": "done", "solve": loaded}
            elif not solver_installed():
                self.jobs[key] = {"state": "failed", "error": "no solver"}
            else:
                job = self.jobs[key] = {"state": "pending", "proc": None, "started": time.time()}
                threading.Thread(target=self._run, args=(key, job, base, list(board), spot_in,
                                                         street), daemon=True).start()
                return key
        self._trim()
        return key

    def _run(self, key, job, base, board, spot_in, street):
        import solve_spot
        exe, res = solve_spot.solver_path()
        folder = self.cache / key[0]
        folder.mkdir(parents=True, exist_ok=True)
        cfg, out = folder / f"{key[1]}.txt", folder / f"{key[1]}.json"
        err = None
        for exact in (True, False):      # (a stock TexasSolver takes hand classes only)
            if out.exists():
                out.unlink()
            cfg.write_text(config_text(spot_in, board, self._sizes(), self.accuracy,
                                       self.threads, out.name, exact))
            try:
                proc = subprocess.Popen([str(exe), "-i", cfg.name, "-r", str(res)], cwd=str(folder),
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, errors="replace",
                                        **({"creationflags": 0x08000000} if os.name == "nt" else {}))
                job["proc"] = proc
                text, _ = proc.communicate(timeout=TIMEOUT_S[street])
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
                job.update(state="failed", error="timeout")
                return
            except OSError as e:
                job.update(state="failed", error=str(e))
                return
            if proc.returncode == 0 and out.exists():
                break
            err = text[-300:]
            if "len not valid" not in text:
                break
        else:
            job.update(state="failed", error=err)
            return
        if proc.returncode != 0 or not out.exists():
            job.update(state="failed", error=err or f"code {proc.returncode}")
            return
        try:
            d = convert(out, cfg, base, spot_in, street)
            (folder / f"{key[1]}.solve.json").write_text(json.dumps(d, separators=(",", ":")))
            out.unlink()
            job.update(state="done", solve=StreetSolve(d, street),
                       secs=time.time() - job["started"])
            self._trim()
        except Exception as e:  # noqa: BLE001  (a bad dump: the bots play on)
            job.update(state="failed", error=f"couldn't read the solve: {e}")

    def _trim(self, keep=KEEP_LOADED):
        """Only the most recent solves stay in memory (the rest are on disk)."""
        with self.lock:
            done = [k for k, j in self.jobs.items() if j["state"] != "pending"]
            for k in done[:max(0, len(done) - keep)]:
                del self.jobs[k]

    def get(self, key, wait=0.0):
        """The solve for key: waits up to `wait` seconds while it runs."""
        end = time.time() + wait
        while True:
            job = self.jobs.get(key)
            if job is None:
                return None
            if job["state"] == "done":
                return job["solve"]
            if job["state"] == "failed":
                return None
            if time.time() >= end:
                return "pending"
            time.sleep(0.05)


# ---------------------------------------------------------------- the drill's side

class StreetDirector:
    """Finds (and starts) the turn / river solve a Flop sim hand is in, from the flop solve."""

    def __init__(self, flop_sim, big_blind, solver=None, notify=None, hero=None):
        """hero: (your two cards, "OOP" / "IP"). If you play a line the solve never takes
        with your hand, it would be gone from the next street's range (no strategy for
        it, nothing to grade): it stays in at KEEP_WEIGHT instead."""
        self.flop, self.bb = flop_sim, big_blind
        self.hero = hero
        self.solver = solver or SOLVER
        self.notify = notify or (lambda text: None)
        self.solves = {}       # street -> StreetSolve, or None (none for this hand)
        self.lines = {}        # street -> the line that led to it ("c-b182-c")

    def new_hand(self):
        """The same cards again (a replay): the street solves are found anew."""
        self.solves, self.lines = {}, {}

    def ready(self, s):
        """The solve for s's street if it's there already (never waits)."""
        if s.street == "flop":
            return self.flop
        return self.solves.get(s.street)

    def sim_for(self, s, wait=None):
        """The solve for s's street (flop: the flop solve), or None (the bots play on).
        Waits for a running solve (up to its time limit, or `wait` seconds)."""
        if s.street == "flop":
            return self.flop
        if s.street not in ("turn", "river") or len(s.board) != (4 if s.street == "turn" else 5):
            return None
        if s.street in self.solves:
            return self.solves[s.street]
        before = "flop" if s.street == "turn" else "turn"
        prev = self.flop if before == "flop" else self.solves.get("turn")
        spot_in = next_spot(prev, s, before, self.bb) if prev is not None else None
        if spot_in is None:
            self.solves[s.street] = None
            return None
        if s.street == "river":
            spot_in["line"] = f"{self.lines.get('turn', 'x')}~{spot_in['line']}"
        if self.hero is not None:
            cards, side = self.hero
            i = prev.index.get(frozenset(cards))
            row = spot_in["ranges"][side]
            if i is not None and not set(cards) & set(s.board) and row[i] < KEEP_WEIGHT:
                row[i] = KEEP_WEIGHT
                spot_in["line"] += "+" + "".join(cards)
        self.lines[s.street] = spot_in["line"]
        key = self.solver.request(self.flop, list(s.board), spot_in, s.street)
        got = self.solver.get(key, 0.0)
        if got == "pending":
            self.notify(f"Solving the {s.street}\u2026")
            got = self.solver.get(key, TIMEOUT_S[s.street] + 5 if wait is None else wait)
            self.notify("")
        if got == "pending":
            return None       # (still running: asked again at the next decision)
        self.solves[s.street] = got
        return got


SOLVER = Solver()
