from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional
import copy
import random

from .card import Card, all_cards
from .players import PlayerState, make_players


@dataclass
class DealState:
    """
    State of a single deal (hand) of Burkozel.

    Conventions
    -----------
    - stock:
        List of face-down cards to be drawn.
        The **top** of the stock is at the **end** of the list (index -1).
        Drawing from the stock should use `stock.pop()`.

    - face_up_trump:
        Public indicator card showing the trump suit.
        We peek the top card of the stock, then place it just above the
        hidden trump so it stays visible and will be drawn second-to-last.

    - hidden_trump:
        The bottom card of the stock (index 0) at the start of the deal.
        This card remains face-down until the very end and is the **last**
        card drawn from the stock because we always draw from the top
        (end of list).

    - forced_combo_*:
        Per-seat "forced combo" state. After key hand changes (initial deal or
        a trick resolution/refill), every player's hand is scanned for the best
        valid 4-card combo (Bura, Molodka, 4 ends, Moscow). If one exists,
        it is stored for that seat. The strongest available combo (by priority)
        immediately takes the lead, forcing that seat to play the combo even if
        turn order would normally pick a different leader. After they actually
        lead those exact cards, the forced combo is cleared.

    - known_cards_by_seat:
        Per-seat record of which cards have definitively left play from the
        perspective of that seat. A card becomes known once the seat either
        played it themselves or saw an opponent reveal it (e.g., by beating
        their lead). Cards thrown face-down by opponents remain unknown.
    """

    num_players: int
    team_mode: bool
    players: List[PlayerState]

    stock: List[Card] = field(default_factory=list)  # face-down stock (top at end)
    face_up_trump: Optional[Card] = None            # public indicator
    hidden_trump: Optional[Card] = None             # bottom card at start (last to be drawn)
    hidden_trump_revealed: bool = False

    trump_suit: str = ""

    leader_idx: int = 0             # current leader seat index
    defender_idx: Optional[int] = None  # current defender seat index (or None if waiting for lead)

    current_trick: List[Card] = field(default_factory=list)      # cards on table in play order
    current_lead_cards: List[Card] = field(default_factory=list) # copy of leader's led cards

    finished: bool = False          # True once all cards have been played

    # Forced combo state, per seat; indices correspond to seat indices 0..num_players-1.
    forced_combo_cards_by_seat: List[Optional[List[Card]]] = field(default_factory=list)
    forced_combo_name_by_seat: List[Optional[str]] = field(default_factory=list)
    known_cards_by_seat: List[List[Card]] = field(default_factory=list)


@dataclass
class MatchState:
    """
    Persistent match-level state across multiple deals.

    Attributes
    ----------
    num_players:
        Number of seats (2, 3, or 4).
    team_mode:
        True if 4-player 2v2 teams are used; False for FFA.
    players:
        Canonical list of PlayerState objects for the match. DealState will
        usually reference this same list (not copies).
    penalties:
        Accumulated penalty points per seat.
    target_penalties:
        Threshold at which a player/team is considered eliminated (default 12).
    """
    num_players: int
    team_mode: bool
    players: List[PlayerState]
    penalties: List[int]
    target_penalties: int = 12

    def seat_eliminated(self, seat: int) -> bool:
        """Return True if the given seat reached or exceeded target_penalties."""
        return self.penalties[seat] >= self.target_penalties

    def match_over(self) -> bool:
        """
        Basic elimination check: match is over if any seat reached target penalties.

        Higher-level logic (e.g., team aggregation, determining final winner)
        can be implemented on top of this.
        """
        return any(p >= self.target_penalties for p in self.penalties)


def init_match(
    num_players: int,
    team_mode: bool,
    names: Optional[List[str]] = None,
    target_penalties: int = 12,
) -> MatchState:
    """
    Convenience constructor for a new MatchState with fresh players.

    Parameters
    ----------
    num_players:
        2, 3, or 4.
    team_mode:
        If True, 4-player 2v2 teams are assigned (0 & 2 vs 1 & 3).
        Ignored for non-4-player modes.
    names:
        Optional list of player names; missing names fall back to 'P1', 'P2', ...
    target_penalties:
        Penalty threshold at which a seat is considered eliminated.

    Returns
    -------
    MatchState
    """
    players = make_players(num_players=num_players, names=names, team_mode=team_mode)
    penalties = [0 for _ in range(num_players)]
    return MatchState(
        num_players=num_players,
        team_mode=team_mode,
        players=players,
        penalties=penalties,
        target_penalties=target_penalties,
    )


def init_new_deal(match: MatchState, rng: random.Random) -> DealState:
    """
    Initialize a new DealState from an existing MatchState.

    Steps (aligned with the rules spec):
    1. Reset each player's per-deal state (hand, tricks, trick_count).
    2. Shuffle the full 36-card deck.
    3. Choose a randomly selected leader seat.
    4. Deal 4 cards to each player one card at a time in rounds,
       starting from the leader and going clockwise.
    5. From the remaining stock:
       - Peek the **top** card to define the trump suit, then tuck that card
         immediately above the hidden trump so it will be drawn second-to-last.
       - The **bottom** card of the stock is designated as the hidden trump
         (stored in `hidden_trump`). Since we always draw from the top
         (end of list), this bottom card will naturally be the last card drawn.

    Conventions:
    - The remaining cards after the deal become `DealState.stock`.
    - We keep `stock` as a list where `stock[-1]` is the next card to draw.
    - Forced-combo arrays are initialized to [None] * num_players.
    """
    num_players = match.num_players
    if num_players not in (2, 3, 4):
        raise ValueError(f"Unsupported number of players: {num_players}")

    players = match.players

    # 1. Reset per-deal player data.
    for p in players:
        p.clear_for_new_deal()

    # 2. Shuffle full deck.
    deck: List[Card] = all_cards()
    rng.shuffle(deck)

    # 3. Choose random leader seat.
    leader_idx = rng.randrange(num_players)

    # 4. Deal 4 cards to each player, one at a time in rounds, starting from leader.
    cards_per_player = 4
    for _ in range(cards_per_player):
        for offset in range(num_players):
            seat = (leader_idx + offset) % num_players
            if not deck:
                raise RuntimeError("Deck exhausted while dealing initial hands.")
            players[seat].hand.append(deck.pop())  # pop from top (end of list)

    # Remaining cards become stock; top at end, bottom at index 0.
    if len(deck) < 2:
        # In valid setups (2–4 players with 36 cards) we should always have more than 1.
        raise RuntimeError("Not enough cards left for stock after dealing.")

    stock = deck  # reuse list; convention: top card at stock[-1]

    # 5. Determine trump info.
    hidden_trump = stock[0]             # bottom card, last to be drawn
    face_up_trump = stock.pop()         # peek the top card
    stock.insert(1, face_up_trump)      # place it just above the hidden card so it is drawn second-to-last
    trump_suit = face_up_trump.suit

    deal_state = DealState(
        num_players=num_players,
        team_mode=match.team_mode,
        players=players,
        stock=stock,
        face_up_trump=face_up_trump,
        hidden_trump=hidden_trump,
        hidden_trump_revealed=False,
        trump_suit=trump_suit,
        leader_idx=leader_idx,
        defender_idx=None,
        current_trick=[],
        current_lead_cards=[],
        finished=False,
        forced_combo_cards_by_seat=[None for _ in range(num_players)],
        forced_combo_name_by_seat=[None for _ in range(num_players)],
        known_cards_by_seat=[[] for _ in range(num_players)],
    )
    return deal_state


def clone_deal_state(ds: DealState) -> DealState:
    """
    Deep copy of a DealState, suitable for AI search or simulation.

    Note: This also deep-copies the embedded PlayerState objects and their hands,
    tricks, etc., so the cloned deal can be modified freely without affecting
    the original.
    """
    return copy.deepcopy(ds)
