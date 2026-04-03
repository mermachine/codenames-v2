"""Agent protocol - the player interface."""

from dataclasses import dataclass
from typing import Protocol, Any

from ..game import CodenamesRole, SpymasterAction, GuesserAction


@dataclass
class Turn:
    """A single turn in the game transcript."""

    role: CodenamesRole
    content: str
    thinking: str | None = None  # Private reasoning (for spymasters)
    targets: list[str] | None = None  # Spymaster's intended target words


class Agent(Protocol):
    """Protocol for game-playing agents."""

    async def get_action(
        self,
        visible_state: dict,
        transcript: list[Turn],
        role: CodenamesRole,
        last_error: str | None = None,
    ) -> SpymasterAction | GuesserAction:
        """Get the agent's next action given the game state."""
        ...

    async def receive_admin_message(self, message: str) -> None:
        """Receive a message from the admin (for pause/debug mode)."""
        ...
