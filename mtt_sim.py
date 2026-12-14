"""A whole multi-table tournament at your table (the trainer's Final table mode, "Full MTT").

You play every hand at one 8-max table, from your first hand (level 1, or a late
registration) to your bust or the win. No clock: a level lasts the hands a real table
plays in it (measured from your GG hand histories where you played the event, see
mtt_presets.json), and the bots act at once. The rest of the field is simulated:

  - Other tables: each hand every other player busts with a chance that grows as the
    average stack gets shorter in big blinds (BUST_K / average bb, x field_speed). Their
    chips stay in the field. When a seat at your table empties, a player from the field
    sits down with a stack drawn around the field's average. With 8 or fewer left, the
    rest of the field joins your table: the final table.
  - Prize equity at your table (the money your all-in decisions are graded in): ICM on
    the table's stacks with "table payouts". The table's r-th finisher is paid what the
    r-th best of n random players in a field of F gets on average (an order statistic of
    the places). Far from the money the table payouts are almost flat (close to chip EV);
    near the bubble and at the final table the pay jumps come through, as in the real
    thing. It doesn't know that your table may hold more or fewer chips than the average
    table (an approximation, like every ICM model of a big field).
  - Bounties: PKO (half of a knocked-out player's bounty paid in cash, half on the
    winner's head) and Mystery (paid once in the money, valued at the average envelope)
    are counted in your result. The all-in grading is on the prize pool only: in a
    bounty event it calls a bit tight, so read call verdicts with the bounty in mind.

    python mtt_sim.py --list
    python mtt_sim.py "Winter Voyage" --sim 3      # field only: how fast it shrinks
"""

import argparse
import json
import math
import random
from functools import lru_cache
from pathlib import Path

import icm_study as I

HERE = Path(__file__).resolve().parent
PRESETS_FILE = HERE / "mtt_presets.json"
SEATS = 8
BUST_K = 0.35          # per player per hand: BUST_K / (field average in bb), x field_speed.
                       # Tuned so a regular-speed GG field reaches the money and its final
                       # table with an average of about 20-25 bb (a guess: mtt_sim.py --sim)
SPREAD = 0.7           # stacks of new players at your table: lognormal around the average
LEVEL_GROWTH = 1.15    # the levels after a preset's list (GG's grow ~15-20% a level)
MIN_LEVELS = 80

NAMES = [
    "Nordlicht", "TiltProof", "RiverRat", "ChipLeader", "FoldEquity", "SnapCall", "MinRaise",
    "Overbet", "CheckRaise", "BlockerBet", "IcmWizard", "BubbleBoy", "ShortyMcJam",
    "DeepRun", "LateReg", "Rebuyer", "Donkbet", "SuitedGap", "PocketRockets", "Cooler",
    "RunGood", "VarianceKing", "TableCaptain", "SilentNit", "LimpKing", "Hero_Call",
    "SqueezePlay", "FlipCoin", "BlindDefense", "StackSize", "Polarized", "MergedRange"]


# ------------------------------------------------------------------ presets

def load_presets(path=None):
    data = json.loads(Path(path or PRESETS_FILE).read_text(encoding="utf-8"))
    base = data.get("defaults", {})
    return [{**base, **p} for p in data["presets"]]


def find_preset(name, presets=None):
    presets = presets if presets is not None else load_presets()
    for p in presets:
        if p["name"] == name:
            return p
    low = name.lower()
    for p in presets:
        if low in p["name"].lower():
            return p
    raise KeyError(name)


def _nice(x):
    """Round a blind the way rooms do (2-3 significant figures, ending in 0 or 5)."""
    if x < 10:
        return max(1, int(round(x)))
    mag = 10 ** int(math.floor(math.log10(x)) - 1)
    step = mag * (5 if x / mag >= 20 else 1)
    return int(round(x / step) * step)


def extend_levels(levels, n=MIN_LEVELS):
    """The preset's levels, continued at LEVEL_GROWTH a level (ante: 1/8 of the big blind,
    as GG's) up to n levels."""
    out = [tuple(int(v) for v in lv) for lv in levels]
    while len(out) < n:
        bb = _nice(out[-1][1] * LEVEL_GROWTH)
        if bb <= out[-1][1]:
            bb = out[-1][1] + max(1, out[-1][1] // 5)
        out.append((bb // 2, bb, _nice(bb / 8)))
    return out


def hands_per_level(preset, level):
    h = preset.get("hands_per_level")
    if isinstance(h, list):
        h = h[min(level, len(h)) - 1]
    if not h:
        h = preset.get("level_minutes", 9) * preset.get("hands_per_minute", 1.1)
    return max(1, int(round(h)))


def prize_pool(preset):
    return preset["buy_in"][0] * preset["entries"]


def bounty_pool(preset):
    return (preset["buy_in"][1] if len(preset["buy_in"]) > 1 else 0) * preset["entries"]


def payouts(pool, entries, paid_pct=0.15, min_cash=None):
    """A payout list (1st, 2nd, ...): paid_pct of the field paid, the last place min_cash,
    the rest on a power curve that adds up to the pool. (A guess at GG's curve: the
    exports don't carry the real one.)"""
    paid = max(1, min(entries, int(round(entries * paid_pct))))
    if paid == 1 or pool <= 0:
        return [float(pool)] + [0.0] * (paid - 1)
    min_cash = min(min_cash or pool / paid / 2.5, 0.8 * pool / paid)
    ks = range(1, paid + 1)

    def total(a):
        return sum(min_cash * (paid / k) ** a for k in ks)

    lo, hi = 0.0, 4.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if total(mid) < pool:
            lo = mid
        else:
            hi = mid
    raw = [min_cash * (paid / k) ** lo for k in ks]
    s = sum(raw)
    return [v * pool / s for v in raw]


def preset_payouts(preset):
    buy = preset["buy_in"][0]
    return payouts(prize_pool(preset), preset["entries"], preset.get("paid_pct", 0.15),
                   preset.get("min_cash_x", 1.8) * buy)


@lru_cache(maxsize=4096)
def _table_pays(field, n, pays):
    """What the table's 1st, 2nd, ... n-th finisher gets on average when the table is n
    random players of `field` left: E[pay of the r-th best place of n drawn from 1..field]."""
    if n >= field:
        return tuple(pays[k] if k < len(pays) else 0.0 for k in range(n))
    lc = math.lgamma
    log_all = lc(field + 1) - lc(n + 1) - lc(field - n + 1)
    out = []
    top = min(len(pays), field)
    for r in range(1, n + 1):
        e = 0.0
        for k in range(r, min(top, field - n + r) + 1):
            lp = (lc(k) - lc(r) - lc(k - r + 1) + lc(field - k + 1) - lc(n - r + 1) -
                  lc(field - k - n + r + 1) - log_all)
            e += math.exp(lp) * pays[k - 1]
        out.append(e)
    return tuple(out)


def table_pays(field, n, pays):
    return list(_table_pays(int(field), int(n), tuple(pays)))


# ------------------------------------------------------------------ the field

class Field:
    """Everyone not at your table: how many, their chips, their bounties."""

    def __init__(self, players, chips, heads=0.0, speed=1.0, rng=None):
        self.n, self.chips, self.heads = players, float(chips), float(heads)
        self.speed, self.rng = speed, rng or random.Random()

    def avg(self):
        return self.chips / self.n if self.n else 0.0

    def hand(self, bb, mode="none"):
        """One hand at the other tables. Returns how many busted."""
        if self.n <= 0:
            return 0
        h = min(0.5, self.speed * BUST_K / max(self.avg() / bb, 0.5))
        lam = self.n * h
        k = _poisson(self.rng, lam) if lam < 30 else max(0, int(round(self.rng.gauss(lam, math.sqrt(lam)))))
        k = min(k, self.n - 1) if self.n > 1 else min(k, 0)
        for _ in range(k):
            if mode == "PKO" and self.n:
                self.heads -= self.heads / self.n / 2     # half of a head is cashed
            self.n -= 1
        return k

    def draw(self, rng=None):
        """A player leaves the field for your table: (chips, bounty)."""
        rng = rng or self.rng
        avg = self.avg()
        if self.n <= 1:
            chips, head = self.chips, self.heads
        else:
            chips = avg * math.exp(rng.gauss(0, SPREAD) - SPREAD ** 2 / 2)
            chips = min(max(chips, 0.1 * avg), 5 * avg, self.chips - 0.1 * avg * (self.n - 1))
            head = self.heads / self.n * math.sqrt(chips / avg)
        self.n -= 1
        self.chips -= chips
        self.heads -= head
        return chips, head


def _poisson(rng, lam):
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= L:
            return k
        k += 1


# ------------------------------------------------------------------ the tournament

class Tournament:
    """A tournament session with the Final table interface (final_table.FinalTable): the
    trainer plays it hand after hand. Your table is seats 0-7 (you: seat 0); stacks are in
    the trainer's chips (its big blind is `bb_chips`); real chips are in .real."""

    is_mtt = True

    def __init__(self, preset, bb_chips, late_reg=False, seed=None):
        self.preset = preset
        self.rng = random.Random(seed)
        self.bb = bb_chips
        self.table_no = preset["name"]
        self.levels = extend_levels(preset["levels"])
        self.payouts = preset_payouts(preset)
        self.paid = len(self.payouts)
        self.entries = preset["entries"]
        self.bounty_mode = preset.get("bounty", "none")
        b0 = preset["buy_in"][1] if len(preset["buy_in"]) > 1 else 0.0
        self.mystery_pool = bounty_pool(preset) if self.bounty_mode == "Mystery" else 0.0
        heads0 = b0 if self.bounty_mode == "PKO" else 0.0
        start = preset["start_stack"]
        self.field = Field(self.entries - SEATS, start * (self.entries - SEATS),
                           heads0 * (self.entries - SEATS), preset.get("field_speed", 1.0),
                           self.rng)
        self.level, self.hands, self.level_start = 1, 0, 1
        self.reg_level = 1
        if late_reg:   # the field plays without you until the last level to register
            self.reg_level = int(preset.get("late_reg_level", 1))
            self.field.n += SEATS - 1
            self.field.chips += start * (SEATS - 1)
            self.field.heads += heads0 * (SEATS - 1)
            for lv in range(1, self.reg_level):
                for _ in range(hands_per_level(preset, lv)):
                    self.field.hand(self.levels[lv - 1][1], self.bounty_mode)
            self.level = self.reg_level
            self.real = [float(start)] + [0.0] * (SEATS - 1)
            self.heads = [heads0] + [0.0] * (SEATS - 1)
        else:
            self.real = [float(start)] * SEATS
            self.heads = [heads0] * SEATS
        self.names = {0: "You"}
        self._names = self.rng.sample(NAMES, len(NAMES))
        self.button = self.rng.randrange(SEATS)
        self.out = {}
        self.over = None
        self.icm = {"right": 0, "spots": 0, "lost": 0.0}
        self.won_bounties = 0.0
        self.knockouts = 0
        self.level_hands = hands_per_level(preset, self.level)
        import final_table as FTL
        self.leaks = FTL.LeakLog()
        self.note = ""
        self.id = random.random()
        self.events = []         # the tournament's milestones, for the log
        self._seat_up()
        for x in range(1, SEATS):
            if x not in self.names:
                self.names[x] = self._new_name()
        self._sync()

    # -- numbers --
    def real_bb(self, level=None):
        return self.levels[min(level or self.level, len(self.levels)) - 1][1]

    def big_blind(self):
        return self.real_bb()

    def left(self):
        """Players left in the tournament."""
        return self.field.n + sum(1 for v in self.real if v > 0)

    def total_chips(self):
        return self.field.chips + sum(self.real)

    def avg_bb(self):
        return self.total_chips() / max(1, self.left()) / self.real_bb()

    def in_money(self):
        return self.left() <= self.paid

    def pay(self, place):
        return self.payouts[place - 1] if 1 <= place <= self.paid else 0.0

    @property
    def pays9(self):
        return list(self.payouts)

    @pays9.setter
    def pays9(self, v):     # (the final table's pool picker: not for a tournament)
        pass

    def _sync(self):
        bbr = self.real_bb()
        self.stacks = [0 if v <= 0 else max(1, int(round(v / bbr * self.bb))) for v in self.real]

    def _new_name(self):
        used = set(self.names.values())
        for nm in self._names:
            if nm not in used:
                return nm
        return f"Player{self.rng.randrange(10 ** 5)}"

    def _seat_up(self):
        """Fill the empty seats from the field; with 8 or fewer left, everyone sits here."""
        empty = [x for x in range(1, SEATS) if self.real[x] <= 0]
        if not empty or self.field.n <= 0:
            return
        if self.left() > SEATS:
            empty = empty[:self.field.n]
        for x in empty:
            if self.field.n <= 0:
                break
            chips, head = self.field.draw()
            self.real[x], self.heads[x] = chips, head
            self.names[x] = self._new_name()
            self.out.pop(x, None)
        if self.field.n == 0 and self.left() <= SEATS:
            self.events.append("Final table")

    # -- the Final table interface --
    def alive(self):
        return [x for x in range(SEATS) if self.real[x] > 0]

    def next_alive(self, seat):
        for d in range(1, SEATS + 1):
            t = (seat + d) % SEATS
            if self.real[t] > 0:
                return t
        return seat

    def name(self, seat):
        return self.names.get(seat, f"Seat {seat + 1}")

    def pays(self, n=None):
        n = len(self.alive()) if n is None else n
        return table_pays(self.left(), n, self.payouts)

    def equities(self):
        al = self.alive()
        eq = dict(zip(al, I.icm([self.real[x] for x in al], self.pays(len(al)))))
        for x, (_, prize) in self.out.items():
            eq.setdefault(x, prize)
        return eq

    def left_in_level(self):
        return max(1, self.level_hands - (self.hands - self.level_start))

    def blinds(self):
        sb, bb, ante = self.levels[self.level - 1]
        return f"{sb:,}/{bb:,} ({ante:,} ante)"

    def start_hand(self):
        self.note = ""
        notes = []
        self._seat_up()
        if self.hands:
            self.button = self.next_alive(self.button)
        elif self.real[self.button] <= 0:
            self.button = self.next_alive(self.button)
        self.hands += 1
        if self.hands - self.level_start >= self.level_hands and self.hands > 1:
            self.level = min(self.level + 1, len(self.levels))
            self.level_start = self.hands
            self.level_hands = hands_per_level(self.preset, self.level)
            notes.append(f"Level {self.level}: {self.blinds()}")
        was_left = self.left()
        busted = self.field.hand(self.real_bb(), self.bounty_mode)
        if busted and was_left > self.paid >= self.left():
            notes.append("In the money")
        self._seat_up()
        self._sync()
        self.note = "  ·  ".join(notes)
        al = self.alive()
        return al, al.index(self.button) if self.button in al else 0, [self.stacks[x] for x in al]

    def finish_hand(self, seats, start, result):
        before = self.equities()
        scale = self.real_bb() / self.bb
        old = [self.real[x] for x in seats]
        eng = [s + r for s, r in zip(start, result)]
        vals = [0.0 if e <= 0 else max(1.0, o + r * scale) for o, e, r in zip(old, eng, result)]
        total = sum(vals)          # (the chips in play stay the same: rescale the rounding)
        for k, x in enumerate(seats):
            self.real[x] = vals[k] * sum(old) / total if total > 0 and eng[k] > 0 else 0.0
        busts = sorted([k for k in range(len(seats)) if eng[k] <= 0], key=lambda k: start[k])
        n = self.field.n + len(seats)      # players left before these busts
        out = []
        winner = max(range(len(seats)), key=lambda k: result[k]) if busts else None
        i = 0
        while i < len(busts):
            tied = [k for k in busts[i:] if start[k] == start[busts[i]]]
            places = list(range(n, n - len(tied), -1))
            prize = sum(self.pay(p) for p in places) / len(tied)
            for k in tied:
                x = seats[k]
                self.out[x] = (places[-1], prize)
                out.append((x, places[-1], prize))
                self._bounty(x, seats[winner], n)
            n -= len(tied)
            i += len(tied)
        if self.left() == 1 and self.field.n == 0:
            w = self.alive()[0]
            self.out[w] = (1, self.pay(1))
            if w == 0 and self.bounty_mode == "PKO":
                self.won_bounties += self.heads[0]
        if 0 in self.out:
            place, prize = self.out[0]
            self.over = ("win" if place == 1 else "bust", place, prize)
        self._sync()
        return {"before": before, "after": self.equities(), "busts": out}

    def _bounty(self, busted, killer, left_before):
        if busted == killer:
            return
        if self.bounty_mode == "PKO":
            head = self.heads[busted]
            self.heads[busted] = 0.0
            self.heads[killer] += head / 2
            if killer == 0:
                self.won_bounties += head / 2
                self.knockouts += 1
        elif self.bounty_mode == "Mystery" and left_before <= self.paid and killer == 0:
            self.won_bounties += self.mystery_pool / max(1, self.paid)
            self.knockouts += 1
        elif killer == 0:
            self.knockouts += 1

    def end(self):
        if not self.over:
            self.over = ("ended", None, self.equities().get(0, 0.0))

    def result_dollars(self):
        """Your prize (or prize equity) plus the bounties you've won."""
        if self.over:
            return self.over[2] + self.won_bounties
        return self.equities().get(0, 0.0) + self.won_bounties

    def hand_label(self):
        return f"Level {self.level} · hand {self.hands}"

    def summary(self):
        """One line on where the tournament stands."""
        left = self.left()
        mon = "in the money" if left <= self.paid else f"{left - self.paid:,} to the money"
        return (f"{left:,} of {self.entries:,} left · {self.paid:,} paid · {mon} · "
                f"average {self.avg_bb():.0f} bb")


# ------------------------------------------------------------------ check the field model

def simulate_field(preset, runs=3, seed=1):
    """Field only (no table of yours): hands and level when the money and the final table
    are reached, and the average stack then."""
    out = []
    for r in range(runs):
        rng = random.Random(seed + r)
        f = Field(preset["entries"], preset["start_stack"] * preset["entries"],
                  speed=preset.get("field_speed", 1.0), rng=rng)
        levels = extend_levels(preset["levels"])
        paid = len(preset_payouts(preset))
        hands, lv, itm = 0, 1, None
        while f.n > SEATS and lv < len(levels):
            for _ in range(hands_per_level(preset, lv)):
                hands += 1
                f.hand(levels[lv - 1][1])
                if itm is None and f.n <= paid:
                    itm = (hands, lv, f.avg() / levels[lv - 1][1])
                if f.n <= SEATS:
                    break
            else:
                lv += 1
                continue
            break
        out.append({"itm": itm, "ft": (hands, lv, f.avg() / levels[lv - 1][1])})
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("preset", nargs="?")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--sim", type=int, default=0, help="simulate the field N times")
    a = ap.parse_args()
    presets = load_presets()
    if a.list or not a.preset:
        for p in presets:
            pays = preset_payouts(p)
            print(f"{p['name']}: {p['entries']:,} entries, {p['start_stack']:,} chips, "
                  f"{hands_per_level(p, 1)} hands a level, {len(pays):,} paid, "
                  f"1st ${pays[0]:,.0f}, min cash ${pays[-1]:,.2f}, bounty {p.get('bounty')}")
        return
    p = find_preset(a.preset, presets)
    for r in simulate_field(p, a.sim or 3):
        itm, ft = r["itm"], r["ft"]
        print(f"money: hand {itm[0]}, level {itm[1]}, avg {itm[2]:.0f} bb  |  "
              f"final table: hand {ft[0]}, level {ft[1]}, avg {ft[2]:.0f} bb")


if __name__ == "__main__":
    main()
