from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .card import Card


@dataclass
class PlayerState:
    """
    Per-seat state for a player within a deal/match.

    Attributes
    ----------
    name:
        Human-readable name or identifier for the seat.
    hand:
        Cards currently held in hand (hidden from other players).
    tricks:
        All cards taken in tricks during the current deal.
    trick_count:
        Number of tricks taken in the current deal (used for scoring ties etc.).
    team_id:
        Identifier for the team this seat belongs to.
        - In 4-player 2v2: 0 or 1
        - In FFA modes (2p/3p): None
    """

    name: str
    hand: List[Card] = field(default_factory=list)
    tricks: List[Card] = field(default_factory=list)
    trick_count: int = 0
    team_id: Optional[int] = None

    def clear_for_new_deal(self) -> None:
        """
        Reset per-deal data (hand, tricks, trick_count) while keeping identity/team.
        """
        self.hand.clear()
        self.tricks.clear()
        self.trick_count = 0

    def receive_cards(self, cards: List[Card]) -> None:
        """
        Add cards to the player's hand.
        """
        self.hand.extend(cards)

    def take_trick(self, cards: List[Card]) -> None:
        """
        Add the won trick's cards to this player's trick pile and increment count.
        """
        self.tricks.extend(cards)
        self.trick_count += 1


def default_team_id_for_seat(
    seat: int, num_players: int, team_mode: bool
) -> Optional[int]:
    """
    Compute a default team_id for a given seat.

    - For 4-player team mode:
        seats 0 & 2 -> team 0
        seats 1 & 3 -> team 1
    - Otherwise: None (no teams / FFA).
    """
    if not team_mode:
        return None
    if num_players != 4:
        # Only 4-player games use team mode in this ruleset.
        return None
    # 0 & 2 vs 1 & 3
    return 0 if seat % 2 == 0 else 1


def make_players(
    num_players: int,
    names: Optional[List[str]] = None,
    team_mode: bool = False,
) -> List[PlayerState]:
    """
    Helper to create an initial list of PlayerState objects.

    Parameters
    ----------
    num_players:
        Number of seats (2, 3, or 4).
    names:
        Optional list of names; if shorter than num_players or None,
        defaults like 'P1', 'P2', ... are used for missing entries.
    team_mode:
        Whether to assign default team IDs (only meaningful for 4-player).

    Returns
    -------
    List[PlayerState]
    """
    if num_players not in (2, 3, 4):
        raise ValueError(f"Unsupported number of players: {num_players}")

    names = names or []
    players: List[PlayerState] = []
    for seat in range(num_players):
        name = names[seat] if seat < len(names) else f"P{seat + 1}"
        team_id = default_team_id_for_seat(seat, num_players, team_mode)
        players.append(PlayerState(name=name, team_id=team_id))
    return players
