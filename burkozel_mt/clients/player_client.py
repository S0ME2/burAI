from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from websockets.client import connect

from ..net.protocol import (
    decode_message,
    encode_message,
    make_action_choice_message,
    make_join_message,
)
from ..engine.card import parse_card_code, sort_cards, format_card


JSONDict = Dict[str, Any]

SUIT_ORDER: tuple[str, ...] = ("S", "H", "C", "D")
RANK_ORDER: tuple[str, ...] = ("6", "7", "8", "9", "T", "J", "Q", "K", "A")
RANK_INDEX = {rank: idx for idx, rank in enumerate(RANK_ORDER)}


# ---------------------------------------------------------------------------
# Generic input helpers
# ---------------------------------------------------------------------------


async def _prompt_line(prompt: str) -> str:
    """
    Async wrapper around input(), using an executor so the event loop
    isn't blocked.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, input, prompt)


async def _prompt_int_in_range(
    prompt: str,
    min_value: int,
    max_value: int,
) -> int:
    """
    Prompt the user for an integer in [min_value, max_value].
    """
    while True:
        raw = (await _prompt_line(prompt)).strip()
        if not raw:
            print("Please enter a number.")
            continue
        try:
            value = int(raw)
        except ValueError:
            print("Invalid input, please enter a number.")
            continue
        if value < min_value or value > max_value:
            print(f"Out of range, please choose between {min_value} and {max_value}.")
            continue
        return value


# ---------------------------------------------------------------------------
# Card ordering + selection helpers
# ---------------------------------------------------------------------------


def _sorted_hand_codes(hand_codes: List[str]) -> List[str]:
    """
    Sort a list of card codes using the canonical engine order:

    Suit order : S < H < C < D
    Rank order : 6 < 7 < 8 < 9 < J < Q < K < T < A
    """
    cards = [parse_card_code(c) for c in hand_codes]
    sorted_cards = sort_cards(cards)
    return [format_card(c) for c in sorted_cards]


async def _prompt_card_selection(
    sorted_hand: List[str],
    required_count: Optional[int],
    action_label: str,
) -> List[str]:
    """
    Prompt the user to select cards by INDEX and/or CARD CODE.

    - sorted_hand:
        Hand in deterministic display order. Indices refer to this list.
    - required_count:
        If not None, the user must select exactly this many cards.
    - action_label:
        A short verb phrase for prompts (e.g. "lead", "beat", "throw").
    """
    max_index = len(sorted_hand) - 1

    while True:
        if required_count is None:
            count_hint = ""
        else:
            count_hint = f"exactly {required_count} card(s) "

        line = (
            await _prompt_line(
                f"Select {count_hint}to {action_label} "
                "(indices and/or card codes, e.g. '0 2 QD'): "
            )
        ).strip()

        if not line:
            print("Please enter at least one index or card code.")
            continue

        # Split on common separators.
        for ch in [",", ";"]:
            line = line.replace(ch, " ")
        tokens = [t for t in line.split() if t]

        selected: List[str] = []
        ok = True

        for tok in tokens:
            t = tok.strip()
            if not t:
                continue

            # Index token (digits only)
            if t.isdigit():
                idx = int(t)
                if idx < 0 or idx > max_index:
                    print(f"Index {idx} is out of range [0..{max_index}].")
                    ok = False
                    break
                code = sorted_hand[idx]
            else:
                # Card code token
                try:
                    card = parse_card_code(t)
                except ValueError:
                    print(f"'{t}' is not a valid card code (expected like QD, 6C, TS).")
                    ok = False
                    break
                code = format_card(card)
                if code not in sorted_hand:
                    print(f"Card {code} is not in your current hand.")
                    ok = False
                    break

            if code in selected:
                print(f"You have selected {code} more than once; each card must be unique.")
                ok = False
                break

            selected.append(code)

        if not ok:
            continue

        if required_count is not None and len(selected) != required_count:
            print(
                f"You must select exactly {required_count} card(s), "
                f"but you selected {len(selected)}."
            )
            continue

        return selected


# ---------------------------------------------------------------------------
# Observation & pretty-print helpers
# ---------------------------------------------------------------------------


def _print_observation(obs: JSONDict) -> None:
    """
    Pretty-print the serialized Observation for the player.
    """
    seat = obs["seat"]
    num_players = obs["num_players"]
    team_mode = obs["team_mode"]

    raw_hand = obs["hand"]
    hand = _sorted_hand_codes(raw_hand)

    own_tricks = obs["own_tricks"]
    own_trick_count = obs["own_trick_count"]

    trump_suit = obs["trump_suit"]
    face_up_trump = obs["face_up_trump"]
    hidden_trump_revealed = obs["hidden_trump_revealed"]

    current_trick_cards = obs["current_trick_cards"]
    leader_idx = obs["leader_idx"]
    defender_idx = obs["defender_idx"]

    stock_size = obs["stock_size"]
    penalties = obs["penalties"]
    deal_finished = obs["deal_finished"]

    print("\n============================================================")
    print(f"Seat {seat} / {num_players} players  |  Team mode: {team_mode}")
    print("------------------------------------------------------------")
    print(f"Your hand       : {' '.join(hand) if hand else '(empty)'}")
    summary = _summarize_known_tricks(own_tricks)
    print(f"Your tricks     : {own_trick_count} tricks")
    print(f"Cards: {summary}")
    print(
        f"Trump suit      : {trump_suit}  |  "
        f"Face-up trump: {face_up_trump or '-'}  |  "
        f"Hidden trump revealed: {hidden_trump_revealed}"
    )
    print(
        f"Current trick   : {' '.join(current_trick_cards) if current_trick_cards else '(none)'}"
    )
    print(f"Leader seat     : {leader_idx}")
    print(f"Defender seat   : {defender_idx if defender_idx is not None else '-'}")
    print(f"Stock size      : {stock_size}")
    print(
        "Penalties       : "
        + ", ".join(f"s{i}={p}" for i, p in enumerate(penalties))
    )
    print(f"Deal finished   : {deal_finished}")
    print("============================================================\n")


def _summarize_known_tricks(trick_cards: List[str]) -> str:
    buckets: Dict[str, List[str]] = {suit: [] for suit in SUIT_ORDER}
    for code in trick_cards:
        try:
            card = parse_card_code(code)
        except ValueError:
            # Ignore malformed codes to keep the UI resilient.
            continue
        buckets[card.suit].append(card.rank)

    parts: List[str] = []
    for suit in SUIT_ORDER:
        ranks = buckets[suit]
        if ranks:
            sorted_ranks = ' '.join(
                sorted(ranks, key=lambda r: RANK_INDEX.get(r, len(RANK_ORDER)))
            )
        else:
            sorted_ranks = ""
        parts.append(f"{suit} ({sorted_ranks})")

    return ' '.join(parts)


def _print_hand_with_indices(hand: List[str]) -> None:
    """
    Show the player's hand with indices for manual selection.
    """
    print("Your hand (indexed):")
    if not hand:
        print("  (empty)")
        return
    for idx, card in enumerate(hand):
        print(f"  [{idx}] {card}")
    print()


def _describe_action(act: JSONDict) -> str:
    """
    Human-readable description of a single legal action.
    """
    kind = act.get("kind")
    if kind == "lead":
        cards = act.get("cards", [])
        combo_name = act.get("combo_name")
        if combo_name:
            return f"Lead {', '.join(cards)}  (Combo: {combo_name})"
        return f"Lead {', '.join(cards)}"
    elif kind == "defense":
        mode = act.get("mode")
        cards = act.get("cards", [])
        return f"Defend {mode} with {', '.join(cards)}"
    else:
        return f"(Unknown action kind: {kind})"


def _cards_match(action_cards: List[str], selected_cards: List[str]) -> bool:
    """
    Compare two card sets ignoring order.
    """
    return sorted(action_cards) == sorted(selected_cards)


# ---------------------------------------------------------------------------
# Leader interaction
# ---------------------------------------------------------------------------


async def _choose_lead_action(
    obs: JSONDict,
    legal_actions: List[JSONDict],
) -> Optional[JSONDict]:
    """
    Multi-step manual card selection for the leader.

    Flow:
    - Compute allowed card counts from legal lead actions.
    - Ask how many cards to lead (restricted to those counts).
    - Let user select exact cards by index/code from hand.
    - Match the selected set against legal lead actions.
    """
    raw_hand: List[str] = obs["hand"]
    sorted_hand = _sorted_hand_codes(raw_hand)

    # Filter only lead actions once.
    lead_actions = [a for a in legal_actions if a.get("kind") == "lead"]
    if not lead_actions:
        print("No legal lead actions available.")
        return None

    allowed_counts = sorted(
        {len(act.get("cards", [])) for act in lead_actions}
    )
    allowed_counts_str = ", ".join(str(c) for c in allowed_counts)

    while True:
        if not sorted_hand:
            print("Your hand is empty; there are no cards to lead.")
            return None

        n = await _prompt_int_in_range(
            f"How many cards do you want to lead? (allowed: {allowed_counts_str}): ",
            min(allowed_counts),
            max(allowed_counts),
        )
        if n not in allowed_counts:
            print(
                f"You cannot lead {n} card(s) in this position. "
                f"Allowed counts: {allowed_counts_str}."
            )
            continue

        # Pre-check: legal leads using exactly n cards.
        leads_with_n = [
            act for act in lead_actions if len(act.get("cards", [])) == n
        ]
        if not leads_with_n:
            print(
                f"There are no legal lead actions that use exactly {n} card(s). "
                "Try a different number."
            )
            continue

        _print_hand_with_indices(sorted_hand)
        selected_cards = await _prompt_card_selection(
            sorted_hand,
            required_count=n,
            action_label="lead",
        )

        # Find all actions that match this card set.
        matches = [
            act
            for act in leads_with_n
            if _cards_match(act.get("cards", []), selected_cards)
        ]

        if not matches:
            print(
                "No legal lead action uses exactly those cards. "
                "Please try selecting a different set."
            )
            continue

        if len(matches) == 1:
            chosen = matches[0]
            print(f"Chosen: {_describe_action(chosen)}")
            return chosen

        # Multiple matches: let the user disambiguate.
        print("Multiple legal lead actions match those cards:")
        for idx, act in enumerate(matches):
            print(f"  [{idx}] {_describe_action(act)}")
        print()
        choice_idx = await _prompt_int_in_range(
            f"Choose which variant to play [0..{len(matches)-1}]: ",
            0,
            len(matches) - 1,
        )
        chosen = matches[choice_idx]
        print(f"Chosen: {_describe_action(chosen)}")
        return chosen


async def _handle_leader_observation(
    ws,
    obs: JSONDict,
    legal_actions: List[JSONDict],
) -> None:
    """
    Leader UX:
    - Show state.
    - Menu: Lead cards / Cancel (reprint state).
    - For Lead cards, go through manual selection.
    """
    lead_actions = [a for a in legal_actions if a.get("kind") == "lead"]
    if len(lead_actions) == 0:
        _print_observation(obs)
        print("No legal lead actions were provided by the server.")
        return
    if len(lead_actions) == 1:
        _print_observation(obs)
        chosen = lead_actions[0]
        print("Only one legal lead available. Auto-playing:", _describe_action(chosen))
        action_id = str(chosen.get("id", ""))
        msg = make_action_choice_message(action_id)
        await ws.send(encode_message(msg))
        return

    while True:
        _print_observation(obs)

        print("Choose what you want to do:")
        print("  1) Lead cards")
        print("  2) Cancel (reprint state)")
        print()

        choice = await _prompt_int_in_range(
            "Your choice [1-2]: ",
            1,
            2,
        )

        if choice == 2:
            # Cancel -> just reprint state and restart menu.
            continue

        # choice == 1 -> Lead cards
        chosen = await _choose_lead_action(obs, legal_actions)
        if chosen is None:
            # Something went wrong or user has no valid leads.
            # Reprint and loop.
            print("Could not find a compatible legal lead. Try again.")
            continue

        action_id = str(chosen.get("id", ""))
        msg = make_action_choice_message(action_id)
        await ws.send(encode_message(msg))
        return


# ---------------------------------------------------------------------------
# Defender interaction
# ---------------------------------------------------------------------------


async def _choose_defense_action(
    obs: JSONDict,
    legal_actions: List[JSONDict],
    mode: str,
) -> Optional[JSONDict]:
    """
    Multi-step manual card selection for the defender.

    - For BEAT:
        * Use the length of BEAT actions as required card count.
    - For THROW:
        * Required count = number of led cards, but only if at least one
          THROW action exists with that count.
    - Selection is always matched against legal actions; no local legality
      computation happens on the client.
    """
    raw_hand: List[str] = obs["hand"]
    sorted_hand = _sorted_hand_codes(raw_hand)
    num_led = len(obs.get("current_trick_cards", []))

    if num_led <= 0:
        print("There are no cards to defend against (server state mismatch).")
        return None

    defense_actions = [
        a
        for a in legal_actions
        if a.get("kind") == "defense" and a.get("mode") == mode
    ]
    if not defense_actions:
        print(f"No legal {mode} actions available.")
        return None

    # Determine required selection size based on legal actions.
    lengths = sorted({len(a.get("cards", [])) for a in defense_actions})
    required_count: Optional[int]

    if mode == "BEAT":
        # Typically all BEAT actions have the same length; if not, we pick the
        # first and warn.
        required_count = lengths[0]
        if len(lengths) > 1:
            print(
                "[WARN] Server sent BEAT actions with different card counts; "
                f"using {required_count} as required count."
            )
    else:  # mode == "THROW"
        if num_led not in lengths:
            print(
                "Server provided no legal THROW actions matching the number "
                f"of led cards ({num_led}). You may need to choose BEAT instead."
            )
            return None
        required_count = num_led

    while True:
        _print_hand_with_indices(sorted_hand)
        selected_cards = await _prompt_card_selection(
            sorted_hand,
            required_count=required_count,
            action_label="beat" if mode == "BEAT" else "throw",
        )

        matches = [
            act
            for act in defense_actions
            if _cards_match(act.get("cards", []), selected_cards)
        ]

        if not matches:
            print(
                f"No legal {mode} action uses exactly those cards. "
                "Please try selecting a different set."
            )
            continue

        if len(matches) == 1:
            chosen = matches[0]
            print(f"Chosen: {_describe_action(chosen)}")
            return chosen

        print(f"Multiple legal {mode} actions match those cards:")
        for idx, act in enumerate(matches):
            print(f"  [{idx}] {_describe_action(act)}")
        print()
        choice_idx = await _prompt_int_in_range(
            f"Choose which variant to play [0..{len(matches)-1}]: ",
            0,
            len(matches) - 1,
        )
        chosen = matches[choice_idx]
        print(f"Chosen: {_describe_action(chosen)}")
        return chosen


async def _handle_defender_observation(
    ws,
    obs: JSONDict,
    legal_actions: List[JSONDict],
) -> None:
    """
    Defender UX:
    - Show state and current lead.
    - Menu: BEAT / THROW (no explicit Cancel).
    - For each mode, do manual card selection against filtered legal actions.
    """
    while True:
        _print_observation(obs)

        current_trick = obs.get("current_trick_cards", [])
        if current_trick:
            print("Cards to defend against:", " ".join(current_trick))
        else:
            print("Warning: No cards shown on table, but you're marked as defender.")
        print()

        print("Choose how to defend:")
        print("  1) BEAT  (beat all cards)")
        print("  2) THROW (concede and throw)")
        print()

        choice = await _prompt_int_in_range(
            "Your choice [1-2]: ",
            1,
            2,
        )

        if choice == 1:
            # BEAT
            chosen = await _choose_defense_action(obs, legal_actions, mode="BEAT")
            if chosen is None:
                print(
                    "No compatible BEAT action found for your selection. "
                    "Try again or choose THROW."
                )
                continue
        else:
            # THROW
            chosen = await _choose_defense_action(obs, legal_actions, mode="THROW")
            if chosen is None:
                print(
                    "No compatible THROW action found for your selection. "
                    "Try again or choose BEAT."
                )
                continue

        action_id = str(chosen.get("id", ""))
        msg = make_action_choice_message(action_id)
        await ws.send(encode_message(msg))
        return


# ---------------------------------------------------------------------------
# Fallback generic interaction (if state is weird)
# ---------------------------------------------------------------------------


async def _handle_generic_observation(
    ws,
    obs: JSONDict,
    legal_actions: List[JSONDict],
) -> None:
    """
    Fallback behavior: show all legal actions and let the user pick by index.

    This is used only if the client cannot clearly determine whether the
    current actor is the leader or defender.
    """
    if not legal_actions:
        print("No legal actions available (server error?).")
        return

    _print_observation(obs)
    print("Available actions:")
    for idx, act in enumerate(legal_actions):
        print(f"  [{idx}] {_describe_action(act)}")
    print()

    choice_idx = await _prompt_int_in_range(
        f"Choose action [0..{len(legal_actions) - 1}]: ",
        0,
        len(legal_actions) - 1,
    )
    chosen = legal_actions[choice_idx]
    action_id = str(chosen.get("id", ""))
    msg = make_action_choice_message(action_id)
    await ws.send(encode_message(msg))


# ---------------------------------------------------------------------------
# OBSERVATION dispatcher
# ---------------------------------------------------------------------------


async def _handle_observation(ws, payload: JSONDict) -> None:
    """
    Handle a single OBSERVATION message:
    - Determine whether we are leader or defender for this state.
    - Run the appropriate multi-step UX.
    - Send ACTION_CHOICE back to server.
    """
    obs = payload["observation"]
    legal_actions = payload.get("legal_actions", [])

    if not isinstance(legal_actions, list):
        print("No legal actions available (server error?).")
        return

    if not legal_actions:
        _print_observation(obs)
        print("Waiting for other players to act...")
        return

    seat = obs["seat"]
    leader_idx = obs["leader_idx"]
    defender_idx = obs["defender_idx"]

    if defender_idx is None and seat == leader_idx:
        # Our seat is the leader and no defender is yet set: leader's turn.
        await _handle_leader_observation(ws, obs, legal_actions)
    elif defender_idx is not None and seat == defender_idx:
        # Our seat is the defender.
        await _handle_defender_observation(ws, obs, legal_actions)
    else:
        # Unexpected state; fall back to generic behavior.
        print(
            "Note: You are neither the current leader nor defender according to the "
            "observation. Falling back to basic action list."
        )
        await _handle_generic_observation(ws, obs, legal_actions)


# ---------------------------------------------------------------------------
# Main client loop
# ---------------------------------------------------------------------------


async def run_player_client(
    name: str,
    host: str = "localhost",
    port: int = 8765,
) -> None:
    """
    Connect to a Burkozel WebSocket server as a player and run
    an interactive terminal client.

    Typical usage (from cli.py):

        python -m burkozel_mt.cli player --name Alice
    """
    uri = f"ws://{host}:{port}"
    print(f"Connecting to {uri} as player '{name}'...")

    async with connect(uri) as ws:
        # Send JOIN as first message.
        join_msg = make_join_message(role="player", name=name)
        await ws.send(encode_message(join_msg))

        # Main receive loop.
        async for raw in ws:
            try:
                msg = decode_message(raw)
            except ValueError as exc:
                print(f"[CLIENT] Failed to decode message: {exc}")
                continue

            if msg.type == "HELLO":
                seat = msg.payload.get("seat")
                num_players = msg.payload.get("num_players")
                team_mode = msg.payload.get("team_mode")
                print(
                    f"[HELLO] Joined match as seat {seat} "
                    f"({num_players} players, team_mode={team_mode})"
                )

            elif msg.type == "INFO":
                text = msg.payload.get("text", "")
                print(f"[INFO] {text}")

            elif msg.type == "ERROR":
                text = msg.payload.get("text", "")
                print(f"[ERROR] {text}")

            elif msg.type == "OBSERVATION":
                await _handle_observation(ws, msg.payload)

            elif msg.type == "DEAL_RESULT":
                pts = msg.payload.get("points", [])
                pens = msg.payload.get("penalties", [])
                print("\n=== Deal result ===")
                for i, (p, pe) in enumerate(zip(pts, pens)):
                    print(f"  Seat {i}: {p} points, +{pe} penalty")
                print("===================\n")

            elif msg.type == "MATCH_RESULT":
                final_pen = msg.payload.get("final_penalties", [])
                winners = msg.payload.get("winners", [])
                losers = msg.payload.get("losers", [])
                print("\n=== Match result ===")
                print(
                    "Final penalties: "
                    + ", ".join(
                        f"seat {i}={final_pen[i]}" for i in range(len(final_pen))
                    )
                )
                print(f"Winners: {winners}")
                print(f"Losers : {losers}")
                print("====================\n")
                # After match result, we can exit the loop.
                break

            else:
                # Unknown / unsupported message type.
                print(f"[CLIENT] Ignoring unknown message type: {msg.type}")

    print("Disconnected from server.")


def main() -> None:
    """
    Small convenience entrypoint for manual testing:

        python -m burkozel_mt.clients.player_client
    """
    import argparse

    parser = argparse.ArgumentParser(description="Burkozel player client")
    parser.add_argument("--name", type=str, default="Player", help="Player name")
    parser.add_argument("--host", type=str, default="localhost", help="Server host")
    parser.add_argument("--port", type=int, default=8765, help="Server port")
    args = parser.parse_args()

    asyncio.run(run_player_client(name=args.name, host=args.host, port=args.port))


if __name__ == "__main__":
    main()
