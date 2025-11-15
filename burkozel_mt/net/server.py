from __future__ import annotations

import asyncio
import random
from typing import Dict, List, Optional, Set

from websockets.server import WebSocketServerProtocol, serve

from ..engine.actions import DefenseAction, LeadAction
from ..engine.card import total_points
from ..engine.engine import (
    apply_defense,
    apply_lead,
    deal_initial,
    finalize_deal,
    is_deal_over,
    legal_defenses,
    legal_leads,
)
from ..engine.observation import observe_deal_state
from ..engine.scoring import compute_penalties
from ..engine.state import DealState, MatchState, init_match
from .protocol import (
    decode_message,
    encode_message,
    make_deal_result_message,
    make_error_message,
    make_hello_message,
    make_info_message,
    make_match_result_message,
    make_observation_message,
    serialize_defense_action,
    serialize_lead_action,
    serialize_cards,
)


class GameServer:
    """
    Authoritative Burkozel multiterminal server using WebSockets.

    Responsibilities
    ----------------
    - Accept player/public connections.
    - Maintain a single MatchState and DealState.
    - Drive the turn-by-turn game loop.
    - Send OBSERVATION messages to the active seat with legal actions.
    - Wait for ACTION_CHOICE reply and apply it via the pure engine.
    - Broadcast deal/match summaries to all connected clients.
    """

    def __init__(
        self,
        num_players: int,
        host: str = "localhost",
        port: int = 8765,
        seed: Optional[int] = None,
    ) -> None:
        if num_players not in (2, 3, 4):
            raise ValueError("num_players must be 2, 3, or 4")

        self.num_players = num_players
        self.team_mode = num_players == 4
        self.host = host
        self.port = port
        self.rng = random.Random(seed)

        # Seat → WebSocket
        self._seat_ws: Dict[int, WebSocketServerProtocol] = {}
        # Seat → player name
        self._seat_name: Dict[int, str] = {}
        # Public spectators (no seat)
        self._public_ws: Set[WebSocketServerProtocol] = set()
        # Seat → queue of incoming action IDs
        self._action_queues: Dict[int, asyncio.Queue[str]] = {}

        self.match: Optional[MatchState] = None
        self.deal: Optional[DealState] = None

        self._match_task: Optional[asyncio.Task[None]] = None
        self._match_done = asyncio.Event()

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    def _assign_seat(self) -> Optional[int]:
        """
        Allocate the next free seat index, or None if all are taken.
        """
        for seat in range(self.num_players):
            if seat not in self._seat_ws:
                return seat
        return None

    async def _send_to_seat(self, seat: int, msg) -> None:
        ws = self._seat_ws.get(seat)
        if ws is None:
            return
        await ws.send(encode_message(msg))

    async def _broadcast_to_players(self, msg) -> None:
        data = encode_message(msg)
        for ws in list(self._seat_ws.values()):
            try:
                await ws.send(data)
            except Exception:
                # Ignore failures here; disconnect handling is elsewhere.
                pass

    async def _broadcast_to_public(self, msg) -> None:
        data = encode_message(msg)
        for ws in list(self._public_ws):
            try:
                await ws.send(data)
            except Exception:
                pass

    async def _broadcast_to_all(self, msg) -> None:
        await asyncio.gather(
            self._broadcast_to_players(msg),
            self._broadcast_to_public(msg),
        )

    async def _close_all(self) -> None:
        websockets: List[WebSocketServerProtocol] = list(self._seat_ws.values()) + list(
            self._public_ws
        )
        for ws in websockets:
            try:
                await ws.close()
            except Exception:
                pass

    async def _send_observations(
        self,
        ds: DealState,
        match: MatchState,
        legal_payloads: Optional[Dict[int, List[dict]]] = None,
    ) -> None:
        """
        Send the current observation to every player. Seats not present in
        `legal_payloads` receive an empty list, which clients interpret as
        "wait for others".
        """
        payloads = legal_payloads or {}
        for seat in range(ds.num_players):
            obs = observe_deal_state(ds, match, seat)
            legal = payloads.get(seat, [])
            msg = make_observation_message(obs, legal)
            await self._send_to_seat(seat, msg)

    async def _handle_client(self, websocket: WebSocketServerProtocol) -> None:
        seat: Optional[int] = None
        role: Optional[str] = None

        try:
            # First message must be JOIN.
            raw = await websocket.recv()
            msg = decode_message(raw)
            if msg.type != "JOIN":
                await websocket.send(
                    encode_message(make_error_message("First message must be JOIN"))
                )
                return

            payload = msg.payload
            role = payload.get("role")
            name = payload.get("name") or "Anon"

            if role == "player":
                seat = self._assign_seat()
                if seat is None:
                    await websocket.send(
                        encode_message(
                            make_error_message("All player seats are already taken.")
                        )
                    )
                    return

                self._seat_ws[seat] = websocket
                self._seat_name[seat] = name
                self._action_queues.setdefault(seat, asyncio.Queue())

                # Greet player with seat & mode info.
                await websocket.send(
                    encode_message(
                        make_hello_message(
                            seat=seat,
                            num_players=self.num_players,
                            team_mode=self.team_mode,
                        )
                    )
                )
                await websocket.send(
                    encode_message(
                        make_info_message(
                            f"Welcome, {name}! You are seat {seat} in a "
                            f"{self.num_players}-player Burkozel match."
                        )
                    )
                )

                # Start match loop once all players are connected.
                if len(self._seat_ws) == self.num_players and self._match_task is None:
                    self._match_task = asyncio.create_task(self._run_match())

            elif role == "public":
                self._public_ws.add(websocket)
                await websocket.send(
                    encode_message(
                        make_info_message(
                            "Connected as public spectator. Waiting for match..."
                        )
                    )
                )
            else:
                await websocket.send(
                    encode_message(
                        make_error_message("JOIN.role must be 'player' or 'public'")
                    )
                )
                return

            # Main receive loop: handle ACTION_CHOICE, READY, etc.
            async for raw in websocket:
                try:
                    msg = decode_message(raw)
                except ValueError as exc:
                    await websocket.send(
                        encode_message(make_error_message(f"Bad message: {exc}"))
                    )
                    continue

                if msg.type == "ACTION_CHOICE" and seat is not None:
                    action_id = str(msg.payload.get("action_id", ""))
                    queue = self._action_queues.get(seat)
                    if queue is not None:
                        await queue.put(action_id)
                elif msg.type == "READY":
                    # Optional; no-op for now.
                    pass
                else:
                    # Ignore unknown / irrelevant messages; could be extended.
                    pass

        except Exception:
            # Any unexpected error closes the connection and cancels the match.
            # (For a more robust server, we'd handle this more gracefully.)
            if seat is not None:
                err = make_error_message("Server error; match will terminate.")
                await self._send_to_seat(seat, err)
        finally:
            # Cleanup on disconnect.
            if seat is not None and seat in self._seat_ws:
                del self._seat_ws[seat]
            if websocket in self._public_ws:
                self._public_ws.discard(websocket)

            # If a player disconnects while a match is running, end the match.
            if self._match_task is not None and not self._match_task.done():
                await self._broadcast_to_all(
                    make_error_message("A player disconnected. Match aborted.")
                )
                self._match_task.cancel()
                self._match_done.set()

    # ------------------------------------------------------------------
    # Game loop helpers
    # ------------------------------------------------------------------

    def _ordered_names(self) -> List[str]:
        return [
            self._seat_name.get(seat, f"P{seat + 1}")
            for seat in range(self.num_players)
        ]

    async def _wait_for_action(self, seat: int, valid_ids: List[str]) -> str:
        """
        Wait for the given seat to send an ACTION_CHOICE matching valid_ids.
        """
        valid_set = set(valid_ids)
        queue = self._action_queues[seat]
        ws = self._seat_ws.get(seat)

        while True:
            action_id = await queue.get()
            if action_id in valid_set:
                return action_id
            # Invalid choice: notify and keep waiting.
            if ws is not None:
                await ws.send(
                    encode_message(
                        make_error_message(
                            "Invalid action_id. Please choose one of the provided options."
                        )
                    )
                )

    async def _broadcast_lead_info(self, seat: int, action: LeadAction) -> None:
        name = self._seat_name.get(seat, f"P{seat + 1}")
        cards_str = " ".join(serialize_cards(list(action.cards)))
        text = f"{name} (seat {seat}) leads {cards_str}"
        if action.combo_name:
            text += f" [{action.combo_name}]"
        await self._broadcast_to_all(make_info_message(text))

    async def _broadcast_defense_info(self, seat: int, action: DefenseAction) -> None:
        name = self._seat_name.get(seat, f"P{seat + 1}")
        cards_str = " ".join(serialize_cards(list(action.cards)))
        text = f"{name} (seat {seat}) defends by {action.mode} with {cards_str}"
        await self._broadcast_to_all(make_info_message(text))

    async def _run_single_deal(self, match: MatchState, ds: DealState) -> None:
        """
        Run the full lifecycle of one deal: trick loop + scoring.
        """
        self.deal = ds

        await self._broadcast_to_all(
            make_info_message(
                f"New deal started. Trump suit: {ds.trump_suit}. "
                f"Leader seat: {ds.leader_idx}."
            )
        )

        # Send an initial observation to all seats so everyone can see
        # their starting hands before any action is taken.
        await self._send_observations(ds, match)

        while not is_deal_over(ds):
            # Decide whose turn it is according to engine state.
            if ds.defender_idx is None:
                # Leader's turn to lead.
                seat = ds.leader_idx
                legal = legal_leads(ds, seat)
                if not legal:
                    # This should not happen in a valid state; treat as fatal.
                    await self._broadcast_to_all(
                        make_error_message(
                            f"No legal leads for seat {seat}; aborting deal."
                        )
                    )
                    break

                # Forced combo auto-play: if this seat has a forced combo and
                # there is only one legal action (the forced combo), play it
                # immediately without prompting the user.
                forced_name = None
                if (
                    ds.forced_combo_name_by_seat
                    and seat < len(ds.forced_combo_name_by_seat)
                ):
                    forced_name = ds.forced_combo_name_by_seat[seat]

                if (
                    forced_name
                    and len(legal) == 1
                    and legal[0].combo_name == forced_name
                ):
                    chosen = legal[0]
                    apply_lead(ds, seat, chosen)
                    await self._broadcast_lead_info(seat, chosen)
                    await self._send_observations(ds, match)
                    continue

                action_id_map: Dict[str, LeadAction] = {}
                legal_payload: List[dict] = []

                for idx, act in enumerate(legal):
                    aid = f"L{idx}"
                    action_id_map[aid] = act
                    legal_payload.append(serialize_lead_action(act, aid))

                await self._send_observations(
                    ds,
                    match,
                    legal_payloads={seat: legal_payload},
                )

                choice_id = await self._wait_for_action(
                    seat, list(action_id_map.keys())
                )
                chosen = action_id_map[choice_id]

                apply_lead(ds, seat, chosen)
                await self._broadcast_lead_info(seat, chosen)
                await self._send_observations(ds, match)

            else:
                # Defender's turn.
                seat = ds.defender_idx
                if seat is None:
                    # Should not happen; safety check.
                    await self._broadcast_to_all(
                        make_error_message("Internal error: defender_idx is None.")
                    )
                    break

                # Build a synthetic LeadAction from current_lead_cards for legal_defenses.
                lead_action = LeadAction(
                    cards=tuple(ds.current_lead_cards), combo_name=None
                )
                legal = legal_defenses(ds, seat, lead_action)
                if not legal:
                    await self._broadcast_to_all(
                        make_error_message(
                            f"No legal defenses for seat {seat}; aborting deal."
                        )
                    )
                    break

                action_id_map: Dict[str, DefenseAction] = {}
                legal_payload: List[dict] = []

                for idx, act in enumerate(legal):
                    aid = f"D{idx}"
                    action_id_map[aid] = act
                    legal_payload.append(serialize_defense_action(act, aid))

                await self._send_observations(
                    ds,
                    match,
                    legal_payloads={seat: legal_payload},
                )

                choice_id = await self._wait_for_action(
                    seat, list(action_id_map.keys())
                )
                chosen = action_id_map[choice_id]

                apply_defense(ds, seat, chosen)
                await self._broadcast_defense_info(seat, chosen)
                await self._send_observations(ds, match)

        # Deal is over: compute and broadcast scoring.
        points = [total_points(p.tricks) for p in ds.players]
        trick_counts = [p.trick_count for p in ds.players]
        seat_penalties = compute_penalties(
            points, trick_counts, match.num_players, match.team_mode
        )

        # Update match penalties via engine helper.
        finalize_deal(ds, match)

        await self._broadcast_to_all(make_deal_result_message(points, seat_penalties))

        summary = ", ".join(
            f"seat {i}: {points[i]} pts, +{seat_penalties[i]} pen"
            for i in range(match.num_players)
        )
        await self._broadcast_to_all(make_info_message(f"Deal finished: {summary}"))

    async def _run_match(self) -> None:
        """
        Create a MatchState and run deals until elimination condition is met.
        """
        try:
            names = self._ordered_names()
            self.match = init_match(
                num_players=self.num_players,
                team_mode=self.team_mode,
                names=names,
            )

            await self._broadcast_to_all(
                make_info_message(
                    f"Match starting with players: "
                    + ", ".join(
                        f"{i}:{self._seat_name.get(i, f'P{i + 1}')}"
                        for i in range(self.num_players)
                    )
                )
            )

            while not self.match.match_over():
                ds = deal_initial(self.match, self.rng)
                await self._run_single_deal(self.match, ds)

            # Match over: determine winners/losers from penalties.
            final_penalties = list(self.match.penalties)
            losers = [
                i
                for i, p in enumerate(final_penalties)
                if p >= self.match.target_penalties
            ]
            min_pen = min(final_penalties) if final_penalties else 0
            winners = [i for i, p in enumerate(final_penalties) if p == min_pen]

            await self._broadcast_to_all(
                make_match_result_message(
                    final_penalties=final_penalties,
                    winners=winners,
                    losers=losers,
                )
            )

            await self._broadcast_to_all(
                make_info_message(
                    "Match over. Final penalties: "
                    + ", ".join(
                        f"seat {i}: {final_penalties[i]}"
                        for i in range(self.num_players)
                    )
                )
            )
        finally:
            # Close connections and signal completion (even on error / cancel).
            await self._close_all()
            self._match_done.set()

    # ------------------------------------------------------------------
    # Public entrypoint
    # ------------------------------------------------------------------

    async def run(self) -> None:
        """
        Start the WebSocket server and run until the match is finished
        or aborted (e.g. due to a disconnect).
        """
        async with serve(self._handle_client, self.host, self.port):
            print(f"Server listening on ws://{self.host}:{self.port} for {self.num_players} players...")
            await self._broadcast_to_public(
                make_info_message(
                    f"Burkozel server listening on ws://{self.host}:{self.port} "
                    f"for {self.num_players} players..."
                )
            )
            # Wait until match ends or is aborted.
            await self._match_done.wait()


async def run_server(
    num_players: int,
    host: str = "localhost",
    port: int = 8765,
    seed: Optional[int] = None,
) -> None:
    """
    Convenience function for starting a GameServer instance.

    Intended to be called from the CLI:

        python -m burkozel_mt.cli server --players 2
    """
    server = GameServer(num_players=num_players, host=host, port=port, seed=seed)
    await server.run()
