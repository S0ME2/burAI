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

    # Check whether this is the hidden trump being drawn.
    if ds.hidden_trump is not None and not ds.hidden_trump_revealed:
        if card == ds.hidden_trump:
            ds.hidden_trump_revealed = True

    return card
