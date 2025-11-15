from __future__ import annotations

from typing import List
import itertools
import random

from .actions import LeadAction, DefenseAction
from .card import Card, total_points
from .combos import classify_combo
from .scoring import compute_penalties
from .state import DealState, MatchState, init_new_deal
from .trick import (
    validate_lead,
    validate_defense_beat,
    validate_defense_throw,
    resolve_trick,
    recompute_forced_combos,
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _defender_for_leader(ds: DealState, leader_idx: int) -> int:
    """
    Determine the defender seat for a given leader, according to the rules:

    - 2 players: defender is simply the other player.
    - 3/4 players: defender is the next player clockwise from the leader.
    """
    if ds.num_players == 2:
        return 1 - leader_idx
    return (leader_idx + 1) % ds.num_players


def _same_card_multiset(a: List[Card], b: List[Card]) -> bool:
    """
    Compare two collections of cards as multisets (ignoring order).

    Deck contains only unique cards, but we keep length checks for safety.
    """
    if len(a) != len(b):
        return False
    return set(a) == set(b)


# ---------------------------------------------------------------------------
# Deal initialization
# ---------------------------------------------------------------------------


def deal_initial(match: MatchState, rng: random.Random) -> DealState:
    """
    Initialize the first (or a new) deal for the given match.

    Thin wrapper around `init_new_deal` from state.py, kept here for a
    clearer engine-level API.
    """
    ds = init_new_deal(match, rng)
    # Initial hands might already contain combos (e.g., an opening Bura), so
    # precompute forced-combo state before the first lead.
    recompute_forced_combos(ds)
    return ds


# ---------------------------------------------------------------------------
# Legal action generation
# ---------------------------------------------------------------------------


def legal_leads(ds: DealState, seat: int) -> List[LeadAction]:
    """
    Generate all legal lead actions for the given seat in the current deal.

    Rules enforced
    --------------
    - The deal must not be finished.
    - It must currently be this seat's turn to lead:
        seat == ds.leader_idx and ds.defender_idx is None.
    - There must be no active trick on the table:
        ds.current_trick and ds.current_lead_cards must be empty.
    - Forced combo:
        If this seat has a stored forced combo (from previous tricks), and
        that combo is still playable (all cards are in hand, and the defender
        has at least that many cards), then **only** that combo is returned
        as a legal lead.
    - Otherwise, normal leads:
        * 1–3 cards of the same suit.
        * 4 cards only if they form a valid combo (Bura, Molodka, 4 ends, Moscow).
        * Additionally, to keep the game well-posed, the number of cards led
          cannot exceed the number of cards currently held by the defender.
    """
    if ds.finished:
        return []
    if seat != ds.leader_idx:
        return []
    if ds.defender_idx is not None:
        return []
    if ds.current_trick or ds.current_lead_cards:
        return []

    player = ds.players[seat]
    hand = list(player.hand)
    if not hand:
        return []

    defender_idx = _defender_for_leader(ds, seat)
    defender_hand_size = len(ds.players[defender_idx].hand)

    # Ensure forced-combo arrays are properly sized.
    if not ds.forced_combo_cards_by_seat or len(ds.forced_combo_cards_by_seat) != ds.num_players:
        ds.forced_combo_cards_by_seat = [None for _ in range(ds.num_players)]
    if not ds.forced_combo_name_by_seat or len(ds.forced_combo_name_by_seat) != ds.num_players:
        ds.forced_combo_name_by_seat = [None for _ in range(ds.num_players)]

    # Forced-combo logic: if a forced combo exists for this seat and is still
    # playable, return ONLY that lead.
    forced_cards = ds.forced_combo_cards_by_seat[seat]
    forced_name = ds.forced_combo_name_by_seat[seat]

    if forced_cards is not None:
        # Check if all forced cards are still in hand and defender can in
        # principle respond with at least that many cards.
        if len(forced_cards) <= defender_hand_size and all(c in hand for c in forced_cards):
            return [
                LeadAction(
                    cards=tuple(forced_cards),
                    combo_name=forced_name,
                )
            ]
        else:
            # Forced combo is no longer valid (cards were played or defender
            # cannot legally be expected to answer) -> clear it and fall back
            # to normal lead generation.
            ds.forced_combo_cards_by_seat[seat] = None
            ds.forced_combo_name_by_seat[seat] = None

    actions: List[LeadAction] = []

    # Group cards by suit for 1–3 card leads.
    cards_by_suit: dict[str, List[Card]] = {}
    for c in hand:
        cards_by_suit.setdefault(c.suit, []).append(c)

    # Normal leads: 1–3 cards of same suit, but not more than defender's hand size.
    for suit_cards in cards_by_suit.values():
        max_len = min(3, defender_hand_size, len(suit_cards))
        for n in range(1, max_len + 1):
            for combo in itertools.combinations(suit_cards, n):
                cards = list(combo)
                if validate_lead(ds, seat, cards):
                    actions.append(LeadAction(cards=tuple(cards), combo_name=None))

    # Combo leads: 4 cards forming a special combo.
    if defender_hand_size >= 4 and len(hand) >= 4:
        for combo_cards in itertools.combinations(hand, 4):
            cards = list(combo_cards)
            combo_obj = classify_combo(cards, ds.trump_suit)
            if combo_obj is None:
                continue
            if validate_lead(ds, seat, cards):
                actions.append(
                    LeadAction(cards=tuple(cards), combo_name=combo_obj.name)
                )

    # Deduplicate (in case multiple enumeration paths generate the same logical lead).
    unique: dict[tuple, LeadAction] = {}
    for act in actions:
        # Sort cards for a canonical key; combo_name distinguishes combo vs non-combo.
        key = (
            tuple(sorted(act.cards, key=lambda c: (c.suit, c.rank))),
            act.combo_name,
        )
        unique[key] = act

    return list(unique.values())


def legal_defenses(ds: DealState, seat: int, lead: LeadAction) -> List[DefenseAction]:
    """
    Generate all legal defense actions for the given seat and current lead.

    Parameters
    ----------
    ds:
        Current deal state (must reflect the active lead in ds.current_lead_cards).
    seat:
        Defender seat index.
    lead:
        The lead action that produced the current state. For safety, we
        may cross-check it against ds.current_lead_cards, but the engine
        primarily relies on the state in `ds`.

    Returns
    -------
    List[DefenseAction]
        All legal "BEAT" and "THROW" actions from this defender.
        May be empty if no legal response exists (which should be
        prevented by how leads are generated).
    """
    if ds.finished:
        return []
    if ds.defender_idx is None or seat != ds.defender_idx:
        return []
    if not ds.current_lead_cards:
        return []

    # Optional sanity check: ensure provided lead matches current_lead_cards.
    if tuple(lead.cards) != tuple(ds.current_lead_cards):
        # We won't fail hard; just proceed based on the authoritative state.
        pass

    defender = ds.players[seat]
    hand = list(defender.hand)
    n = len(ds.current_lead_cards)

    if len(hand) < n or n == 0:
        return []

    actions: List[DefenseAction] = []

    # THROW actions: any combination of n cards.
    for combo in itertools.combinations(hand, n):
        cards = list(combo)
        if validate_defense_throw(ds, seat, cards):
            actions.append(DefenseAction(mode="THROW", cards=tuple(cards)))

    # BEAT actions: any combination of n cards that can fully beat the lead.
    for combo in itertools.combinations(hand, n):
        cards = list(combo)
        if validate_defense_beat(ds, seat, cards):
            actions.append(DefenseAction(mode="BEAT", cards=tuple(cards)))

    # Deduplicate, in case multiple validation paths overlap.
    unique: dict[tuple, DefenseAction] = {}
    for act in actions:
        key = (act.mode, tuple(sorted(act.cards, key=lambda c: (c.suit, c.rank))))
        unique[key] = act

    return list(unique.values())


# ---------------------------------------------------------------------------
# State application helpers
# ---------------------------------------------------------------------------


def apply_lead(ds: DealState, seat: int, action: LeadAction) -> None:
    """
    Apply a chosen lead action to the deal state.

    Effects
    -------
    - Validates the action.
    - If the seat had a matching forced combo stored, that forced combo
      is cleared (it has now been "spent").
    - Records the leader's cards into `ds.current_lead_cards` and `ds.current_trick`.
    - Determines and sets `ds.defender_idx` according to the rules.

    NOTE
    ----
    The actual removal of these cards from the leader's hand is done later
    in `resolve_trick`, when the trick is fully resolved (after defense).
    """
    if ds.finished:
        raise ValueError("Cannot lead: deal is already finished.")
    if seat != ds.leader_idx:
        raise ValueError("Cannot lead: not this seat's turn to lead.")
    if ds.defender_idx is not None:
        raise ValueError("Cannot lead: waiting for defense.")
    if ds.current_trick or ds.current_lead_cards:
        raise ValueError("Cannot lead: a trick is already in progress.")

    cards = list(action.cards)
    if not validate_lead(ds, seat, cards):
        raise ValueError("Invalid lead action.")

    # Ensure forced-combo arrays are consistent.
    if not ds.forced_combo_cards_by_seat or len(ds.forced_combo_cards_by_seat) != ds.num_players:
        ds.forced_combo_cards_by_seat = [None for _ in range(ds.num_players)]
    if not ds.forced_combo_name_by_seat or len(ds.forced_combo_name_by_seat) != ds.num_players:
        ds.forced_combo_name_by_seat = [None for _ in range(ds.num_players)]

    # If this seat had a forced combo and it matches the chosen cards (as a
    # multiset), clear the forced combo – it has been used.
    forced_cards = ds.forced_combo_cards_by_seat[seat]
    if forced_cards is not None and _same_card_multiset(forced_cards, cards):
        ds.forced_combo_cards_by_seat[seat] = None
        ds.forced_combo_name_by_seat[seat] = None

    ds.current_lead_cards = cards.copy()
    ds.current_trick = cards.copy()

    # Determine defender for this trick.
    ds.defender_idx = _defender_for_leader(ds, seat)


def apply_defense(ds: DealState, seat: int, action: DefenseAction) -> None:
    """
    Apply a chosen defense action to the deal state, resolving the trick.

    This delegates to `resolve_trick`, which:
    - Validates the defense.
    - Updates hands, tricks, leader index.
    - Refills hands from stock.
    - Recomputes forced combos for the trick taker (if any).
    - Marks deal as finished when appropriate.
    """
    if ds.finished:
        raise ValueError("Cannot defend: deal is already finished.")
    if ds.defender_idx is None or seat != ds.defender_idx:
        raise ValueError("Cannot defend: not this seat's turn to defend.")
    if not ds.current_lead_cards:
        raise ValueError("Cannot defend: no active lead to defend against.")

    cards = list(action.cards)
    # resolve_trick internally re-validates the defense and applies forced-combo logic.
    resolve_trick(
        ds=ds,
        leader_idx=ds.leader_idx,
        defender_idx=seat,
        defense_mode=action.mode,
        defense_cards=cards,
    )


def is_deal_over(ds: DealState) -> bool:
    """
    Return True if the current deal has finished (no cards in play or stock).
    """
    return ds.finished


def finalize_deal(ds: DealState, match: MatchState) -> None:
    """
    Finalize a completed deal and update the match penalties.

    Steps
    -----
    1. Compute card points and trick counts per seat from the deal state.
    2. Use `compute_penalties` to get per-seat penalties for this deal.
    3. Add these penalties to `match.penalties`.
    """
    if ds.num_players != match.num_players:
        raise ValueError("Deal and match must have the same number of players.")

    num_players = match.num_players

    deal_points = [total_points(p.tricks) for p in ds.players]
    trick_counts = [p.trick_count for p in ds.players]

    seat_penalties = compute_penalties(
        points=deal_points,
        trick_counts=trick_counts,
        num_players=num_players,
        team_mode=match.team_mode,
    )

    for i in range(num_players):
        match.penalties[i] += seat_penalties[i]
