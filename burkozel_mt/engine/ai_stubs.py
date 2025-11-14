from __future__ import annotations

import random
from typing import List

from .actions import LeadAction, DefenseAction
from .observation import Observation


class RandomAIController:
    """
    Extremely simple AI stub for Burkozel.

    Purpose
    -------
    - Provide a minimal, deterministic interface for the server/engine to call.
    - Make it easy to later plug in stronger policies (search, heuristics, etc.).
    - Keep all decision logic outside of networking/UI layers.

    Behavior
    --------
    - `choose_lead`: uniformly samples one legal LeadAction.
    - `choose_defense`: uniformly samples one legal DefenseAction.

    If the list of legal actions is empty, the methods raise ValueError.
    """

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()

    def choose_lead(
        self,
        obs: Observation,
        legal: List[LeadAction],
    ) -> LeadAction:
        """
        Pick a lead action uniformly at random from the provided list.

        Parameters
        ----------
        obs:
            Observation for the seat. Currently unused by this stub, but kept
            in the signature to make future upgrades easier.
        legal:
            Non-empty list of legal LeadAction objects.

        Returns
        -------
        LeadAction
            The chosen lead.

        Raises
        ------
        ValueError
            If `legal` is empty.
        """
        if not legal:
            raise ValueError(
                "RandomAIController.choose_lead: no legal actions provided"
            )
        return self._rng.choice(legal)

    def choose_defense(
        self,
        obs: Observation,
        legal: List[DefenseAction],
    ) -> DefenseAction:
        """
        Pick a defense action uniformly at random from the provided list.

        Parameters
        ----------
        obs:
            Observation for the seat. Currently unused in this stub.
        legal:
            Non-empty list of legal DefenseAction objects.

        Returns
        -------
        DefenseAction
            The chosen defense.

        Raises
        ------
        ValueError
            If `legal` is empty.
        """
        if not legal:
            raise ValueError(
                "RandomAIController.choose_defense: no legal actions provided"
            )
        return self._rng.choice(legal)
