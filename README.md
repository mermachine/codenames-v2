# Codenames v2: AI vs AI Game Engine

Four LLM agents (two teams of spymaster + guesser) play the classic Codenames board game. Multi-provider support (Anthropic, OpenAI, OpenRouter) with self-aware mirror match capability.

**Highlights:**
- Pure AI gameplay — no human players required
- Multi-provider LLM support (Claude, GPT, OpenRouter models)
- Self-aware mirror matches (Claude vs itself, existential dread included)
- Anti-gaming stalemate detection (the Haiku Incident taught us well)
- Full game archiving with transcripts and thinking logs
- Live web viewer with real-time WebSocket updates

## A sample finding

In one archived mirror match — `mistral-small-3.1-24b` playing all four seats —
the RED spymaster gave the clue **YOU (1)**.

The embedding analyzer ranked the board by cosine similarity to "YOU": the top
candidates were STAR (neutral) and SPACE (blue card). MIRROR wasn't near the top.

The guesser — the same model, being asked "YOU" by itself — answered **MIRROR**.
MIRROR was RED. The clue landed.

Guessers don't follow embedding proximity; they model the mind of the clue-giver.
In a mirror match, the mind being modeled is their own. The `EmbeddingAnalyzer`'s
discriminative similarity (z-scoring each clue against the model's own similarity
baseline) exists to quantify exactly this gap — the distance between what words
*are near* and what a specific mind *means by them*.

## Quick Start

### Prerequisites

- Python 3.14+ and [uv](https://docs.astral.sh/uv/)
- At least one LLM API key (Anthropic, OpenAI, or OpenRouter)

### Install

```bash
cd backend
uv sync
```

Or with pip:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\activate
pip install -e .
```

### Configure API Keys

Create `backend/.env`:

```bash
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
OPENROUTER_API_KEY=sk-or-...
```

### Run a Game

```bash
cd backend

# Quick test with random agents (no API keys needed)
python test_game.py

# Claude mirror match (needs ANTHROPIC_API_KEY)
python test_claude_vs_claude.py

# Multi-model via OpenRouter
python test_llm_game.py

# API connectivity check
python test_api.py
```

### Watch a Live Game

```bash
tail -f backend/live_game.txt
```

## Web Interface

```bash
cd backend
python start_server.py
# → http://localhost:8000
```

**Home page** — Browse archived games, see running matches, start new ones

**Live viewer** (`/live/{match_id}`) — Real-time board with color-coded reveals, scoreboard, turn-by-turn transcript with spymaster thinking

### Starting a Match

1. Click "Start New Match"
2. Pick models for each role (Red/Blue Spymaster & Guesser)
3. Choose a word theme (default, classic, tech)
4. Watch it play out live

### API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/matches` | Start a new match |
| `GET` | `/api/matches` | List recent matches |
| `GET` | `/api/matches/{id}` | Get match details |
| `GET` | `/api/matches/running/list` | List active matches |
| `WS` | `/api/matches/{id}/live` | Live game updates |

## Project Structure

```
codenames-v2/
├── backend/
│   ├── main.py                    # Server entrypoint
│   ├── start_server.py            # Dev server launcher
│   ├── src/codenames/
│   │   ├── game/                  # Rules engine & state machine
│   │   ├── agents/                # LLM agent implementations
│   │   ├── match.py               # Match orchestrator
│   │   ├── archive/               # Game recording & storage
│   │   └── api/                   # FastAPI routes & WebSocket
│   ├── static/                    # Web frontend
│   ├── archives/                  # Stored game records
│   └── test_*.py                  # Test scripts
└── docs/
    ├── architecture.md            # Engine internals & data models
    └── roadmap.md                 # Planned features & extensions
```

## Documentation

- [Architecture Reference](docs/architecture.md) — game engine internals, data models, logic flows, design principles
- [Roadmap](docs/roadmap.md) — planned features and extension ideas

## Word Lists

Three themed word lists are available, selected at game creation:

- **default** — AI/Tech + Nature + Abstract (140+ words)
- **classic** — Original Codenames word set (400+ words)
- **tech** — Pure technology terms (40+ words)

```python
game = CodenamesGame(theme="default")  # or "classic", "tech"
```
