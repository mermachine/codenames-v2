"""FastAPI server for Codenames v2."""

import asyncio
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
from datetime import datetime
from typing import Dict

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware

from ..game import CodenamesGame, CodenamesRole, Team
from ..agents import LLMAgent, RandomAgent
from ..match import Match, MatchResult
from ..archive import Archive, record_from_match_result
from .models import (
    MatchConfig,
    MatchCreateResponse,
    MatchStatus,
    ErrorResponse,
)
from .websocket import manager

# Create FastAPI app
app = FastAPI(title="Codenames v2 API", version="1.0.0")

# Add CORS middleware for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost:4200",
        "http://127.0.0.1:4200",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory storage for running matches
running_matches: Dict[str, Match] = {}
match_results: Dict[str, MatchResult] = {}

# Archive instance
archive = Archive()


def get_base_url(provider: str, custom_url: str | None = None) -> str:
    """Get base URL for a provider."""
    if custom_url:
        return custom_url

    if provider == "anthropic":
        return "https://api.anthropic.com"
    elif provider == "openai":
        return "https://api.openai.com/v1"
    elif provider == "openrouter":
        return "https://openrouter.ai/api/v1"
    else:
        raise ValueError(f"Unknown provider: {provider}")


def get_api_key(provider: str) -> str:
    """Get API key from environment."""
    key_map = {
        "anthropic": "ANTHROPIC_API_KEY",
        "openai": "OPENAI_API_KEY",
        "openrouter": "OPENROUTER_API_KEY",
    }

    env_var = key_map.get(provider)
    if not env_var:
        raise ValueError(f"Unknown provider: {provider}")

    api_key = os.getenv(env_var)
    if not api_key:
        raise ValueError(f"Missing environment variable: {env_var}")

    return api_key


async def run_match_with_callbacks(match: Match, match_id: str):
    """Run a match and handle completion.

    Note: the `game_start` broadcast is sent from Match's on_state_change
    callback (set up in create_match), not from here. That way the board
    words come from Match's *actual* initial state — see the docstring on
    `logging_helpers.py` for the footgun this avoids.
    """
    try:
        # Run the match. The game_start broadcast fires from on_state_change
        # as soon as Match constructs its initial state.
        result = await match.run()

        # Store result
        match_results[match_id] = result

        # Archive it
        record = record_from_match_result(result)
        await archive.save(record)

        # Send game end message
        await manager.broadcast(
            match_id,
            {
                "type": "game_end",
                "match_id": match_id,
                "winner": str(result.winner) if result.winner else None,
                "interrupted": result.interrupted,
                "error": result.error,
                "ended_at": result.ended_at.isoformat(),
            },
        )

    except Exception as e:
        # Handle unexpected errors
        await manager.broadcast(
            match_id,
            {
                "type": "error",
                "match_id": match_id,
                "error": str(e),
            },
        )
    finally:
        # Clean up
        if match_id in running_matches:
            del running_matches[match_id]


# REST API Endpoints


@app.post("/api/matches", response_model=MatchCreateResponse)
async def create_match(config: MatchConfig):
    """Start a new match with configured agents."""
    try:
        # Create agents
        agents = {}
        for role_name, agent_config in [
            ("RED_SPY", config.red_spy),
            ("RED_GUESS", config.red_guesser),
            ("BLUE_SPY", config.blue_spy),
            ("BLUE_GUESS", config.blue_guesser),
        ]:
            if agent_config.model == "random":
                agents[role_name] = RandomAgent(role_name)
            else:
                base_url = get_base_url(agent_config.provider, agent_config.base_url)
                api_key = get_api_key(agent_config.provider)

                agents[role_name] = LLMAgent(
                    model=agent_config.model,
                    api_base=base_url,
                    api_key=api_key,
                    provider=agent_config.provider,
                    timeout=agent_config.timeout,
                    transcript_window=agent_config.transcript_window,
                    use_tool_calls=agent_config.use_tool_calls,
                )

        # Create game
        game = CodenamesGame(theme=config.theme, clue_rules=config.clue_rules)

        # Create match
        match = Match(game=game, agents=agents)
        match_id = match.match_id

        # Set up turn callback for live updates
        async def on_turn_callback(turn, state):
            await manager.broadcast(
                match_id,
                {
                    "type": "turn",
                    "turn_number": len(match._transcript),
                    "role": str(turn.role),
                    "content": turn.content,
                    "thinking": turn.thinking,
                    "state": {
                        # Use the game's own accessor — avoids enum/string
                        # mismatch bugs (prior version compared CardType enum
                        # to the string "RED"/"BLUE" and always got 0).
                        "red_remaining": state.remaining_for_team(Team.RED),
                        "blue_remaining": state.remaining_for_team(Team.BLUE),
                        "consecutive_passes": state.consecutive_passes,
                        # `revealed` is dict[str, CardType]; json.dumps can't
                        # serialize Enum, so send the card type names. This
                        # matches how `CodenamesGame.visible_state()` already
                        # serializes it on the REST side. Without this, the
                        # broadcast crashes on the first reveal — latent bug
                        # that only surfaced in matches with a live WS client
                        # (random matches finished before any client could
                        # connect, and the test harnesses skip the server).
                        "revealed": {w: t.name for w, t in state.revealed.items()},
                        "words": state.words,
                        # `.name` gives "BLUE" / "SPYMASTER"; plain str() on
                        # an Enum gives "Team.BLUE" / "Phase.SPYMASTER".
                        "current_team": state.current_team.name,
                        "current_phase": state.phase.name,
                    },
                },
            )

        match.on_turn = on_turn_callback

        # game_start broadcast fires from the first on_state_change call,
        # which Match invokes with its real initial state before turn 1.
        # Before this change, game_start was sent from run_match_with_callbacks
        # with no board info at all, so the frontend had to wait for the
        # first `turn` message just to learn the 25 words. We do NOT include
        # assignments — that would leak the key to spectators. Clients fetch
        # the key from the archive endpoint after the game ends.
        game_start_sent = {"done": False}

        async def on_state_change_callback(state):
            if game_start_sent["done"]:
                return
            game_start_sent["done"] = True
            await manager.broadcast(
                match_id,
                {
                    "type": "game_start",
                    "match_id": match_id,
                    "started_at": datetime.now().isoformat(),
                    "board": {
                        "words": state.words,
                        "starting_team": state.current_team.name,
                        "red_remaining": state.remaining_for_team(Team.RED),
                        "blue_remaining": state.remaining_for_team(Team.BLUE),
                    },
                },
            )

        match.on_state_change = on_state_change_callback

        # Store match
        running_matches[match_id] = match

        # Start match in background
        asyncio.create_task(run_match_with_callbacks(match, match_id))

        return MatchCreateResponse(match_id=match_id, status="running")

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to start match: {str(e)}")


@app.get("/api/matches")
async def list_matches(limit: int = 20):
    """List recent matches from archive."""
    try:
        recent = await archive.list_recent(limit=limit)
        return recent
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list matches: {str(e)}")


@app.get("/api/matches/{match_id}")
async def get_match(match_id: str):
    """Get full game record for a match."""
    try:
        # First check if it's a running match
        if match_id in running_matches:
            match = running_matches[match_id]
            return {
                "match_id": match_id,
                "status": "running",
                "started_at": match._started_at.isoformat(),
                "turn_count": len(match._transcript),
            }

        # Then check completed matches in memory
        if match_id in match_results:
            result = match_results[match_id]
            record = record_from_match_result(result)
            return record.to_dict()

        # Finally check archive
        record = await archive.load(match_id)
        if record:
            return record.to_dict()

        raise HTTPException(status_code=404, detail="Match not found")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get match: {str(e)}"
        )


@app.post("/api/matches/{match_id}/analyze")
async def analyze_match(match_id: str, turn: int | None = None):
    """Run embedding analysis on a match (or a single turn).

    Results are cached per (match_id, turn_index, embedding_model).
    Subsequent calls return cached results without hitting the embedding API.

    Query params:
        turn: 0-based turn index to analyze a single clue turn.
              If omitted, analyzes all clue turns in the game.
    """
    from ..analysis import EmbeddingAnalyzer
    from dataclasses import asdict

    try:
        record = await archive.load(match_id)
        if not record:
            raise HTTPException(status_code=404, detail="Match not found")

        analyzer = EmbeddingAnalyzer()

        # Single turn — check cache first
        if turn is not None:
            cached = await archive.load_analysis(match_id, turn, analyzer.model)
            if cached:
                return {
                    "match_id": match_id,
                    "embedding_model": analyzer.model,
                    "clues": [cached],
                    "cached": True,
                }

        # Run analysis (full game or single turn)
        result = await analyzer.analyze_game(
            match_id=match_id,
            board_words=record.initial_state["words"],
            assignments=record.initial_state["assignments"],
            transcript=record.transcript,
            turn_index=turn,
        )

        # Cache each clue analysis
        # We need the turn indices — find them from the transcript
        clue_turn_indices = []
        for i, t in enumerate(record.transcript):
            if turn is not None and i != turn:
                continue
            if "SPY" in t["role"] and t["content"].split()[0] not in ("PASS", "FORFEIT"):
                clue_turn_indices.append(i)

        serialized_clues = []
        for clue_analysis, turn_idx in zip(result.clues, clue_turn_indices):
            clue_dict = asdict(clue_analysis)
            await archive.save_analysis(match_id, turn_idx, analyzer.model, clue_dict)
            serialized_clues.append(clue_dict)

        return {
            "match_id": result.match_id,
            "embedding_model": result.embedding_model,
            "clues": serialized_clues,
            "cached": False,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Analysis failed: {str(e)}"
        )


@app.get("/api/matches/running/list")
async def list_running_matches():
    """List currently running matches."""
    return [
        {
            "match_id": match_id,
            "started_at": match._started_at.isoformat(),
            "turn_count": len(match._transcript),
        }
        for match_id, match in running_matches.items()
    ]


# WebSocket endpoint
@app.websocket("/api/matches/{match_id}/live")
async def websocket_endpoint(websocket: WebSocket, match_id: str):
    """WebSocket endpoint for live match updates."""
    await manager.connect(websocket, match_id)

    try:
        # Send initial state if match is running
        if match_id in running_matches:
            match = running_matches[match_id]
            await websocket.send_json(
                {
                    "type": "connected",
                    "match_id": match_id,
                    "status": "running",
                    "turn_count": len(match._transcript),
                }
            )
        elif match_id in match_results or await archive.load(match_id):
            await websocket.send_json(
                {
                    "type": "connected",
                    "match_id": match_id,
                    "status": "completed",
                    "message": "Match already completed. Loading from archive.",
                }
            )
        else:
            await websocket.send_json(
                {
                    "type": "error",
                    "error": "Match not found",
                }
            )
            return

        # Keep connection alive until client disconnects
        while True:
            # Just listen for pings/messages to detect disconnect
            try:
                await websocket.receive_text()
            except WebSocketDisconnect:
                break

    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(websocket, match_id)


# Static file serving
static_dir = Path(__file__).parent.parent.parent.parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/", response_class=HTMLResponse)
async def read_root():
    """Serve the archive browser page."""
    index_path = static_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return HTMLResponse("<h1>Codenames v2 API</h1><p>Frontend not yet configured.</p>")


@app.get("/live/{match_id}", response_class=HTMLResponse)
async def read_live(match_id: str):
    """Serve the live game viewer page."""
    live_path = static_dir / "live.html"
    if live_path.exists():
        return FileResponse(live_path)
    return HTMLResponse(f"<h1>Live Match: {match_id}</h1><p>Frontend not yet configured.</p>")
