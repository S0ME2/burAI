from __future__ import annotations

from typing import List


def _base_penalty_for_points(points: int, tricks: int) -> int:
    """
    Base penalty for a single seat/team given raw card points & trick count.

    Rules (2p / 4p team base, reused for 3p FFA):
    - 0 points:
        - 6 penalty
        - BUT if at least 1 trick: 4 instead of 6
    - 1–40 points: 4 penalty
    - 41–59 points: 2 penalty
    - 60+ points: 0 penalty
    """
    if points <= 0:
        # Zero or negative (negative shouldn't happen, but be safe).
        return 4 if tricks >= 1 else 6
    if points <= 40:
        return 4
    if points <= 59:
        return 2
    # 60+ points
    return 0


def _apply_best_zero_penalty(points: List[int], penalties: List[int]) -> None:
    """
    Enforce the rule:

        "Best (most card points): 0 penalty."

    Applies in:
    - 2-player (per seat)
    - 4-player team mode (per team)
    - 3-player FFA (per seat, best gets 0)

    All seats/teams that tie for the maximum points get 0 penalty.
    """
    if not points:
        return
    max_pts = max(points)
    for i, pts in enumerate(points):
        if pts == max_pts:
            penalties[i] = 0


def compute_penalties(
    points: List[int],
    trick_counts: List[int],
    num_players: int,
    team_mode: bool,
) -> List[int]:
    """
    Compute penalty points **per seat** for a completed deal.

    Parameters
    ----------
    points:
        Card points per seat. Length must equal num_players.
    trick_counts:
        Number of tricks taken per seat. Length must equal num_players.
    num_players:
        2, 3, or 4.
    team_mode:
        - False for FFA (2p/3p).
        - True for 4-player 2v2 teams (seats 0&2 vs 1&3).

    Returns
    -------
    List[int]
        Penalty points per seat for this deal.

    Rules
    -----
    - For **2 players**:
        Use the base brackets per seat, then ensure:
            the seat(s) with the highest card points get 0 penalty.

    - For **4 players in team_mode (2v2)**:
        First aggregate per team:
            Team 0: seats 0 & 2
            Team 1: seats 1 & 3
        Apply base brackets per team (points & tricks are summed),
        enforce "best team gets 0 penalty", then map back to seats.

    - For **3 players (FFA)**:
        Reuse the same base brackets per seat, then enforce that
        the seat(s) with the highest card points get 0 penalty.
    """
    if len(points) != num_players or len(trick_counts) != num_players:
        raise ValueError("points and trick_counts must match num_players in length")

    if num_players not in (2, 3, 4):
        raise ValueError(f"Unsupported number of players: {num_players}")

    # 4-player 2v2 team mode: aggregate, score by team, then fan out.
    if team_mode and num_players == 4:
        # Team indexing: 0 -> seats (0, 2), 1 -> seats (1, 3)
        team_points = [
            points[0] + points[2],
            points[1] + points[3],
        ]
        team_tricks = [
            trick_counts[0] + trick_counts[2],
            trick_counts[1] + trick_counts[3],
        ]

        team_penalties = [
            _base_penalty_for_points(team_points[i], team_tricks[i]) for i in range(2)
        ]
        _apply_best_zero_penalty(team_points, team_penalties)

        # Map back to seats: both seats in a team get the same penalty.
        seat_penalties = [0] * 4
        seat_penalties[0] = team_penalties[0]
        seat_penalties[2] = team_penalties[0]
        seat_penalties[1] = team_penalties[1]
        seat_penalties[3] = team_penalties[1]
        return seat_penalties

    # 2-player or 3-player FFA: score per seat directly.
    seat_penalties = [
        _base_penalty_for_points(points[i], trick_counts[i]) for i in range(num_players)
    ]
    _apply_best_zero_penalty(points, seat_penalties)
    return seat_penalties
