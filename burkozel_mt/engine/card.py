from dataclasses import dataclass
from typing import Iterable, List


# Canonical ranks and suits for Burkozel
RANKS: tuple[str, ...] = ("6", "7", "8", "9", "T", "J", "Q", "K", "A")
SUITS: tuple[str, ...] = ("S", "H", "D", "C")  # Spades, Hearts, Diamonds, Clubs

# Rank power for beating:
# A > T > K > Q > J > 9 > 8 > 7 > 6
_RANK_POWER: dict[str, int] = {
    "6": 0,
    "7": 1,
    "8": 2,
    "9": 3,
    "J": 4,
    "Q": 5,
    "K": 6,
    "T": 7,
    "A": 8,
}

# Point values:
# A = 11, T = 10, K = 4, Q = 3, J = 2, 9/8/7/6 = 0
_RANK_POINTS: dict[str, int] = {
    "6": 0,
    "7": 0,
    "8": 0,
    "9": 0,
    "T": 10,
    "J": 2,
    "Q": 3,
    "K": 4,
    "A": 11,
}


@dataclass(frozen=True)
class Card:
    """
    Representation of a single card in the 36-card Burkozel deck.

    rank: one of "6","7","8","9","T","J","Q","K","A"
    suit: one of "S","H","D","C"  (Spades, Hearts, Diamonds, Clubs)
    """
    rank: str
    suit: str

    def __post_init__(self) -> None:
        # Basic validation to catch bugs early in engine / tests
        if self.rank not in RANKS:
            raise ValueError(f"Invalid rank: {self.rank!r}")
        if self.suit not in SUITS:
            raise ValueError(f"Invalid suit: {self.suit!r}")


def all_cards() -> List[Card]:
    """
    Return the full 36-card Burkozel deck as a list.

    Order is deterministic: ranks in RANKS order, then suits in SUITS order.
    """
    return [Card(rank, suit) for suit in SUITS for rank in RANKS]


def parse_card_code(code: str) -> Card:
    """
    Parse a 2-character card code like 'AS', 'TH', '9D' into a Card.

    The format is:
        code[0] -> rank (e.g. 'A', 'T', '9')
        code[1] -> suit (one of 'S','H','D','C')
    """
    code = code.strip().upper()
    if len(code) != 2:
        raise ValueError(f"Card code must be 2 characters, got {code!r}")
    rank, suit = code[0], code[1]
    return Card(rank=rank, suit=suit)


def format_card(card: Card) -> str:
    """
    Format a Card into a 2-character code like 'AS', 'TH', '9D'.
    """
    return f"{card.rank}{card.suit}"


def card_points(c: Card) -> int:
    """
    Return the point value of a single card according to Burkozel rules.
    """
    return _RANK_POINTS[c.rank]


def rank_power(rank: str) -> int:
    """
    Return the power of a rank for comparison when beating cards.

    Higher integer means stronger card.
    """
    try:
        return _RANK_POWER[rank]
    except KeyError as exc:
        raise ValueError(f"Invalid rank: {rank!r}") from exc


def total_points(cards: Iterable[Card]) -> int:
    """
    Sum the point values of a collection of cards.
    """
    return sum(card_points(c) for c in cards)


# ---------------------------------------------------------------------------
# Deterministic card ordering helper (for UI and any engine logic that needs it)
# ---------------------------------------------------------------------------

# Requested order for display / indexing:
#   Suit order : S < H < C < D
#   Rank order : 6 < 7 < 8 < 9 < J < Q < K < T < A
DISPLAY_SUITS: tuple[str, ...] = ("S", "H", "C", "D")
DISPLAY_RANKS: tuple[str, ...] = ("6", "7", "8", "9", "J", "Q", "K", "T", "A")

_SUITS_ORDER_INDEX = {s: i for i, s in enumerate(DISPLAY_SUITS)}
_RANK_DISPLAY_INDEX = {r: i for i, r in enumerate(DISPLAY_RANKS)}


def card_sort_key(card: Card) -> tuple[int, int]:
    """
    Sort key for a Card using the deterministic display order.

    This is safe to use anywhere we need a stable ordering of cards
    (e.g. UI hand display, logging, or comparing unordered card sets).
    """
    return (_SUITS_ORDER_INDEX[card.suit], _RANK_DISPLAY_INDEX[card.rank])


def sort_cards(cards: Iterable[Card]) -> List[Card]:
    """
    Return a new list of cards sorted by (suit, rank) using the display order.
    """
    return sorted(cards, key=card_sort_key)

