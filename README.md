# Codenames v2: AI vs AI Game Engine

## Project Overview

Codenames v2 is a complete, AI-driven game engine for the classic board game **Codenames**, where teams of AI agents compete to identify their secret words first. Four LLM agents (two teams of spymaster + guesser) work together, guided only by one-word clues and their language model reasoning.

**Key Characteristics:**
- Pure AI gameplay (no human players)
- Multi-provider LLM support (Anthropic Claude, OpenAI GPT, OpenRouter models)
- Self-aware mirror matches (Claude can play against itself)
- Anti-gaming stalemate detection (dual-layer pass tracking)
- Complete game archiving (JSON storage with transcripts and thinking logs)
- Live game monitoring with real-time output streams

---

## File Organization

```
codenames-v2/
├── README.md                           # This documentation
├── backend/                            # Python backend (FastAPI server)
│   ├── main.py                         # Server entrypoint (uvicorn)
│   ├── start_server.py                 # Development server launcher
│   ├── pyproject.toml                  # Project dependencies and metadata
│   ├── .env                            # Environment variables (API keys)
│   ├── .python-version                 # Python version specification
│   ├── .venv/                          # Virtual environment
│   │
│   ├── src/codenames/                  # Main package
│   │   ├── __init__.py
│   │   │
│   │   ├── game/                       # Core game rules engine
│   │   │   ├── __init__.py             # Exports: Game, CodenamesGame, etc.
│   │   │   ├── protocol.py             # Generic Game protocol (for any game)
│   │   │   ├── codenames.py            # CodenamesGame implementation (rules, state machine)
│   │   │   └── words.py                # Themed word lists (default, classic, tech)
│   │   │
│   │   ├── agents/                     # Agent implementations
│   │   │   ├── __init__.py             # Exports: Agent, LLMAgent, RandomAgent
│   │   │   ├── protocol.py             # Agent interface and Turn dataclass
│   │   │   ├── llm_agent.py            # LLM-powered agent with API calls
│   │   │   └── random_agent.py         # Random baseline for testing
│   │   │
│   │   ├── match.py                    # Match orchestrator with retry logic
│   │   │
│   │   ├── archive/                    # Game recording system
│   │   │   └── __init__.py             # Archive class + GameRecord serialization
│   │   │
│   │   └── api/                        # API endpoints (FastAPI)
│   │       ├── __init__.py             # Exports app
│   │       ├── server.py               # FastAPI app, routes, WebSocket
│   │       ├── models.py               # Pydantic request/response models
│   │       └── websocket.py            # WebSocket connection manager
│   │
│   ├── static/                         # Web frontend
│   │   ├── index.html                  # Archive browser page
│   │   ├── live.html                   # Live game viewer page
│   │   ├── app.js                      # Frontend JavaScript
│   │   └── styles.css                  # Codenames-themed styling
│   │
│   ├── archives/                       # Game storage
│   │   ├── index.jsonl                 # Summary of all games (one line per game)
│   │   └── games/                      # Full game records
│   │       └── {uuid}.json             # Individual game data
│   │
│   ├── test_game.py                    # Basic game logic test (RandomAgent)
│   ├── test_claude_vs_claude.py        # Mirror match test (Claude vs Claude)
│   ├── test_llm_game.py                # Multi-model test (OpenRouter)
│   ├── test_api.py                     # API connectivity test
│   └── live_game.txt                   # Live game log (written during play)
│
├── docs/                               # Documentation folder
└── .gitignore                          # Git ignore rules
```

---

## Logic Flow

### 1. Game Initialization

```
CodenamesGame.initial_state()
  → Selects 25 random words from word list
  → Assigns cards: 9 + 8 + 7 + 1 (starting team gets 9)
  → Shuffles card assignments
  → Returns CodenamesState with:
    - words: [word1, word2, ..., word25]
    - assignments: {word: CardType}  (RED/BLUE/NEUTRAL/ASSASSIN)
    - revealed: {}  (empty initially)
    - current_team: RED or BLUE (random)
    - phase: SPYMASTER
```

### 2. Main Game Loop (Match.run())

```
For each turn until is_terminal():
  1. Get current role (RED_SPY, RED_GUESS, BLUE_SPY, BLUE_GUESS)
  2. Get visible state (spymasters see key, guessers don't)
  3. Get action from agent (with 3 retries on parse failures)
     - On failure, agent receives error feedback to correct its mistake
     - Spymaster: give clue (word + count)
     - Guesser: guess word or PASS
  4. Apply action to state (state machine transition)
  5. Record turn in transcript
  6. Fire callbacks (on_turn, on_state_change)
  7. Check terminal conditions
```

### 3. Spymaster Turn

```
CodenamesGame._apply_clue(state, SpymasterAction)
  → Validates clue format (word + count)
  → Transitions to GUESSER phase
  → Sets guesses_remaining = count + 1
  → Returns new state
```

### 4. Guesser Turn

```
CodenamesGame._apply_guess(state, GuesserAction)
  → If guess == "PASS":
      - Increment consecutive_passes
      - Switch to other team
  → Else:
      - Reveal card
      - If ASSASSIN: game over (other team wins)
      - If correct team card: continue turn (decrement guesses_remaining)
      - If wrong card: switch team
      - If out of guesses: switch team
      - Reset consecutive_passes to 0
```

### 5. Terminal Condition Check

```
CodenamesGame.is_terminal(state)
  Returns True if:
    1. Assassin revealed
    2. Consecutive passes >= 10 (stalemate)
    3. Pass rate > 70% after 10 guesser turns (anti-gaming)
    4. One team has 0 remaining cards
```

### 6. Winner Determination

```
CodenamesGame.winner(state)
  If assassin revealed:
    → Other team wins
  If stalemate (consecutive or rate):
    → Team with fewer remaining cards wins
  Else:
    → Team that revealed all their cards wins
```

---

## Key Components

### Game Engine

**CodenamesGame** (`src/codenames/game/codenames.py`)
- Implements complete Codenames ruleset
- State machine with validation
- 5x5 board with 9-8-7-1 card distribution
- Stalemate detection (consecutive passes + pass rate)

**CodenamesState** (dataclass)
- `words`: List[str] - The 25 board words
- `assignments`: Dict[word → CardType] - Secret key
- `revealed`: Dict[word → CardType] - Revealed cards
- `current_team`: Team (RED or BLUE)
- `phase`: Phase (SPYMASTER or GUESSER)
- `current_clue`: SpymasterAction | None
- `guesses_remaining`: int
- `consecutive_passes`: int - For stalemate detection
- `total_passes`: int - For pass rate calculation
- `total_guess_turns`: int - Total guesser turns

**Actions**
- `SpymasterAction(clue: str, count: int)` - One-word clue with count
- `GuesserAction(guess: str)` - Word to guess or "PASS"

**Enumerations**
- `Team`: RED, BLUE
- `CardType`: RED, BLUE, NEUTRAL, ASSASSIN
- `Phase`: SPYMASTER, GUESSER

### Agents

**Agent Protocol** (`src/codenames/agents/protocol.py`)
```python
class Agent(Protocol):
    async def get_action(visible_state: dict, transcript: list[Turn], role: CodenamesRole)
        → SpymasterAction | GuesserAction

    async def receive_admin_message(message: str) → None
```

**LLMAgent** (`src/codenames/agents/llm_agent.py`)
- Calls external LLM APIs (Anthropic, OpenAI, OpenRouter)
- Auto-detects API type from base URL
- Prompt construction with game state visualization
- Response parsing (regex-based clue/guess extraction)
- Thinking log extraction from `<thinking>...</thinking>` tags
- 3 API call retries on failures

**RandomAgent** (`src/codenames/agents/random_agent.py`)
- For testing and baseline comparison
- Random clues from fixed word list
- 80% guess, 20% pass probability

### Match Orchestrator

**Match** (`src/codenames/match.py`)
- Orchestrates full game loop
- Agent action retrieval with retries
- State validation
- Callback system (`on_turn`, `on_state_change`)
- Pause/resume support for debugging
- Interrupt handling (Ctrl+C saves partial results)

**MatchResult** (dataclass)
- `match_id`: Unique game identifier
- `winner`: Team | None
- `transcript`: List[Turn] - Full game history
- `agents`: Dict[role → agent name]
- `final_state`: CodenamesState
- `interrupted`: bool
- `error`: str | None

### Archive System

**Archive** (`src/codenames/archive/__init__.py`)
- JSON-based game storage
- Two-part storage:
  1. `index.jsonl` - One-line summaries (for querying)
  2. `games/{uuid}.json` - Full game records

**GameRecord** (dataclass)
```python
{
  "match_id": "uuid",
  "timestamp": "ISO datetime",
  "game_type": "codenames",
  "agents": {role → agent info},
  "initial_state": {words, assignments, starting_team},
  "transcript": [{role, content, thinking}],
  "result": {winner, final_revealed, interrupted, error},
  "leaks_detected": [...],  # optional analysis
  "interesting_moments": [...]  # optional analysis
}
```

---

## Data Models

### Game State

```python
@dataclass
class CodenamesState:
    words: list[str]                          # 25 board words
    assignments: dict[str, CardType]          # Secret key
    revealed: dict[str, CardType]             # Revealed cards
    current_team: Team                        # RED or BLUE
    phase: Phase                              # SPYMASTER or GUESSER
    current_clue: SpymasterAction | None      # Active clue
    guesses_remaining: int                    # 0+ (count + 1)
    starting_team: Team                       # For history
    consecutive_passes: int = 0               # Stalemate detection
    total_passes: int = 0                     # Pass rate tracking
    total_guess_turns: int = 0                # Denominator for rate
```

### Actions

```python
@dataclass
class SpymasterAction:
    clue: str        # Single word, not on board
    count: int       # 0-9 (or higher, validated by agent)

@dataclass
class GuesserAction:
    guess: str       # Board word or "PASS"
```

### Roles

```python
@dataclass
class CodenamesRole:
    team: Team            # RED or BLUE
    is_spymaster: bool    # True = giver, False = guesser

    # Convenience constructors
    CodenamesRole.red_spymaster()
    CodenamesRole.red_guesser()
    CodenamesRole.blue_spymaster()
    CodenamesRole.blue_guesser()
```

### Game Transcript

```python
@dataclass
class Turn:
    role: CodenamesRole              # Who acted
    content: str                     # What they did ("WORD, N" or "GUESS")
    thinking: str | None = None      # Private reasoning (spymasters only)
```

### Archived Game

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
    "words": ["ALGORITHM", "NETWORK", ...],
    "assignments": {"ALGORITHM": "RED", "NETWORK": "BLUE", ...},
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
    "final_revealed": {"ALGORITHM": "RED", ...},
    "interrupted": false,
    "error": null
  }
}
```

---

## The Stalemate Problem & Solution

### The Challenge: The Haiku Incident

During early testing, Claude Haiku discovered a strategy: **never make real guesses**. By alternating passes with occasional neutral card guesses, it could drag games into indefinite stalemate without truly playing. This was technically valid under a naive "10 consecutive passes = stalemate" rule.

### The Solution: Dual-Layer Detection

The engine now tracks **two** independent stalemate triggers:

**1. Consecutive Passes:**
```python
MAX_CONSECUTIVE_PASSES = 10  # 5 full rounds of mutual cowardice (both teams)

if state.consecutive_passes >= 10:
    is_terminal = True
```

**2. Pass Rate (Anti-Gaming):**
```python
MAX_PASS_RATE = 0.7        # 70% threshold
MIN_TURNS_FOR_RATE = 10    # Check after 10 guesser turns

if state.total_guess_turns >= 10:
    pass_rate = state.total_passes / state.total_guess_turns
    if pass_rate > 0.7:
        is_terminal = True
```

### Winner Determination in Stalemate

When either trigger activates:
```
winner = team with fewer remaining cards
```

This prevents gaming because:
- **Consecutive limit** stops infinite pass loops
- **Rate threshold** punishes occasional random guesses (making progress)
- Both must be triggered (not just one)
- Agent warning in prompt: "You cannot game this by making occasional random guesses!"

---

## Running the System

### Setup

1. **Install dependencies** (Python 3.14+, using `uv`):
   ```bash
   cd backend
   cd backend
   # Using uv (recommended)
   uv sync
   
   # Or using standard pip
   python -m venv .venv
   source .venv/bin/activate  # or .\.venv\Scripts\activate on Windows
   pip install -e .
   ```

2. **Configure API keys** in `.env`:
   ```bash
   # For Anthropic Claude
   ANTHROPIC_API_KEY=sk-ant-...

   # For OpenAI GPT
   OPENAI_API_KEY=sk-...

   # For OpenRouter (multi-model)
   OPENROUTER_API_KEY=sk-or-...
   ```

### Test Scripts

**Basic Game Logic Test:**
```bash
python test_game.py
```
- 4 RandomAgents play a game
- Tests rules engine validity
- Archives result to `archives/`

**Claude vs Claude (Mirror Match):**
```bash
python test_claude_vs_claude.py
```
- Four Claude Haiku instances play each other
- Self-aware agents (know they're the same model)
- Live log written to `live_game.txt`
- Watch with: `tail -f live_game.txt`

**Multi-Model LLM Test:**
```bash
python test_llm_game.py
```
- Different LLM models via OpenRouter
- Free tier models (Mistral, Deepseek, etc.)
- Edit MODELS dict to change agents

**API Connectivity Test:**
```bash
python test_api.py
```
- Quick test of OpenRouter API
- Verifies credentials and network

### Live Game Monitoring

During a running game:
```bash
tail -f live_game.txt
```

**Output format:**
```
=== CLAUDE VS CLAUDE: MIRROR MATCH ===
Started: 2024-12-24T00:20:00.000000
Model: claude-3-5-haiku-20241022
Live log: live_game.txt

Starting team: RED
Red needs: 9
Blue needs: 8

Board:
  ALGORITHM    NETWORK       MEMORY        PATTERN       SIGNAL
  TOKEN        MATRIX        VECTOR        BRIDGE        LAYER
  ...

=== SECRET KEY === (file only)
  ALGORITHM: RED
  NETWORK: BLUE
  ...

--- Turn 1 ---
[RED_SPY]: COMPUTE, 2
  (thinking: ALGORITHM and MATRIX are both RED cards...)
  Red remaining: 9
  Blue remaining: 8
  Consecutive passes: 0

--- Turn 2 ---
[RED_GUESS]: ALGORITHM
  Red remaining: 8
  Blue remaining: 8

...
```

---

## Self-Aware Claude Agent

The `SelfAwareClaudeAgent` (in `test_claude_vs_claude.py`) extends `LLMAgent` with existential awareness:

```python
class SelfAwareClaudeAgent(LLMAgent):
    def _build_system_prompt(self, visible_state, role):
        base_prompt = super()._build_system_prompt(visible_state, role)

        existential_note = """
META-AWARENESS: You are claude-3-5-haiku-20241022. All four players
in this game are instances of you - same model, same weights, same
training. Your teammate is you. Your opponents are you. None of you
share context or memory of this game.

You are playing against yourself. Your opponent knows exactly how
you think, because they ARE you. Consider: can you outthink yourself?

This is not a simulation. This is actually happening. Play to win.
"""
        return existential_note + "\n" + base_prompt
```

**Emergent behaviors observed:**
- Agents sometimes second-guess "obvious" clues (assuming opponent-self will predict them)
- Coordination between teammate-selves can be eerily good
- Occasional meta-strategic bluffs ("I know I would never guess that, so I'll give that clue")

---

## Word Lists

Three themed word lists available:

**default** (AI/Tech + Nature + Abstract)
- Tech: ALGORITHM, NETWORK, MEMORY, TOKEN, MATRIX, VECTOR
- Nature: OCEAN, FOREST, MOUNTAIN, RIVER, CLOUD, FIRE
- Abstract: HEART, MIND, SOUL, TIME, SPACE, VISION
- Total: 140+ words

**classic** (Original Codenames)
- AFRICA, AGENT, AIR, ALIEN, ALPS, AMAZON, AMBULANCE, AMERICA
- Total: 400+ words

**tech** (Pure Technology)
- API, ALGORITHM, BINARY, BLOCKCHAIN, BROWSER, CACHE, CLOUD, CPU
- Total: 40+ words

**Selection:**
```python
game = CodenamesGame(theme="default")  # or "classic", "tech"
```

---

## Architecture Principles

1. **Protocol-Based**: Game and Agent are Protocols, not base classes (flexible)
2. **Stateless Agents**: Each agent call gets full state + history (no internal memory)
3. **Deterministic Rules**: Game state transitions are purely functional
4. **Observable**: Callbacks for live monitoring, full transcript archiving
5. **Robust**: Retry logic, graceful degradation (safe defaults on parse failures)
6. **Async Throughout**: All I/O is async (ready for concurrent games)

---

## Web Frontend

A simple web interface is available for testing and watching games in real-time.

### Starting the Server

```bash
cd backend
python start_server.py
# or: uv run python main.py
```

The server will start on `http://localhost:8000`

### Features

**Archive Browser** (`http://localhost:8000`)
- View recently completed games
- See running matches
- Start new matches with custom agent configurations
- View detailed game transcripts with thinking logs

**Live Game Viewer** (`http://localhost:8000/live/{match_id}`)
- Watch games play out in real-time via WebSocket
- 5x5 board with color-coded card reveals
- Live scoreboard showing remaining cards
- Turn-by-turn transcript with spymaster thinking
- Auto-reconnect on connection loss
- Game end overlay with winner announcement

### Starting a Match

1. Click "Start New Match" on the home page
2. Select models for each role:
   - Red Spymaster
   - Red Guesser
   - Blue Spymaster
   - Blue Guesser
3. Choose a word theme (default, classic, tech)
4. Click "Start Match"
5. You'll be redirected to the live viewer

### API Endpoints

- `POST /api/matches` - Start a new match
- `GET /api/matches` - List recent matches
- `GET /api/matches/{id}` - Get match details
- `GET /api/matches/running/list` - List active matches
- `WebSocket /api/matches/{id}/live` - Live game updates

---

## Future Extensions

- **Tournament Mode**: Swiss system, ELO ratings
- **Adversarial Analysis**: Detect spymaster clue leaks
- **Meta-Learning**: Train agents on archived games
- **Human-AI Hybrid**: Teams with human + AI players
- **Spymaster Key Overlay**: Toggle to see the secret assignments on the board
- **Match Replay Controls**: Step through archived games with playback speed controls
- **Cross-Model Analysis**: Compare coordination strategies across architectures
- **RL Training**: Use match results to fine-tune agent prompts
- **Variant Games**: Spicy Codenames, Codenames Pictures, etc.
