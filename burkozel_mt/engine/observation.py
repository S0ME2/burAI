from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .card import Card
from .state import DealState, MatchState


@dataclass
class Observation:
    """
    Per-seat observation of the current deal and match state.

    IMPORTANT: This must *not* reveal opponents' hands or hidden cards.
    It is safe to expose:
    - Own hand and trick pile
    - Public trump info (suit, face-up trump card, hidden-trump flag)
    - Current trick cards on the table
    - Stock size (but not its contents)
    - Running penalties per seat
    """
    seat: int
    num_players: int
    team_mode: bool

    hand: List[Card]
    own_tricks: List[Card]
    own_trick_count: int

    trump_suit: str
    face_up_trump: Optional[Card]
    hidden_trump_revealed: bool

    current_trick_cards: List[Card]
    leader_idx: int
    defender_idx: Optional[int]

    stock_size: int
    penalties: List[int]
    deal_finished: bool


def observe_deal_state(ds: DealState, match: MatchState, seat: int) -> Observation:
    """
    Build a per-seat Observation from the full DealState and MatchState.

    Constraints
    -----------
    - Does NOT expose opponents' hands.
    - Does NOT expose the identity of the hidden trump card.
    - Only uses public or seat-local information plus aggregate values
      (like stock size, penalties).

    Parameters
    ----------
    ds:
        Current deal state.
    match:
        Current match state (for running penalties etc.).
    seat:
        Seat index for which we are building the observation.

    Returns
    -------
    Observation
    """
    if not (0 <= seat < ds.num_players):
        raise IndexError(f"Seat {seat} is out of range for {ds.num_players} players")

    player = ds.players[seat]

    known_cards: Optional[List[Card]] = None
    if ds.known_cards_by_seat and len(ds.known_cards_by_seat) == ds.num_players:
        known_cards = list(ds.known_cards_by_seat[seat])
    if known_cards is None:
        known_cards = []

    return Observation(
        seat=seat,
        num_players=ds.num_players,
        team_mode=ds.team_mode,
        hand=list(player.hand),
        own_tricks=known_cards,
        own_trick_count=player.trick_count,
        trump_suit=ds.trump_suit,
        face_up_trump=ds.face_up_trump,
        hidden_trump_revealed=ds.hidden_trump_revealed,
        current_trick_cards=list(ds.current_trick),
        leader_idx=ds.leader_idx,
        defender_idx=ds.defender_idx,
        stock_size=len(ds.stock),
        penalties=list(match.penalties),
        deal_finished=ds.finished,
    )
