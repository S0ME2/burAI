from __future__ import annotations

from typing import List, Optional
import random

from .card import Card, all_cards
from .state import DealState


def new_deck() -> List[Card]:
    """
    Create a fresh 36-card Burkozel deck (unshuffled).

    The order is deterministic and matches `all_cards()`.
    """
    return all_cards()


def new_shuffled_deck(rng: Optional[random.Random] = None) -> List[Card]:
    """
    Create a new shuffled Burkozel deck.

    Parameters
    ----------
    rng:
        Optional `random.Random` instance.
        If None, uses the global random module.
    """
    deck = new_deck()
    if rng is None:
        random.shuffle(deck)
    else:
        rng.shuffle(deck)
    return deck


def stock_size(ds: DealState) -> int:
    """
    Convenience helper: return the current number of cards in the stock.
    """
    return len(ds.stock)


def draw_top(stock: List[Card]) -> Optional[Card]:
    """
    Draw a single card from the top of a stock list.

    Conventions
    -----------
    - The **top** of the stock is at the **end** of the list (index -1).
    - Returns None if the stock is empty.
    """
    if not stock:
        return None
    return stock.pop()  # pop from end -> top


def draw_one_from_stock(ds: DealState) -> Optional[Card]:
    """
    Draw a single card from the deal's stock, updating hidden-trump state.

    Behavior
    --------
    - Draws from the top of `ds.stock` (end of list).
    - If the drawn card is the `hidden_trump` and it has not yet been
      revealed, sets `ds.hidden_trump_revealed = True`.
    - Returns the drawn card, or None if the stock is empty.
    """
    card = draw_top(ds.stock)
    if card is None:
        return None

    # Check whether we drew one of the special trump indicator cards.
    if ds.hidden_trump is not None:
        # If the visible face-up card was drawn before the hidden trump,
        # promote the hidden trump to be the new visible indicator and
        # immediately update the trump suit.
        if (
            not ds.hidden_trump_revealed
            and ds.face_up_trump is not None
            and card == ds.face_up_trump
        ):
            ds.face_up_trump = ds.hidden_trump
            ds.trump_suit = ds.face_up_trump.suit

        # Drawing the hidden trump reveals it and fixes the trump suit to
        # that card for the remainder of the deal.
        if not ds.hidden_trump_revealed and card == ds.hidden_trump:
            ds.hidden_trump_revealed = True
            ds.face_up_trump = card
            ds.trump_suit = card.suit

    return card
