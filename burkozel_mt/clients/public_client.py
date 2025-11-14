from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from websockets.client import connect

from ..net.protocol import decode_message, encode_message, make_join_message

JSONDict = Dict[str, Any]


def _print_info(text: str) -> None:
    print(f"[TABLE] {text}")


def _print_deal_result(payload: JSONDict) -> None:
    points: List[int] = payload.get("points", [])
    penalties: List[int] = payload.get("penalties", [])

    print("\n=========== DEAL SUMMARY (PUBLIC VIEW) ===========")
    for i, (p, pe) in enumerate(zip(points, penalties)):
        print(f"  Seat {i}: {p} card points, +{pe} penalty")
    print("==================================================\n")


def _print_match_result(payload: JSONDict) -> None:
    final_penalties: List[int] = payload.get("final_penalties", [])
    winners: List[int] = payload.get("winners", [])
    losers: List[int] = payload.get("losers", [])

    print("\n=========== MATCH SUMMARY (PUBLIC VIEW) ==========")
    if final_penalties:
        print(
            "Final penalties: "
            + ", ".join(
                f"seat {i}={final_penalties[i]}" for i in range(len(final_penalties))
            )
        )
    else:
        print("Final penalties: (none)")

    print(f"Winners: {winners if winners else '[]'}")
    print(f"Losers : {losers if losers else '[]'}")
    print("==================================================\n")


async def run_public_client(
    host: str = "localhost",
    port: int = 8765,
) -> None:
    """
    Connect to a Burkozel WebSocket server as a *public spectator*.

    This client does not send actions; it only prints:
    - INFO messages (table narration, plays, etc.)
    - ERROR messages (if match is aborted)
    - DEAL_RESULT summaries
    - MATCH_RESULT final outcome

    Typical usage (from cli.py):

        python -m burkozel_mt.cli public
    """
    uri = f"ws://{host}:{port}"
    print(f"Connecting to {uri} as PUBLIC spectator...")

    async with connect(uri) as ws:
        # Send JOIN as first message.
        join_msg = make_join_message(role="public", name="Spectator")
        await ws.send(encode_message(join_msg))

        async for raw in ws:
            try:
                msg = decode_message(raw)
            except ValueError as exc:
                print(f"[PUBLIC] Failed to decode message: {exc}")
                continue

            if msg.type == "INFO":
                text = msg.payload.get("text", "")
                _print_info(text)

            elif msg.type == "ERROR":
                text = msg.payload.get("text", "")
                print(f"[PUBLIC ERROR] {text}")

            elif msg.type == "DEAL_RESULT":
                _print_deal_result(msg.payload)

            elif msg.type == "MATCH_RESULT":
                _print_match_result(msg.payload)
                # After match result we can safely exit.
                break

            # Public client currently ignores HELLO/OBSERVATION/etc.,
            # since those are player-focused.

    print("Public client disconnected from server.")


def main() -> None:
    """
    Convenience entrypoint for manual testing:

        python -m burkozel_mt.clients.public_client
    """
    import argparse

    parser = argparse.ArgumentParser(description="Burkozel public spectator client")
    parser.add_argument("--host", type=str, default="localhost", help="Server host")
    parser.add_argument("--port", type=int, default=8765, help="Server port")
    args = parser.parse_args()

    asyncio.run(run_public_client(host=args.host, port=args.port))


if __name__ == "__main__":
    main()
