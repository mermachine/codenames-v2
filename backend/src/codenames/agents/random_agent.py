"""Random agent for testing."""

import random
from dataclasses import dataclass

from .protocol import Turn
from ..game import CodenamesRole, SpymasterAction, GuesserAction


@dataclass
class RandomAgent:
    """An agent that makes random valid moves."""

    name: str = "RandomBot"

    # Some silly clue words for the random spymaster
    _clue_words: list[str] = None

    def __post_init__(self):
        self._clue_words = [
            "THING", "STUFF", "RANDOM", "GUESS", "MAYBE",
            "SOMETHING", "ANYTHING", "PROBABLY", "POSSIBLY", "PERHAPS",
        ]

    async def get_action(
        self,
        visible_state: dict,
        transcript: list[Turn],
        role: CodenamesRole,
        last_error: str | None = None,
    ) -> SpymasterAction | GuesserAction:
        """Make a random move."""
        if role.is_spymaster:
            clue = random.choice(self._clue_words)
            count = random.randint(1, 3)
            return SpymasterAction(clue=clue, count=count)
        else:
            # Pick a random unrevealed word
            words = visible_state["words"]
            revealed = set(visible_state.get("revealed", {}).keys())
            unrevealed = [w for w in words if w not in revealed]

            if unrevealed and random.random() > 0.2:  # 80% guess, 20% pass
                return GuesserAction(guess=random.choice(unrevealed))
            else:
                return GuesserAction(guess="PASS")

    async def receive_admin_message(self, message: str) -> None:
        """Ignore admin messages."""
        pass
