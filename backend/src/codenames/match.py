"""Match orchestrator - runs a single game instance."""

import asyncio
import signal
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Awaitable
from uuid import uuid4

from .game import (
    CodenamesGame,
    CodenamesState,
    CodenamesRole,
    Team,
    Phase,
    SpymasterAction,
    GuesserAction,
)
from .agents import Agent, Turn


@dataclass
class MatchResult:
    """Result of a completed or interrupted match."""

    match_id: str
    winner: Team | None
    transcript: list[Turn]
    agents: dict[str, str]  # role string -> agent name
    final_state: CodenamesState
    started_at: datetime
    ended_at: datetime
    interrupted: bool = False  # True if match was killed/errored
    error: str | None = None  # Error message if any
    clue_violations: list[dict] = field(default_factory=list)  # anti-cheat logs


@dataclass
class Match:
    """Orchestrates a single game between agents."""

    game: CodenamesGame
    agents: dict[str, Agent]  # role string -> agent
    match_id: str = field(default_factory=lambda: str(uuid4()))

    # Callbacks for live updates
    on_turn: Callable[[Turn, CodenamesState], Awaitable[None]] | None = None
    on_state_change: Callable[[CodenamesState], Awaitable[None]] | None = None

    # Pause/debug support
    paused: bool = False
    pause_event: asyncio.Event = field(default_factory=asyncio.Event)

    # Retry config
    max_retries: int = 3

    def __post_init__(self):
        self.pause_event.set()  # Start unpaused

    async def run(self) -> MatchResult:
        """Run the match to completion (or until interrupted)."""
        started_at = datetime.now()
        state = self.game.initial_state()
        transcript: list[Turn] = []
        interrupted = False
        error_msg = None

        # Track current state for interrupt handling
        self._current_state = state
        self._transcript = transcript
        self._started_at = started_at

        if self.on_state_change:
            await self.on_state_change(state)

        try:
            while not self.game.is_terminal(state):
                # Wait if paused
                await self.pause_event.wait()

                role = self._current_role(state)
                agent = self.agents[str(role)]

                visible = self.game.visible_state(state, role)

                # Get action with retries
                action = await self._get_action_with_retry(
                    agent, visible, transcript, role, state
                )

                # Apply action
                state = self.game.apply_action(state, action)
                self._current_state = state  # Update for interrupt handler

                # Record turn
                turn = Turn(
                    role=role,
                    content=str(action),
                    thinking=getattr(agent, "thinking_log", [None])[-1]
                    if hasattr(agent, "thinking_log") and agent.thinking_log
                    else None,
                    targets=getattr(action, "targets", None),
                )
                transcript.append(turn)

                # Callbacks
                if self.on_turn:
                    await self.on_turn(turn, state)
                if self.on_state_change:
                    await self.on_state_change(state)

        except asyncio.CancelledError:
            interrupted = True
            error_msg = "Match cancelled"
        except KeyboardInterrupt:
            interrupted = True
            error_msg = "Keyboard interrupt"
        except Exception as e:
            interrupted = True
            error_msg = f"{type(e).__name__}: {e}"

        return MatchResult(
            match_id=self.match_id,
            winner=self.game.winner(state) if not interrupted else None,
            transcript=transcript,
            agents={str(role): getattr(agent, "name", str(agent)) for role, agent in self.agents.items()},
            final_state=state,
            started_at=started_at,
            ended_at=datetime.now(),
            interrupted=interrupted,
            error=error_msg,
            clue_violations=getattr(self.game, "_clue_violations", []),
        )

    def get_partial_result(self) -> MatchResult:
        """Get a partial result from an in-progress or interrupted match."""
        return MatchResult(
            match_id=self.match_id,
            winner=None,
            transcript=getattr(self, "_transcript", []),
            agents={str(role): getattr(agent, "name", str(agent)) for role, agent in self.agents.items()},
            final_state=getattr(self, "_current_state", self.game.initial_state()),
            started_at=getattr(self, "_started_at", datetime.now()),
            ended_at=datetime.now(),
            interrupted=True,
            error="Partial result requested",
        )

    async def _get_action_with_retry(
        self,
        agent: Agent,
        visible: dict,
        transcript: list[Turn],
        role: CodenamesRole,
        state: CodenamesState,
    ) -> SpymasterAction | GuesserAction:
        """Get action from agent, with retries for invalid moves."""
        last_error = None

        for attempt in range(self.max_retries):
            try:
                action = await agent.get_action(visible, transcript, role, last_error)

                # Validate action
                if self._is_valid_action(action, state, role):
                    return action

                last_error = self._explain_invalid_action(action, state)

            except Exception as e:
                last_error = str(e)

        # All retries exhausted - raise to end the game
        raise RuntimeError(
            f"Agent {getattr(agent, 'name', 'unknown')} failed after {self.max_retries} attempts. "
            f"Last error: {last_error}"
        )

    def _is_valid_action(
        self,
        action: SpymasterAction | GuesserAction,
        state: CodenamesState,
        role: CodenamesRole,
    ) -> bool:
        """Check if an action is valid."""
        if isinstance(action, SpymasterAction):
            # Basic clue validation
            if not action.clue or not action.clue.isalpha():
                return False
            if action.count < 0 or action.count > 9:
                return False
            # Clue can't be a word on the board
            if action.clue.upper() in [w.upper() for w in state.words]:
                return False
            # Strict anti-cheat: reject morphological variants
            if getattr(self.game, "clue_rules", "off") == "strict":
                unrevealed = [w for w in state.words if w not in state.revealed]
                violations = self.game._check_clue_violations(action.clue, unrevealed)
                if violations:
                    return False
            return True

        else:  # GuesserAction
            if action.guess == "PASS":
                return True
            return action.guess.upper() in [
                w.upper() for w in state.words if w not in state.revealed
            ]

    def _explain_invalid_action(
        self,
        action: SpymasterAction | GuesserAction,
        state: CodenamesState,
    ) -> str:
        """Produce a human-readable reason why an action was rejected.

        Feeding a vague "Invalid action: X" back to the model often leads
        to small-model loops where the guesser repeats the same bad guess.
        Distinguish the common cases so the model has something to correct.
        """
        if isinstance(action, GuesserAction) and action.guess != "PASS":
            guess = action.guess.upper()
            revealed_upper = {w.upper() for w in state.revealed}
            board_upper = {w.upper() for w in state.words}
            if guess in revealed_upper:
                return (
                    f"'{action.guess}' has already been revealed this game. "
                    f"You must pick a different, still-unrevealed word from the board "
                    f"(or PASS)."
                )
            if guess not in board_upper:
                return (
                    f"'{action.guess}' is not on the board. Your guess must be one of "
                    f"the 25 board words shown above (or PASS)."
                )
            return f"Invalid guess: {action}"

        if isinstance(action, SpymasterAction):
            if not action.clue or not action.clue.isalpha():
                return (
                    f"Invalid clue '{action.clue}': must be a single alphabetic word "
                    f"(no digits, spaces, hyphens, or punctuation)."
                )
            if action.clue.upper() in [w.upper() for w in state.words]:
                return (
                    f"Clue '{action.clue}' is a word on the board. Pick a clue that "
                    f"is not itself one of the 25 board words."
                )
            if action.count < 0 or action.count > 9:
                return f"Invalid clue count {action.count}: must be between 0 and 9."
            if getattr(self.game, "clue_rules", "off") == "strict":
                return (
                    f"Clue '{action.clue}' is too morphologically close to a board "
                    f"word (shared stem or substring). Pick a distinct word."
                )

        return f"Invalid action: {action}"

    def _current_role(self, state: CodenamesState) -> CodenamesRole:
        """Get the role that should act next."""
        if state.phase == Phase.SPYMASTER:
            return CodenamesRole(state.current_team, is_spymaster=True)
        else:
            return CodenamesRole(state.current_team, is_spymaster=False)

    async def pause(self, admin_message: str, target_role: str | None = None) -> None:
        """Pause the match and optionally send a message to agents."""
        self.paused = True
        self.pause_event.clear()

        if target_role:
            agent = self.agents.get(target_role)
            if agent:
                await agent.receive_admin_message(admin_message)
        else:
            for agent in self.agents.values():
                await agent.receive_admin_message(admin_message)

    def resume(self) -> None:
        """Resume a paused match."""
        self.paused = False
        self.pause_event.set()
