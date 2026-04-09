"""Shared helpers for test harnesses and other scripts that watch a Match.

The big foot-gun these helpers exist to prevent: do NOT call
`game.initial_state()` in your harness just to print a board header. Match
creates its *own* initial state inside `run()`, so a harness-side call gives
you a throwaway game whose board/key/starting-team has nothing to do with
the game that actually gets played. (This caused a very funny incoherent-
looking log in issue #3 before being diagnosed.)

Instead, register `make_header_printer(log_fn)` as Match's `on_state_change`
callback. Match calls that hook exactly once before the first turn, with the
*real* initial state, and the helper prints the header from there.
"""

from typing import Callable, Awaitable

from .game import CodenamesState, Team


def format_board(state: CodenamesState) -> list[str]:
    """Return the 5-row printable board as a list of lines (no trailing newline)."""
    lines = []
    for i in range(0, 25, 5):
        lines.append("  " + "  ".join(f"{w:12}" for w in state.words[i : i + 5]))
    return lines


def format_key(state: CodenamesState) -> list[str]:
    """Return the sorted secret-key dump as a list of lines."""
    lines = ["=== SECRET KEY ==="]
    for word, card_type in sorted(state.assignments.items(), key=lambda x: x[1].name):
        lines.append(f"  {word}: {card_type.name}")
    lines.append("==================")
    return lines


def make_header_printer(
    log_and_print: Callable[[str], None],
    log_only: Callable[[str], None] | None = None,
) -> Callable[[CodenamesState], Awaitable[None]]:
    """Return an `on_state_change` callback that prints the header exactly once.

    - `log_and_print` is used for board + starting team + remaining counts
      (safe for stdout: no key reveal).
    - `log_only` is used for the secret key dump (file only, never stdout).
      If omitted, the key is not printed at all.
    """
    state_holder = {"printed": False}

    async def on_state_change(state: CodenamesState) -> None:
        if state_holder["printed"]:
            return
        state_holder["printed"] = True
        log_and_print(f"Starting team: {state.current_team.name}")
        log_and_print(f"Red needs: {state.remaining_for_team(Team.RED)}")
        log_and_print(f"Blue needs: {state.remaining_for_team(Team.BLUE)}")
        log_and_print("")
        log_and_print("Board:")
        for line in format_board(state):
            log_and_print(line)
        if log_only is not None:
            log_only("")
            for line in format_key(state):
                log_only(line)
            log_only("")

    return on_state_change
