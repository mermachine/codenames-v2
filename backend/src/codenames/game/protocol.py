"""Game protocol - the game-agnostic interface that specific games implement."""

from typing import Protocol, Any, TypeVar

GameState = TypeVar("GameState")
Action = TypeVar("Action")
Role = TypeVar("Role")


class Game(Protocol[GameState, Action, Role]):
    """Protocol defining the interface for any game implementation."""

    def initial_state(self) -> GameState:
        """Create and return the initial game state."""
        ...

    def valid_actions(self, state: GameState, role: Role) -> list[Action]:
        """Return list of valid actions for the given role in current state."""
        ...

    def apply_action(self, state: GameState, action: Action) -> GameState:
        """Apply an action and return the new game state."""
        ...

    def is_terminal(self, state: GameState) -> bool:
        """Check if the game has ended."""
        ...

    def winner(self, state: GameState) -> Any | None:
        """Return the winner if game is terminal, None otherwise."""
        ...

    def visible_state(self, state: GameState, role: Role) -> dict:
        """Return the state visible to a specific role.

        For Codenames: spymasters see the key, guessers just see the board.
        """
        ...
