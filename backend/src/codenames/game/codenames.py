"""Codenames game implementation."""

import random
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Literal, Self

from .words import DEFAULT_WORDS, get_word_list

# Clue validation modes:
#   "strict"  — reject invalid clues (triggers retry)
#   "monitor" — allow but log violations
#   "off"     — no checking
ClueRuleMode = Literal["strict", "monitor", "off"]


class Team(Enum):
    RED = auto()
    BLUE = auto()


class CardType(Enum):
    RED = auto()
    BLUE = auto()
    NEUTRAL = auto()
    ASSASSIN = auto()


class Phase(Enum):
    SPYMASTER = auto()  # Spymaster giving clue
    GUESSER = auto()  # Guesser making guesses


@dataclass
class CodenamesRole:
    """A player's role in the game."""

    team: Team
    is_spymaster: bool

    def __str__(self) -> str:
        role = "SPY" if self.is_spymaster else "GUESS"
        return f"{self.team.name}_{role}"

    @classmethod
    def red_spymaster(cls) -> Self:
        return cls(Team.RED, is_spymaster=True)

    @classmethod
    def red_guesser(cls) -> Self:
        return cls(Team.RED, is_spymaster=False)

    @classmethod
    def blue_spymaster(cls) -> Self:
        return cls(Team.BLUE, is_spymaster=True)

    @classmethod
    def blue_guesser(cls) -> Self:
        return cls(Team.BLUE, is_spymaster=False)


@dataclass
class SpymasterAction:
    """A clue from a spymaster."""

    clue: str
    count: int
    targets: list[str] | None = None  # intended board words (not shown to guesser)

    def __str__(self) -> str:
        # targets deliberately excluded — guesser only sees "CLUE, N"
        return f"{self.clue}, {self.count}"


@dataclass
class GuesserAction:
    """A guess from a guesser."""

    guess: str  # Word on the board, or "PASS"

    def __str__(self) -> str:
        return self.guess


@dataclass
class CodenamesState:
    """The complete state of a Codenames game."""

    words: list[str]
    assignments: dict[str, CardType]  # word -> card type (the key)
    revealed: dict[str, CardType]  # word -> revealed type
    current_team: Team
    phase: Phase
    current_clue: SpymasterAction | None = None
    guesses_remaining: int = 0
    starting_team: Team = field(default=Team.RED)
    consecutive_passes: int = 0  # Track passes in a row for stalemate detection
    total_passes: int = 0  # Track total passes for pass rate calculation
    total_guess_turns: int = 0  # Track total guesser turns for pass rate

    def remaining_for_team(self, team: Team) -> int:
        """Count unrevealed cards for a team."""
        target = CardType.RED if team == Team.RED else CardType.BLUE
        return sum(
            1
            for word, card_type in self.assignments.items()
            if card_type == target and word not in self.revealed
        )


class CodenamesGame:
    """Codenames game rules engine."""

    # Max consecutive passes before stalemate (each team passing = 2 per round)
    MAX_CONSECUTIVE_PASSES = 10  # 5 full rounds of mutual cowardice
    MAX_PASS_RATE = 0.5  # If you pass more than 70% of your turns, stalemate
    MIN_TURNS_FOR_RATE = 5  # Don't check pass rate until this many guesser turns

    def __init__(
        self,
        word_list: list[str] | None = None,
        theme: str = "default",
        clue_rules: ClueRuleMode = "monitor",
    ):
        self.word_list = word_list or get_word_list(theme)
        self.clue_rules = clue_rules
        self._clue_violations: list[dict] = []

    def initial_state(self) -> CodenamesState:
        """Generate a new game board."""
        words = random.sample(self.word_list, 25)

        # Standard distribution: 9-8-7-1 (starting team gets 9)
        starting_team = random.choice([Team.RED, Team.BLUE])
        other_team = Team.BLUE if starting_team == Team.RED else Team.RED

        card_types = (
            [CardType.RED if starting_team == Team.RED else CardType.BLUE] * 9
            + [CardType.BLUE if starting_team == Team.RED else CardType.RED] * 8
            + [CardType.NEUTRAL] * 7
            + [CardType.ASSASSIN]
        )
        random.shuffle(card_types)

        return CodenamesState(
            words=words,
            assignments=dict(zip(words, card_types)),
            revealed={},
            current_team=starting_team,
            phase=Phase.SPYMASTER,
            starting_team=starting_team,
        )

    def valid_actions(
        self, state: CodenamesState, role: CodenamesRole
    ) -> list[SpymasterAction | GuesserAction]:
        """Return valid actions for the role."""
        # Wrong team
        if role.team != state.current_team:
            return []

        if state.phase == Phase.SPYMASTER:
            if not role.is_spymaster:
                return []
            # Spymaster can give any clue - validation happens at parse time
            # Return empty list to indicate "any valid clue is acceptable"
            return []  # Special case: open-ended

        else:  # GUESSER phase
            if role.is_spymaster:
                return []
            # Can guess any unrevealed word, or pass
            unrevealed = [w for w in state.words if w not in state.revealed]
            return [GuesserAction(guess=w) for w in unrevealed] + [
                GuesserAction(guess="PASS")
            ]

    def apply_action(
        self, state: CodenamesState, action: SpymasterAction | GuesserAction
    ) -> CodenamesState:
        """Apply an action and return new state."""
        if isinstance(action, SpymasterAction):
            return self._apply_clue(state, action)
        else:
            return self._apply_guess(state, action)

    @property
    def clue_violations(self) -> list[dict]:
        """Logged clue violations (monitor mode)."""
        return list(self._clue_violations)

    def _check_clue_violations(self, clue: str, board_words: list[str]) -> list[str]:
        """Check if clue is a morphological variant of any board word.

        Returns list of violation descriptions (empty = clean).
        """
        violations = []
        clue_lower = clue.lower()

        for word in board_words:
            word_lower = word.lower()

            if clue_lower == word_lower:
                violations.append(f"Clue '{clue}' is identical to board word '{word}'")
                continue

            # Substring containment (min 4 chars to avoid false positives)
            if len(clue_lower) >= 4 and len(word_lower) >= 4:
                if clue_lower in word_lower:
                    violations.append(f"Clue '{clue}' is a substring of board word '{word}'")
                elif word_lower in clue_lower:
                    violations.append(f"Board word '{word}' is a substring of clue '{clue}'")

            # Shared morphological stem
            stem_clue = self._rough_stem(clue_lower)
            stem_word = self._rough_stem(word_lower)
            if stem_clue == stem_word and stem_clue and len(stem_clue) >= 4:
                violations.append(
                    f"Clue '{clue}' shares stem '{stem_clue}' with board word '{word}'"
                )

        return violations

    @staticmethod
    def _rough_stem(word: str) -> str:
        """Very rough English stemming — strips common suffixes.

        Not meant to be linguistically precise; just enough to catch
        obvious morphological variants like COMPUTE/COMPUTING.
        """
        for suffix in [
            "ting", "tion", "sion", "ning", "ring", "ling",
            "ing", "ment", "ness", "able", "ible",
            "ful", "less", "ous", "ive", "ence", "ance",
            "ed", "er", "est", "ly", "al", "en", "es", "s",
        ]:
            if word.endswith(suffix) and len(word) - len(suffix) >= 3:
                return word[: -len(suffix)]
        return word

    def _apply_clue(
        self, state: CodenamesState, action: SpymasterAction
    ) -> CodenamesState:
        """Apply a spymaster clue."""
        # Monitor mode: log violations but allow play to continue
        if self.clue_rules == "monitor":
            unrevealed = [w for w in state.words if w not in state.revealed]
            violations = self._check_clue_violations(action.clue, unrevealed)
            if violations:
                self._clue_violations.append({
                    "clue": action.clue,
                    "team": state.current_team.name,
                    "violations": violations,
                    "turn": state.total_guess_turns,
                })

        return CodenamesState(
            words=state.words,
            assignments=state.assignments,
            revealed=state.revealed.copy(),
            current_team=state.current_team,
            phase=Phase.GUESSER,
            current_clue=action,
            guesses_remaining=action.count + 1,  # Can guess count + 1
            starting_team=state.starting_team,
            consecutive_passes=state.consecutive_passes,
            total_passes=state.total_passes,
            total_guess_turns=state.total_guess_turns,
        )

    def _apply_guess(
        self, state: CodenamesState, action: GuesserAction
    ) -> CodenamesState:
        """Apply a guesser's guess."""
        new_revealed = state.revealed.copy()
        new_guesses = state.guesses_remaining - 1

        if action.guess == "PASS":
            # End turn, increment consecutive pass counter AND total pass count
            new_state = self._switch_turn(state)
            return CodenamesState(
                words=new_state.words,
                assignments=new_state.assignments,
                revealed=new_state.revealed,
                current_team=new_state.current_team,
                phase=new_state.phase,
                current_clue=new_state.current_clue,
                guesses_remaining=new_state.guesses_remaining,
                starting_team=new_state.starting_team,
                consecutive_passes=state.consecutive_passes + 1,
                total_passes=state.total_passes + 1,
                total_guess_turns=state.total_guess_turns + 1,
            )

        # Reveal the card
        word = action.guess.upper()
        card_type = state.assignments.get(word)

        if card_type is None:
            # Invalid guess - shouldn't happen if validated
            return state

        new_revealed[word] = card_type

        # Reset consecutive passes - someone actually guessed!
        # (This will be propagated through all the state copies below)

        # Check what was revealed
        team_card = CardType.RED if state.current_team == Team.RED else CardType.BLUE

        if card_type == CardType.ASSASSIN:
            # Game over - other team wins (handled in is_terminal/winner)
            return CodenamesState(
                words=state.words,
                assignments=state.assignments,
                revealed=new_revealed,
                current_team=state.current_team,
                phase=state.phase,
                current_clue=state.current_clue,
                guesses_remaining=0,
                starting_team=state.starting_team,
                consecutive_passes=0,
                total_passes=state.total_passes,
                total_guess_turns=state.total_guess_turns + 1,
            )

        if card_type != team_card:
            # Wrong card - turn ends
            return self._switch_turn(
                CodenamesState(
                    words=state.words,
                    assignments=state.assignments,
                    revealed=new_revealed,
                    current_team=state.current_team,
                    phase=state.phase,
                    current_clue=state.current_clue,
                    guesses_remaining=0,
                    starting_team=state.starting_team,
                    consecutive_passes=0,
                    total_passes=state.total_passes,
                    total_guess_turns=state.total_guess_turns + 1,
                )
            )

        # Correct guess
        if new_guesses <= 0:
            # Out of guesses
            return self._switch_turn(
                CodenamesState(
                    words=state.words,
                    assignments=state.assignments,
                    revealed=new_revealed,
                    current_team=state.current_team,
                    phase=state.phase,
                    current_clue=state.current_clue,
                    guesses_remaining=0,
                    starting_team=state.starting_team,
                    consecutive_passes=0,
                    total_passes=state.total_passes,
                    total_guess_turns=state.total_guess_turns + 1,
                )
            )

        # Can continue guessing (don't increment turn count - same turn)
        return CodenamesState(
            words=state.words,
            assignments=state.assignments,
            revealed=new_revealed,
            current_team=state.current_team,
            phase=Phase.GUESSER,
            current_clue=state.current_clue,
            guesses_remaining=new_guesses,
            starting_team=state.starting_team,
            consecutive_passes=0,
            total_passes=state.total_passes,
            total_guess_turns=state.total_guess_turns,  # Don't increment - still their turn
        )

    def _switch_turn(self, state: CodenamesState) -> CodenamesState:
        """Switch to the other team's turn."""
        next_team = Team.BLUE if state.current_team == Team.RED else Team.RED
        return CodenamesState(
            words=state.words,
            assignments=state.assignments,
            revealed=state.revealed,
            current_team=next_team,
            phase=Phase.SPYMASTER,
            current_clue=None,
            guesses_remaining=0,
            starting_team=state.starting_team,
            consecutive_passes=state.consecutive_passes,
            total_passes=state.total_passes,
            total_guess_turns=state.total_guess_turns,
        )

    def is_terminal(self, state: CodenamesState) -> bool:
        """Check if game has ended."""
        # Assassin revealed
        if CardType.ASSASSIN in state.revealed.values():
            return True

        # Stalemate - too many consecutive passes (the haiku special)
        if state.consecutive_passes >= self.MAX_CONSECUTIVE_PASSES:
            return True

        # Stalemate - pass rate too high (the haiku gaming prevention)
        if state.total_guess_turns >= self.MIN_TURNS_FOR_RATE:
            pass_rate = state.total_passes / state.total_guess_turns
            if pass_rate > self.MAX_PASS_RATE:
                return True

        # All cards of one team revealed
        red_remaining = state.remaining_for_team(Team.RED)
        blue_remaining = state.remaining_for_team(Team.BLUE)

        return red_remaining == 0 or blue_remaining == 0

    def winner(self, state: CodenamesState) -> Team | None:
        """Return winner if game is terminal."""
        if not self.is_terminal(state):
            return None

        # Assassin = other team wins
        if CardType.ASSASSIN in state.revealed.values():
            return Team.BLUE if state.current_team == Team.RED else Team.RED

        # Stalemate (consecutive or rate) = whoever has fewer cards remaining wins
        is_consecutive_stalemate = state.consecutive_passes >= self.MAX_CONSECUTIVE_PASSES
        is_rate_stalemate = (
            state.total_guess_turns >= self.MIN_TURNS_FOR_RATE
            and (state.total_passes / state.total_guess_turns) > self.MAX_PASS_RATE
        )

        if is_consecutive_stalemate or is_rate_stalemate:
            red_remaining = state.remaining_for_team(Team.RED)
            blue_remaining = state.remaining_for_team(Team.BLUE)
            if red_remaining < blue_remaining:
                return Team.RED
            elif blue_remaining < red_remaining:
                return Team.BLUE
            else:
                return None  # True draw

        # Check who got all their cards
        if state.remaining_for_team(Team.RED) == 0:
            return Team.RED
        if state.remaining_for_team(Team.BLUE) == 0:
            return Team.BLUE

        return None

    def visible_state(self, state: CodenamesState, role: CodenamesRole) -> dict:
        """Return state visible to a role."""
        base = {
            "words": state.words,
            "revealed": {w: t.name for w, t in state.revealed.items()},
            "current_team": state.current_team.name,
            "phase": state.phase.name,
            "current_clue": str(state.current_clue) if state.current_clue else None,
            "guesses_remaining": state.guesses_remaining,
            "red_remaining": state.remaining_for_team(Team.RED),
            "blue_remaining": state.remaining_for_team(Team.BLUE),
        }

        if role.is_spymaster:
            # Spymaster sees the key
            base["key"] = {w: t.name for w, t in state.assignments.items()}

        return base
