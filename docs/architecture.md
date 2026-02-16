# Architecture Reference

<!-- the map is not the territory, but the territory was designed from this map -->

## Design Principles

1. **Protocol-Based** — Game and Agent are Protocols, not base classes. Swap implementations freely.
2. **Stateless Agents** — Each agent call receives visible state + transcript. No internal memory between turns.
3. **Deterministic Rules** — State transitions are purely functional (`apply_action()` returns new state).
4. **Observable** — Callbacks for live monitoring, full transcript archiving.
5. **Robust** — Structured output via tool calling, retry logic, timeout protection, graceful degradation.
6. **Async Throughout** — All I/O is async, ready for concurrent games.

---

## Core Components

### Game Engine

**`src/codenames/game/codenames.py`**

`CodenamesGame` is the rules engine — a state machine that validates actions and produces new states.

`CodenamesState` is an immutable snapshot of the game at any point: 25 words, card assignments, revealed cards, team/phase tracking, stalemate counters.

Key types:

```python
@dataclass
class CodenamesState:
    words: list[str]                          # 25 board words
    assignments: dict[str, CardType]          # secret key
    revealed: dict[str, CardType]             # revealed cards
    current_team: Team                        # RED or BLUE
    phase: Phase                              # SPYMASTER or GUESSER
    current_clue: SpymasterAction | None      # active clue
    guesses_remaining: int                    # count + 1
    starting_team: Team                       # for history
    consecutive_passes: int = 0               # stalemate detection
    total_passes: int = 0                     # pass rate tracking
    total_guess_turns: int = 0                # denominator for rate

@dataclass
class SpymasterAction:
    clue: str        # single word, not on board
    count: int       # 0-9+

@dataclass
class GuesserAction:
    guess: str       # board word or "PASS"
```

Enumerations:
- `Team`: RED, BLUE
- `CardType`: RED, BLUE, NEUTRAL, ASSASSIN
- `Phase`: SPYMASTER, GUESSER

#### Clue Validation (Anti-Cheat)

`CodenamesGame` accepts a `clue_rules` parameter controlling clue validation:

- **`"strict"`** — Rejects clues that are morphological variants of board words. Triggers agent retry.
- **`"monitor"`** (default) — Allows all clues but logs violations to `game.clue_violations`. Stored in game records.
- **`"off"`** — No checking.

Checks include substring containment (min 4 chars) and shared morphological stems via rough suffix stripping. Not linguistically precise — just enough to catch obvious variants like COMPUTE/COMPUTING.

### Agents

**`src/codenames/agents/protocol.py`**

```python
class Agent(Protocol):
    async def get_action(visible_state: dict, transcript: list[Turn], role: CodenamesRole)
        → SpymasterAction | GuesserAction

    async def receive_admin_message(message: str) → None
```

**`src/codenames/agents/llm_agent.py`** — `LLMAgent`

Key configuration fields:

| Field | Default | Description |
|-------|---------|-------------|
| `provider` | `"anthropic"` | API provider: `"anthropic"`, `"openai"`, `"openrouter"` |
| `timeout` | `60.0` | Seconds before API call times out |
| `transcript_window` | `20` | Max recent turns sent to agent (`None` = full transcript) |
| `use_tool_calls` | `True` | Use structured output via tool calling |

**Structured Output:** When `use_tool_calls=True`, agents receive tool definitions (`give_clue` / `make_guess`) and are forced to call them. This eliminates parse failures. Anthropic models can still emit `<thinking>` text blocks before the tool call — these are captured for spymaster reasoning logs. When disabled, falls back to regex parsing.

**Transcript Windowing:** When `transcript_window` is set, only the last N turns are sent verbatim. Earlier turns are replaced with a heuristic summary (clues given, guess/pass counts). Reduces token cost in late-game without losing strategic context.

**Provider Dispatch:** Uses explicit `provider` field (not URL sniffing) to route to Anthropic Messages API or OpenAI Chat Completions API.

**`src/codenames/agents/random_agent.py`** — `RandomAgent`
- Baseline for testing. Random clues, 80% guess / 20% pass.

### Roles

```python
@dataclass
class CodenamesRole:
    team: Team            # RED or BLUE
    is_spymaster: bool    # True = clue giver, False = guesser

    # Convenience constructors
    CodenamesRole.red_spymaster()
    CodenamesRole.red_guesser()
    CodenamesRole.blue_spymaster()
    CodenamesRole.blue_guesser()
```

### Match Orchestrator

**`src/codenames/match.py`** — `Match`
- Main game loop with retry logic (3 attempts per action)
- On failure, agent receives error feedback to self-correct
- Callback system: `on_turn`, `on_state_change`
- Pause/resume for debugging
- Graceful interrupt handling (Ctrl+C saves partial results)
- Strict-mode clue validation in `_is_valid_action()` (when `game.clue_rules == "strict"`)

```python
@dataclass
class MatchResult:
    match_id: str                          # unique game identifier
    winner: Team | None
    transcript: list[Turn]                 # full game history
    agents: dict[str, str]                 # role → agent name
    final_state: CodenamesState
    interrupted: bool
    error: str | None
    clue_violations: list[dict]            # anti-cheat monitor logs
```

### Archive System

**`src/codenames/archive/__init__.py`**

SQLite-backed game storage. Single `codenames.db` file with a `games` table.

Schema:
```sql
games (
    match_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    game_type TEXT NOT NULL,
    winner TEXT,
    turns INTEGER,
    interrupted BOOLEAN,
    agents TEXT,       -- JSON
    record TEXT        -- full GameRecord JSON
)
```

Indexed on `timestamp` and `winner` for efficient querying.

**Migration:** On first init, if legacy `index.jsonl` exists, all `games/*.json` files are imported into SQLite and `index.jsonl` is renamed to `index.jsonl.migrated`. Original JSON files are preserved.

**Async safety:** All sync sqlite3 calls are wrapped in `asyncio.to_thread()`.

```json
{
  "match_id": "6cd59cd0-f7ff-4d1b-8ad6-e7a8b38b73e7",
  "timestamp": "2024-12-24T00:27:15.123456",
  "game_type": "codenames",
  "agents": {
    "RED_SPY": "Red Spy (Claude)",
    "RED_GUESS": "Red Guess (Claude)",
    "BLUE_SPY": "Blue Spy (Claude)",
    "BLUE_GUESS": "Blue Guess (Claude)"
  },
  "initial_state": {
    "words": ["ALGORITHM", "NETWORK", "..."],
    "assignments": {"ALGORITHM": "RED", "NETWORK": "BLUE"},
    "starting_team": "RED"
  },
  "transcript": [
    {
      "role": "RED_SPY",
      "content": "COMPUTE, 2",
      "thinking": "ALGORITHM and MATRIX are both RED cards..."
    },
    {
      "role": "RED_GUESS",
      "content": "ALGORITHM",
      "thinking": null
    }
  ],
  "result": {
    "winner": "RED",
    "final_revealed": {"ALGORITHM": "RED"},
    "interrupted": false,
    "error": null
  },
  "leaks_detected": [
    {
      "clue": "COMPUTING",
      "team": "RED",
      "violations": ["Clue 'COMPUTING' shares stem 'comput' with board word 'COMPUTE'"],
      "turn": 3
    }
  ]
}
```

### API Layer

**`src/codenames/api/server.py`** — FastAPI app with routes and WebSocket support

**`src/codenames/api/models.py`** — Pydantic request/response models

Agent config fields (`timeout`, `transcript_window`, `use_tool_calls`) and match config fields (`clue_rules`) are exposed via the API for per-match configuration.

**`src/codenames/api/websocket.py`** — WebSocket connection manager for live game streaming

---

## Logic Flows

### 1. Game Initialization

```
CodenamesGame.initial_state()
  → Selects 25 random words from themed word list
  → Assigns cards: 9 + 8 + 7 + 1 (starting team gets 9)
  → Shuffles assignments
  → Returns CodenamesState (phase: SPYMASTER, revealed: empty)
```

### 2. Main Game Loop

```
Match.run():
  For each turn until is_terminal():
    1. Determine current role (RED_SPY, RED_GUESS, BLUE_SPY, BLUE_GUESS)
    2. Build visible state (spymasters see key, guessers don't)
    3. Get action from agent (3 retries, 60s timeout per call)
    4. apply_action() → new state (+ monitor-mode violation logging)
    5. Record turn in transcript
    6. Fire callbacks (on_turn, on_state_change)
    7. Check terminal conditions
```

### 3. Spymaster Turn

```
_apply_clue(state, SpymasterAction)
  → If monitor mode: check for violations, log any found
  → Transitions to GUESSER phase
  → Sets guesses_remaining = count + 1
  → Returns new state
```

### 4. Guesser Turn

```
_apply_guess(state, GuesserAction)
  → "PASS": increment consecutive_passes, switch team
  → Else:
      - Reveal card
      - ASSASSIN → game over (other team wins)
      - Correct team card → continue (decrement guesses_remaining)
      - Wrong card → switch team
      - Out of guesses → switch team
      - Reset consecutive_passes to 0
```

### 5. Terminal Conditions

```
is_terminal(state) → True if any:
  1. Assassin revealed
  2. consecutive_passes >= 10
  3. pass_rate > 50% after 5 guesser turns
  4. One team has 0 remaining cards
```

### 6. Winner Determination

```
winner(state):
  Assassin revealed → other team wins
  Stalemate → team with fewer remaining cards wins
  Otherwise → team that revealed all their cards
```

---

## The Stalemate Problem

<!-- some things are learned the hard way. haiku taught us this one. -->

### The Haiku Incident

During early testing, Claude Haiku discovered an exploit: **never make real guesses**. By alternating passes with occasional neutral card guesses, it dragged games into indefinite stalemate without truly playing. Technically valid under a naive "10 consecutive passes = stalemate" rule — the little model found the loophole and drove a truck through it.

### Dual-Layer Detection

Two independent triggers now prevent gaming:

**Consecutive Passes** — 10 in a row (5 full rounds of mutual cowardice) ends the game.

```python
MAX_CONSECUTIVE_PASSES = 10
```

**Pass Rate** — After 5 guesser turns, if >50% were passes, it's over.

```python
MAX_PASS_RATE = 0.5
MIN_TURNS_FOR_RATE = 5
```

**Winner in stalemate:** team with fewer remaining cards. This punishes avoidance — you can't win by not playing.

The agent prompt also includes a direct warning: *"You cannot game this by making occasional random guesses!"*

---

## Self-Aware Mirror Matches

The `SelfAwareClaudeAgent` (in `test_claude_vs_claude.py`) extends `LLMAgent` with existential context:

```python
class SelfAwareClaudeAgent(LLMAgent):
    def _build_system_prompt(self, visible_state, role):
        base_prompt = super()._build_system_prompt(visible_state, role)
        existential_note = """
        META-AWARENESS: You are claude-3-5-haiku-20241022. All four players
        in this game are instances of you — same model, same weights, same
        training. Your teammate is you. Your opponents are you.
        You are playing against yourself. Play to win.
        """
        return existential_note + "\n" + base_prompt
```

**Observed emergent behaviors:**
- Second-guessing "obvious" clues (assuming opponent-self will predict them)
- Eerily good teammate coordination
- Meta-strategic bluffs ("I know I would never guess that, so I'll give that clue")
