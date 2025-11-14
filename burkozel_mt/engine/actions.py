from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple, Literal

from .card import Card

DefenseMode = Literal["BEAT", "THROW"]


@dataclass(frozen=True)
class LeadAction:
    """
    Represents a leader's choice of cards to start a trick.

    Attributes
    ----------
    cards:
        The cards led by the leader. Length:
        - 1–3 cards of the same suit for normal leads.
        - 4 cards forming a valid combo (Bura, Molodka, 4 ends, Moscow).
    combo_name:
        Optional name of the combo if this is a 4-card combo lead.
        Examples: "Bura", "Molodka", "4 ends", "Moscow".
        None for normal (non-combo) leads.
    """

    cards: Tuple[Card, ...]
    combo_name: str | None = None


@dataclass(frozen=True)
class DefenseAction:
    """
    Represents the defender's binary choice: BEAT or THROW.

    Attributes
    ----------
    mode:
        "BEAT"  -> defender attempts to beat all led cards;
                   must provide the same number of cards, each beating one.
        "THROW" -> defender concedes and throws exactly as many cards as
                   were led, of any ranks/suits.
    cards:
        The defender's cards used for the chosen mode.
    """

    mode: DefenseMode
    cards: Tuple[Card, ...]
