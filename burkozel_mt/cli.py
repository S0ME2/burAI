from __future__ import annotations

import argparse
import asyncio

from .net.server import run_server
from .clients.player_client import run_player_client
from .clients.public_client import run_public_client


def _run_server_cmd(args: argparse.Namespace) -> None:
    asyncio.run(
        run_server(
            num_players=args.players,
            host=args.host,
            port=args.port,
            seed=args.seed,
        )
    )


def _run_player_cmd(args: argparse.Namespace) -> None:
    asyncio.run(
        run_player_client(
            name=args.name,
            host=args.host,
            port=args.port,
        )
    )


def _run_public_cmd(args: argparse.Namespace) -> None:
    asyncio.run(
        run_public_client(
            host=args.host,
            port=args.port,
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="burkozel_mt",
        description="Burkozel multiterminal WebSocket server and clients",
    )

    subparsers = parser.add_subparsers(
        dest="command",
        title="commands",
        metavar="COMMAND",
        required=True,
    )

    # Server command
    p_server = subparsers.add_parser(
        "server",
        help="Run the Burkozel WebSocket game server",
    )
    p_server.add_argument(
        "--players",
        type=int,
        choices=(2, 3, 4),
        required=True,
        help="Number of players (2, 3, or 4)",
    )
    p_server.add_argument(
        "--host",
        type=str,
        default="localhost",
        help="Host interface to bind (default: localhost)",
    )
    p_server.add_argument(
        "--port",
        type=int,
        default=8765,
        help="TCP port to listen on (default: 8765)",
    )
    p_server.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Optional RNG seed for reproducible shuffles",
    )
    p_server.set_defaults(func=_run_server_cmd)

    # Player client command
    p_player = subparsers.add_parser(
        "player",
        help="Run a terminal player client",
    )
    p_player.add_argument(
        "--name",
        type=str,
        default="Player",
        help="Player name (default: Player)",
    )
    p_player.add_argument(
        "--host",
        type=str,
        default="localhost",
        help="Server host (default: localhost)",
    )
    p_player.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Server port (default: 8765)",
    )
    p_player.set_defaults(func=_run_player_cmd)

    # Public spectator client command
    p_public = subparsers.add_parser(
        "public",
        help="Run a terminal public/spectator client",
    )
    p_public.add_argument(
        "--host",
        type=str,
        default="localhost",
        help="Server host (default: localhost)",
    )
    p_public.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Server port (default: 8765)",
    )
    p_public.set_defaults(func=_run_public_cmd)

    return parser


def main(argv: list[str] | None = None) -> None:
    """
    CLI entrypoint.

    Examples
    --------
    Run server:

        python -m burkozel_mt.cli server --players 2

    Run a player client:

        python -m burkozel_mt.cli player --name P1

    Run a public spectator:

        python -m burkozel_mt.cli public
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    func = getattr(args, "func", None)
    if func is None:
        parser.print_help()
        return
    func(args)


if __name__ == "__main__":
    main()
