from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional

import json

# We keep this module "dumb" about game rules: it only knows how to
# serialize/deserialize objects that higher layers pass in.
from ..engine.card import Card, format_card
from ..engine.observation import Observation
from ..engine.actions import LeadAction, DefenseAction


JSONDict = Dict[str, Any]

MessageType = Literal[
    "HELLO",
    "OBSERVATION",
    "INFO",
    "ERROR",
    "DEAL_RESULT",
    "MATCH_RESULT",
    "JOIN",
    "ACTION_CHOICE",
    "READY",
]


@dataclass
class Message:
    """
    Simple JSON message envelope used over WebSockets.

    Attributes
    ----------
    type:
        Message type string. See MessageType for the canonical set.
    payload:
        JSON-serializable dictionary containing message-specific data.
    """

    type: MessageType
    payload: JSONDict


# ---------------------------------------------------------------------------
# Low-level JSON encoding/decoding
# ---------------------------------------------------------------------------


def encode_message(msg: Message) -> str:
    """
    Encode a Message into a JSON string suitable for WebSocket transport.
    """
    return json.dumps({"type": msg.type, "payload": msg.payload}, separators=(",", ":"))


def decode_message(raw: str) -> Message:
    """
    Decode a JSON string into a Message.

    Raises
    ------
    ValueError
        If the JSON structure does not match the expected envelope.
    """
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON message: {exc}") from exc

    if not isinstance(obj, dict):
        raise ValueError("Decoded message must be a JSON object")

    mtype = obj.get("type")
    payload = obj.get("payload", {})

    if not isinstance(mtype, str):
        raise ValueError("Message.type must be a string")
    if not isinstance(payload, dict):
        raise ValueError("Message.payload must be a JSON object")

    # We accept any string here at runtime; type-checkers see MessageType.
    return Message(type=mtype, payload=payload)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Card / Observation / Action serialization helpers
# ---------------------------------------------------------------------------


def serialize_card(card: Card) -> str:
    """
    Convert a Card into a compact string code, e.g. 'AS', 'TH', '9D'.
    """
    return format_card(card)


def serialize_cards(cards: List[Card]) -> List[str]:
    """
    Convert a list of Card objects into a list of card-code strings.
    """
    return [serialize_card(c) for c in cards]


def serialize_observation(obs: Observation) -> JSONDict:
    """
    Serialize an Observation into a JSON-ready dict.

    This intentionally hides all opponent hands and hidden-card identities,
    relying only on what Observation exposes.
    """
    return {
        "seat": obs.seat,
        "num_players": obs.num_players,
        "team_mode": obs.team_mode,
        "hand": serialize_cards(obs.hand),
        "own_tricks": serialize_cards(obs.own_tricks),
        "own_trick_count": obs.own_trick_count,
        "trump_suit": obs.trump_suit,
        "face_up_trump": serialize_card(obs.face_up_trump)
        if obs.face_up_trump
        else None,
        "hidden_trump_revealed": obs.hidden_trump_revealed,
        "current_trick_cards": serialize_cards(obs.current_trick_cards),
        "leader_idx": obs.leader_idx,
        "defender_idx": obs.defender_idx,
        "stock_size": obs.stock_size,
        "penalties": list(obs.penalties),
        "deal_finished": obs.deal_finished,
    }


def serialize_lead_action(action: LeadAction, action_id: str) -> JSONDict:
    """
    Serialize a LeadAction into a JSON-ready dict with a stable ID.

    The server is responsible for ensuring that `action_id` is unique within
    the current decision step for the acting player.
    """
    return {
        "id": action_id,
        "kind": "lead",
        "cards": serialize_cards(list(action.cards)),
        "combo_name": action.combo_name,
    }


def serialize_defense_action(action: DefenseAction, action_id: str) -> JSONDict:
    """
    Serialize a DefenseAction into a JSON-ready dict with a stable ID.
    """
    return {
        "id": action_id,
        "kind": "defense",
        "mode": action.mode,
        "cards": serialize_cards(list(action.cards)),
    }


# ---------------------------------------------------------------------------
# High-level message constructors
# ---------------------------------------------------------------------------


def make_hello_message(
    seat: int,
    num_players: int,
    team_mode: bool,
) -> Message:
    """
    Server → Client: initial greeting with seat and match layout.

    Payload
    -------
    {
      "seat": int,
      "num_players": int,
      "team_mode": bool
    }
    """
    return Message(
        type="HELLO",
        payload={
            "seat": seat,
            "num_players": num_players,
            "team_mode": team_mode,
        },
    )


def make_info_message(text: str) -> Message:
    """
    Server → Client: informational text.
    """
    return Message(type="INFO", payload={"text": text})


def make_error_message(text: str) -> Message:
    """
    Server → Client: error text, typically for invalid user actions.
    """
    return Message(type="ERROR", payload={"text": text})


def make_observation_message(
    obs: Observation,
    legal_actions: List[JSONDict],
) -> Message:
    """
    Server → Client: send current observation and legal actions for the acting player.

    Payload
    -------
    {
      "observation": { ...serialized Observation... },
      "legal_actions": [
        { "id": str, "kind": "lead" | "defense", ... },
        ...
      ]
    }
    """
    return Message(
        type="OBSERVATION",
        payload={
            "observation": serialize_observation(obs),
            "legal_actions": legal_actions,
        },
    )


def make_deal_result_message(
    points: List[int],
    penalties: List[int],
) -> Message:
    """
    Server → Client: summary of a completed deal.

    Payload
    -------
    {
      "points": [int, ...],      # card points per seat
      "penalties": [int, ...]    # penalties added this deal per seat
    }
    """
    return Message(
        type="DEAL_RESULT",
        payload={
            "points": list(points),
            "penalties": list(penalties),
        },
    )


def make_match_result_message(
    final_penalties: List[int],
    winners: List[int],
    losers: List[int],
) -> Message:
    """
    Server → Client: summary of the final match outcome.

    Payload
    -------
    {
      "final_penalties": [int, ...],  # accumulated penalties per seat
      "winners": [seat_idx, ...],
      "losers": [seat_idx, ...]
    }
    """
    return Message(
        type="MATCH_RESULT",
        payload={
            "final_penalties": list(final_penalties),
            "winners": list(winners),
            "losers": list(losers),
        },
    )


# ---------------------------------------------------------------------------
# Client-side helpers (for completeness)
# ---------------------------------------------------------------------------


def make_join_message(role: Literal["player", "public"], name: str) -> Message:
    """
    Client → Server: request to join as a player or public spectator.

    Payload
    -------
    {
      "role": "player" | "public",
      "name": str
    }
    """
    return Message(
        type="JOIN",
        payload={"role": role, "name": name},
    )


def make_action_choice_message(action_id: str) -> Message:
    """
    Client → Server: choose one of the legal actions offered in an OBSERVATION.

    Payload
    -------
    {
      "action_id": str
    }
    """
    return Message(type="ACTION_CHOICE", payload={"action_id": action_id})


def make_ready_message() -> Message:
    """
    Client → Server: optional handshake / "ready" signal.

    Payload is empty; the server may ignore this or use it for future
    flow control.
    """
    return Message(type="READY", payload={})
