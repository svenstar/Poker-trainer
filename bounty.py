"""Bounty (knockout) tournaments: progressive knockouts (PKO, GGPoker's "Bounty Hunters"),
plain knockouts and mystery bounties.

A value function for icm_study's solvers (value(stacks, who) -> {player: $ equity}), so
push/fold charts, call charts and risk premiums all work in bounty tournaments too.

The model:
  * Regular prize pool: exact ICM (Malmuth-Harville) on the stacks after the hand.
  * Bounties won in the hand: a player who busts in the hand pays their bounty to the player
    who won their chips. Progressive (PKO): half is paid in cash now, half goes on the
    winner's own head. Knockout / mystery: all of it is paid now.
  * Bounties still to be won: every bounty on a head still in play is paid out to someone
    before the tournament ends (the winner collects their own). Each player's share of that
    money is their share of the chips ("proportional" bounty model, as in HRC). Players at
    other tables can be included as `field_chips` / `field_bounty`.

Everything is in dollars (the same units as the payouts and the bounties).
"""

from icm_study import icm

MODES = ("progressive", "knockout", "mystery")


def cash_share(mode):
    """The part of a bounty paid in cash when the player is knocked out."""
    if mode not in MODES:
        raise ValueError(f"unknown bounty mode {mode!r} (one of {', '.join(MODES)})")
    return 0.5 if mode == "progressive" else 1.0


def knockouts(start, after):
    """{busted player: the player who took their chips}. A player busts when they started the
    hand with chips and end it with none; their bounty goes to whoever won the most chips in
    the hand (in an all-in between two players, the other one)."""
    busted = [k for k, (s, a) in enumerate(zip(start, after)) if s > 1e-9 and a <= 1e-9]
    if not busted:
        return {}
    alive = [k for k in range(len(after)) if after[k] > 1e-9]
    if not alive:
        return {}
    winner = max(alive, key=lambda k: after[k] - start[k])
    return {b: winner for b in busted}


def settle(start, after, bounties, mode="progressive"):
    """(cash won in this hand, bounties on every head afterwards) for the stacks `after`."""
    cash = [0.0] * len(start)
    heads = list(bounties)
    share = cash_share(mode)
    for b, w in knockouts(start, after).items():
        cash[w] += share * bounties[b]
        heads[w] += (1 - share) * bounties[b]
        heads[b] = 0.0
    return cash, heads


def pko_equity(stacks, payouts, bounties, field_chips=0.0, field_bounty=0.0):
    """Each player's $ equity with no hand in progress: ICM on the regular prize pool plus
    their chip share of every bounty still in play."""
    total = sum(stacks) + field_chips
    pool = sum(b for s, b in zip(stacks, bounties) if s > 1e-9) + field_bounty
    eq = icm(stacks, payouts)
    return [e + (s / total * pool if total > 0 else 0.0) for e, s in zip(eq, stacks)]


def pko_value(payouts, bounties, start, mode="progressive", field_chips=0.0,
              field_bounty=0.0):
    """A value function for icm_study's solvers (solve_jam, solve_call, risk_premiums).

    start: the stacks before the hand (the same list the solver gets, in bb or chips);
    bounties: $ on each player's head; payouts: the regular prize pool's places left."""
    start = list(start)
    bounties = list(bounties)
    cash_share(mode)  # (checks the mode)

    def value(stacks, who):
        cash, heads = settle(start, stacks, bounties, mode)
        fut = pko_equity(stacks, payouts, heads, field_chips, field_bounty)
        return {i: cash[i] + fut[i] for i in who}
    return value


# ------------------------------------------------------------------ quick rules of thumb

def bounty_in_chips(bounty, regular_pool, total_chips, mode="progressive"):
    """What the cash part of a bounty is worth in chips: its dollars at the regular prize
    pool's average dollars per chip. (A starting PKO bounty in a 50/50 split: its cash half is worth
    half a starting stack.)"""
    if regular_pool <= 0:
        return 0.0
    return cash_share(mode) * bounty * total_chips / regular_pool


def call_need(call, pot, bounty_chips=0.0):
    """Equity a call needs in chip EV: call / (pot after calling + the bounty in chips).
    pot: everything in the middle before the call, the jam included."""
    return call / (pot + call + bounty_chips) if pot + call + bounty_chips > 0 else 1.0
