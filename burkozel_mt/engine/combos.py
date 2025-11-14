from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional
import itertools

from .card import Card

# Priority: higher index earlier in rules, but we will treat
# PRIORITY_ORDER[0] as the strongest when comparing.
PRIORITY_ORDER: List[str] = ["Bura", "Molodka", "4 ends", "Moscow"]


@dataclass(frozen=True)
class Combo:
    """
    Represents a special 4-card combination (combo) in Burkozel.

    Implemented variants (documented choices):

    - Bura:
        4 trump cards (any ranks, all suits == trump_suit).

    - Molodka:
        4 cards of the same suit, which is *not* trump_suit.

    - 4 ends:
        Any 4-card set where *every* card is either Ten ('T') or Ace ('A').
        (We allow any mixture of tens and aces; this is the chosen variant.)

    - Moscow:
        Any 4-card set that contains:
            - at least 3 aces
            - and at least one ace of the trump suit.
        (We allow 3 or 4 aces in the 4 cards as long as one is trump-ace.)
    """

    name: str


def _is_bura(cards: List[Card], trump: str) -> bool:
    return len(cards) == 4 and all(c.suit == trump for c in cards)


def _is_molodka(cards: List[Card], trump: str) -> bool:
    if len(cards) != 4:
        return False
    suits = {c.suit for c in cards}
    return len(suits) == 1 and next(iter(suits)) != trump


def _is_four_ends(cards: List[Card]) -> bool:
    if len(cards) != 4:
        return False
    return all(c.rank in ("T", "A") for c in cards)


def _is_moscow(cards: List[Card], trump: str) -> bool:
    if len(cards) != 4:
        return False
    aces = [c for c in cards if c.rank == "A"]
    if len(aces) < 3:
        return False
    return any(a.suit == trump for a in aces)


def classify_combo(cards: List[Card], trump: str) -> Optional[Combo]:
    """
    Classify a *specific* 4-card set as a combo, if applicable.

    Returns
    -------
    Combo | None
        - Combo(name="Bura")    if 4 trumps.
        - Combo(name="Molodka") if 4 non-trump cards of the same suit.
        - Combo(name="4 ends")  if 4 cards are all Tens/Aces.
        - Combo(name="Moscow")  if 4 cards contain >=3 Aces and at least one trump Ace.
        - None                  if this 4-card set is not a special combo.

    Priority
    --------
    If a given 4-card set satisfies multiple definitions, the following
    priority is applied (highest first):

        Bura > Molodka > 4 ends > Moscow
    """
    if len(cards) != 4:
        return None

    # Apply priority order explicitly.
    if _is_bura(cards, trump):
        return Combo("Bura")
    if _is_molodka(cards, trump):
        return Combo("Molodka")
    if _is_four_ends(cards):
        return Combo("4 ends")
    if _is_moscow(cards, trump):
        return Combo("Moscow")

    return None


def _priority_index(name: str) -> int:
    """
    Helper: numeric priority where lower is stronger (0 == strongest).
    """
    try:
        return PRIORITY_ORDER.index(name)
    except ValueError:
        # Unknown combo name -> treat as weakest.
        return len(PRIORITY_ORDER)


def best_combo_in_hand(hand: List[Card], trump: str) -> Optional[Combo]:
    """
    Find the *strongest* combo available in a player's hand, if any.

    This scans all 4-card subsets of the hand, classifies each, and returns
    the combo with the best (lowest) priority index according to PRIORITY_ORDER.

    Note
    ----
    This function does **not** return which 4 cards form the combo, only
    its type. The engine can re-classify specific 4-card leads when needed.
    """
    best: Optional[Combo] = None
    best_idx: int = len(PRIORITY_ORDER)  # start weaker than all known combos

    if len(hand) < 4:
        return None

    for subset in itertools.combinations(hand, 4):
        combo = classify_combo(list(subset), trump)
        if combo is None:
            continue
        idx = _priority_index(combo.name)
        if idx < best_idx:
            best = combo
            best_idx = idx

    return best
