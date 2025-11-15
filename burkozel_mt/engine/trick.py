from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Literal
import itertools

from .card import Card, rank_power
from .combos import classify_combo, PRIORITY_ORDER
from .deck import draw_one_from_stock
from .state import DealState


DefenseMode = Literal["BEAT", "THROW"]


def enforce_same_suit(cards: List[Card]) -> bool:
    """
    Return True if all cards share the same suit (or list is empty/size 1).
    """
    if not cards:
        return False
    suits = {c.suit for c in cards}
    return len(suits) == 1


def can_beat(attack: Card, defend: Card, trump_suit: str) -> bool:
    """
    Determine if `defend` card can beat `attack` card under Burkozel rules.

    Rules
    -----
    - If both cards are of the same suit:
        defend must have strictly higher rank power.
    - If suits differ:
        defend can beat attack only if defend.suit == trump_suit and
        attack.suit != trump_suit (i.e. trump beats any non-trump).
    """
    if attack.suit == defend.suit:
        return rank_power(defend.rank) > rank_power(attack.rank)
    # Different suits
    if defend.suit == trump_suit and attack.suit != trump_suit:
        return True
    return False


def _cards_in_hand(ds: DealState, seat: int, cards: List[Card]) -> bool:
    """
    Return True if all given cards are currently in the specified player's hand.
    """
    hand = ds.players[seat].hand
    # Since deck is unique (36 distinct cards), simple membership checks are fine.
    return all(c in hand for c in cards)


def validate_lead(ds: DealState, seat: int, cards: List[Card]) -> bool:
    """
    Validate a proposed lead from `seat` using given cards.

    Conditions
    ----------
    - Deal must not be finished.
    - It must currently be this seat's turn to lead:
        seat == ds.leader_idx and ds.defender_idx is None.
    - There must be no unfinished trick on the table:
        ds.current_trick and ds.current_lead_cards should be empty.
    - 1–3 cards:
        - All cards must be in the leader's hand.
        - All cards must share the same suit.
    - 4 cards:
        - All cards must be in the leader's hand.
        - The 4-card set must form a valid combo (Bura, Molodka, 4 ends, Moscow).
    - 0 or >4 cards: invalid.
    """
    if ds.finished:
        return False

    if seat != ds.leader_idx:
        return False
    if ds.defender_idx is not None:
        # Waiting for defense, cannot lead a new trick.
        return False
    if ds.current_trick or ds.current_lead_cards:
        # Previous trick not fully resolved in state.
        return False

    n = len(cards)
    if n == 0 or n > 4:
        return False

    # All cards must be in leader's hand.
    if not _cards_in_hand(ds, seat, cards):
        return False

    # Ensure no duplicates in the selection itself.
    if len(set(cards)) != len(cards):
        return False

    if n in (1, 2, 3):
        return enforce_same_suit(cards)

    # n == 4 -> must be a valid combo
    combo = classify_combo(cards, ds.trump_suit)
    return combo is not None


def _can_full_beat(attack_cards: List[Card], defense_cards: List[Card], trump_suit: str) -> bool:
    """
    Check if the provided defense_cards can beat the attack_cards, considering
    all permutations of the defense cards.

    We require a one-to-one mapping from attack -> defend where each
    defend beats the corresponding attack.
    """
    if len(attack_cards) != len(defense_cards):
        return False
    n = len(attack_cards)
    if n == 0:
        return False

    for perm in itertools.permutations(defense_cards, n):
        if all(can_beat(a, d, trump_suit) for a, d in zip(attack_cards, perm)):
            return True
    return False


def validate_defense_beat(ds: DealState, seat: int, defense_cards: List[Card]) -> bool:
    """
    Validate a defense of type BEAT from `seat` using defense_cards.

    Conditions
    ----------
    - Deal must not be finished.
    - There must be an active leader and prepared lead:
        ds.current_lead_cards is non-empty and ds.defender_idx is not None.
    - `seat` must be the current defender.
    - The number of defense cards must equal the number of led cards.
    - All defense cards must be in defender's hand and distinct.
    - There must exist an assignment of defense cards to led cards such that
      each defense card beats its assigned led card.
    """
    if ds.finished:
        return False
    if ds.defender_idx is None:
        return False
    if seat != ds.defender_idx:
        return False
    if not ds.current_lead_cards:
        return False

    n_lead = len(ds.current_lead_cards)
    n_def = len(defense_cards)
    if n_def != n_lead or n_def == 0:
        return False

    if not _cards_in_hand(ds, seat, defense_cards):
        return False

    if len(set(defense_cards)) != len(defense_cards):
        return False

    return _can_full_beat(ds.current_lead_cards, defense_cards, ds.trump_suit)


def validate_defense_throw(ds: DealState, seat: int, defense_cards: List[Card]) -> bool:
    """
    Validate a defense of type THROW from `seat` using defense_cards.

    Conditions
    ----------
    - Deal must not be finished.
    - There must be an active lead and defender.
    - `seat` must be the current defender.
    - The number of cards thrown must equal the number of led cards.
    - All defense cards must be in defender's hand and distinct.
      (No additional constraints; cards can be of any suit/rank.)
    """
    if ds.finished:
        return False
    if ds.defender_idx is None:
        return False
    if seat != ds.defender_idx:
        return False
    if not ds.current_lead_cards:
        return False

    n_lead = len(ds.current_lead_cards)
    n_def = len(defense_cards)
    if n_def != n_lead or n_def == 0:
        return False

    if not _cards_in_hand(ds, seat, defense_cards):
        return False

    if len(set(defense_cards)) != len(defense_cards):
        return False

    return True


def _refill_hands_after_trick(ds: DealState, taker_idx: int) -> None:
    """
    Refill players' hands from the stock after a trick.

    Rules
    -----
    - Players draw from the **top** of the stock (end of list).
    - Drawing order starts from the taker and proceeds clockwise.
    - In each pass, each player draws at most one card.
    - Continue passes until:
        * everyone has 4 cards, or
        * the stock is empty.
    """
    num_players = ds.num_players
    while True:
        if not ds.stock:
            break

        any_drew = False
        for offset in range(num_players):
            seat = (taker_idx + offset) % num_players
            player = ds.players[seat]
            if len(player.hand) >= 4:
                continue
            card = draw_one_from_stock(ds)
            if card is None:
                break
            player.hand.append(card)
            any_drew = True

        if not any_drew:
            # Either everyone has 4 cards, or stock was empty at the start of pass.
            break


def _all_hands_empty(ds: DealState) -> bool:
    return all(len(p.hand) == 0 for p in ds.players)


def _priority_index(name: str) -> int:
    """
    Helper: numeric combo priority where lower is stronger (0 == strongest).

    Uses PRIORITY_ORDER from combos.py to ensure consistent ordering:
        Bura > Molodka > 4 ends > Moscow
    """
    try:
        return PRIORITY_ORDER.index(name)
    except ValueError:
        # Unknown combo name -> treat as weakest.
        return len(PRIORITY_ORDER)


def _best_combo_in_hand(cards: List[Card], trump: str) -> Optional[tuple[str, List[Card]]]:
    """
    Find the strongest 4-card combo available in a hand, if any.

    Returns
    -------
    (combo_name, combo_cards) or None

    - combo_name is one of "Bura", "Molodka", "4 ends", "Moscow".
    - combo_cards is the exact 4-card subset that forms the combo.

    This is used for the "forced combo" feature: after a player takes a trick
    and refills their hand, if their HAND contains any valid combo, that combo
    may be forced as their next lead.
    """
    if len(cards) < 4:
        return None

    best_name: Optional[str] = None
    best_cards: Optional[List[Card]] = None
    best_idx = len(PRIORITY_ORDER)

    for subset in itertools.combinations(cards, 4):
        subset_list = list(subset)
        combo = classify_combo(subset_list, trump)
        if combo is None:
            continue
        idx = _priority_index(combo.name)
        if idx < best_idx:
            best_idx = idx
            best_name = combo.name
            best_cards = subset_list

    if best_name is None or best_cards is None:
        return None
    return best_name, best_cards


def _strongest_forced_combo_seat(ds: DealState) -> Optional[int]:
    """
    Determine which seat currently holds the strongest forced combo.

    Tiebreaker: if multiple seats share the same combo priority, prefer the
    current leader (to avoid unnecessary seat churn). Otherwise, return the
    first seat with the best priority.
    """
    if not ds.forced_combo_name_by_seat:
        return None

    best_idx = len(PRIORITY_ORDER)
    best_seats: List[int] = []

    for seat, name in enumerate(ds.forced_combo_name_by_seat):
        if not name:
            continue
        idx = _priority_index(name)
        if idx < best_idx:
            best_idx = idx
            best_seats = [seat]
        elif idx == best_idx:
            best_seats.append(seat)

    if not best_seats:
        return None
    if ds.leader_idx in best_seats:
        return ds.leader_idx
    return best_seats[0]


def recompute_forced_combos(ds: DealState) -> None:
    """
    Refresh forced-combo state for every seat based on the current hands.

    This should be called after any event that changes hands globally
    (initial deal, trick resolution/refill) so that the next leader
    is forced to play the strongest available combo in their hand.
    """
    if not ds.forced_combo_cards_by_seat or len(ds.forced_combo_cards_by_seat) != ds.num_players:
        ds.forced_combo_cards_by_seat = [None for _ in range(ds.num_players)]
    if not ds.forced_combo_name_by_seat or len(ds.forced_combo_name_by_seat) != ds.num_players:
        ds.forced_combo_name_by_seat = [None for _ in range(ds.num_players)]

    for seat, player in enumerate(ds.players):
        combo_info = _best_combo_in_hand(player.hand, ds.trump_suit)
        if combo_info is None:
            ds.forced_combo_cards_by_seat[seat] = None
            ds.forced_combo_name_by_seat[seat] = None
            continue
        combo_name, combo_cards = combo_info
        ds.forced_combo_cards_by_seat[seat] = list(combo_cards)
        ds.forced_combo_name_by_seat[seat] = combo_name

    # If any seat holds a forced combo, that seat should immediately become
    # the leader according to combo priority. This causes the combo to fire
    # automatically even if it wasn't originally their turn.
    best_seat = _strongest_forced_combo_seat(ds)
    if best_seat is not None:
        ds.leader_idx = best_seat
        ds.defender_idx = None


def _ensure_known_card_lists(ds: DealState) -> None:
    if not ds.known_cards_by_seat or len(ds.known_cards_by_seat) != ds.num_players:
        ds.known_cards_by_seat = [[] for _ in range(ds.num_players)]


def _add_known_cards(ds: DealState, seat: int, cards: List[Card]) -> None:
    _ensure_known_card_lists(ds)
    known_list = ds.known_cards_by_seat[seat]
    known_set = set(known_list)
    for card in cards:
        if card not in known_set:
            known_list.append(card)
            known_set.add(card)


def _record_known_cards(
    ds: DealState,
    leader_idx: int,
    defender_idx: int,
    defense_mode: DefenseMode,
    leader_cards: List[Card],
    defense_cards: List[Card],
) -> None:
    """
    Update per-seat knowledge after a trick resolves according to visibility rules.
    """
    # Leader always knows the cards they played.
    _add_known_cards(ds, leader_idx, leader_cards)
    # Leader also sees defender's cards only if the defender BEAT.
    if defense_mode == "BEAT":
        _add_known_cards(ds, leader_idx, defense_cards)

    # Defender always knows their own cards.
    _add_known_cards(ds, defender_idx, defense_cards)
    # Defender always sees the leader's cards (they were led face-up).
    _add_known_cards(ds, defender_idx, leader_cards)


def resolve_trick(
    ds: DealState,
    leader_idx: int,
    defender_idx: int,
    defense_mode: DefenseMode,
    defense_cards: List[Card],
) -> int:
    """
    Resolve the current trick, moving cards from hands to the taker's tricks,
    refilling hands, and updating leader/defender.

    Parameters
    ----------
    ds:
        Current deal state.
    leader_idx:
        Seat index of the leader for this trick.
    defender_idx:
        Seat index of the defender for this trick.
    defense_mode:
        Either "BEAT" or "THROW".
    defense_cards:
        Cards played by defender as part of the chosen mode.

    Behavior
    --------
    1. Validate defense according to the chosen mode.
    2. Add defense_cards to `ds.current_trick`.
    3. Remove the led cards and defense cards from their owners' hands.
    4. Determine the taker:
        - If defense_mode == "BEAT": taker = defender_idx.
        - If defense_mode == "THROW": taker = leader_idx.
    5. Move all cards in `ds.current_trick` to taker's `tricks`, incrementing
       their trick_count.
    6. Set `ds.leader_idx = taker` and `ds.defender_idx = None`.
    7. Refill hands from stock, starting from taker and going clockwise.
    8. After refilling, recompute the best 4-card combo (if any) in each seat's
       hand and update the forced-combo state accordingly.
    9. If all hands are empty and stock is empty, mark `ds.finished = True`.
    10. Clear `ds.current_trick` and `ds.current_lead_cards`.

    Returns
    -------
    int
        The seat index of the taker, who becomes the next leader.
    """
    # 1. Validate according to mode.
    if defense_mode == "BEAT":
        if not validate_defense_beat(ds, defender_idx, defense_cards):
            raise ValueError("Invalid BEAT defense.")
    elif defense_mode == "THROW":
        if not validate_defense_throw(ds, defender_idx, defense_cards):
            raise ValueError("Invalid THROW defense.")
    else:
        raise ValueError(f"Unknown defense_mode: {defense_mode!r}")

    # 2. Add defense cards to the trick pile shown on the table.
    ds.current_trick.extend(defense_cards)

    # 3. Remove the led cards and defense cards from hands.
    leader = ds.players[leader_idx]
    defender = ds.players[defender_idx]

    for c in ds.current_lead_cards:
        # Cards are still in leader's hand when this is called.
        if c in leader.hand:
            leader.hand.remove(c)

    for c in defense_cards:
        if c in defender.hand:
            defender.hand.remove(c)

    # 4. Determine taker based on defense mode.
    if defense_mode == "BEAT":
        taker_idx = defender_idx
    else:
        taker_idx = leader_idx

    taker = ds.players[taker_idx]

    # 5. Award all trick cards to taker.
    taker.take_trick(ds.current_trick)
    _record_known_cards(
        ds=ds,
        leader_idx=leader_idx,
        defender_idx=defender_idx,
        defense_mode=defense_mode,
        leader_cards=list(ds.current_lead_cards),
        defense_cards=list(defense_cards),
    )

    # 6. Update leader/defender for next trick.
    ds.leader_idx = taker_idx
    ds.defender_idx = None

    # 7. Refill hands from stock.
    _refill_hands_after_trick(ds, taker_idx)

    # 8. Forced-combo logic: recompute combo requirements for all seats now that
    #    hands have potentially changed due to the refill.
    recompute_forced_combos(ds)

    # 9. Check if deal is finished.
    if not ds.stock and _all_hands_empty(ds):
        ds.finished = True

    # 10. Clear table.
    ds.current_trick.clear()
    ds.current_lead_cards.clear()

    return taker_idx
