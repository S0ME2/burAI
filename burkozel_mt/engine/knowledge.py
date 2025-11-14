from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Set

from .card import Card, all_cards


@dataclass
class CardKnowledge:
    """
    Extremely simple public card-knowledge tracker for AI use.

    We only track which cards have been *seen* so far in the deal
    (e.g. appeared in tricks, were shown as face-up trump, etc.).

    This is intentionally minimal but provides enough structure for:
    - Estimating which cards might still be in opponents' hands or stock.
    - Building simple heuristics for AI (e.g., "trumps remaining").
    """

    seen_cards: Set[Card] = field(default_factory=set)

    def mark_seen(self, cards: Iterable[Card]) -> None:
        """
        Mark the given cards as seen.

        Typical usage:
        - After each trick is revealed and moved to someone's trick pile.
        - When the face-up trump is revealed.
        """
        self.seen_cards.update(cards)

    def is_seen(self, card: Card) -> bool:
        """Return True if this card has been marked as seen."""
        return card in self.seen_cards

    def unseen_cards(self, deck: Iterable[Card] | None = None) -> List[Card]:
        """
        Return a list of cards that have *not* been seen yet.

        Parameters
        ----------
        deck:
            Optional iterable of cards to treat as the full universe.
            If None, uses the standard 36-card Burkozel deck via all_cards().

        Returns
        -------
        List[Card]
            Cards that are not in `seen_cards`.
        """
        if deck is None:
            deck = all_cards()
        return [c for c in deck if c not in self.seen_cards]

    def reset(self) -> None:
        """Clear all knowledge (e.g., when starting a new deal)."""
        self.seen_cards.clear()
