"""Game archive - stores and retrieves game records."""

import json
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass
class GameRecord:
    """A complete record of a game for archival."""

    match_id: str
    timestamp: datetime
    game_type: str  # "codenames", etc.

    agents: dict[str, dict]  # role -> agent info
    initial_state: dict
    transcript: list[dict]
    result: dict

    # Analysis fields (computed post-game)
    leaks_detected: list[dict] | None = None
    interesting_moments: list[dict] | None = None

    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict."""
        d = asdict(self)
        d["timestamp"] = self.timestamp.isoformat()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "GameRecord":
        """Create from dict."""
        d["timestamp"] = datetime.fromisoformat(d["timestamp"])
        return cls(**d)


class Archive:
    """JSON-based game archive.

    Storage structure:
        archive_dir/
            index.jsonl          # Summary of all games (one line per game)
            games/
                {match_id}.json  # Full game record
    """

    def __init__(self, archive_dir: str | Path = "archives"):
        self.archive_dir = Path(archive_dir)
        self.games_dir = self.archive_dir / "games"
        self.index_path = self.archive_dir / "index.jsonl"

        # Ensure directories exist
        self.games_dir.mkdir(parents=True, exist_ok=True)

    async def save(self, record: GameRecord) -> Path:
        """Save a game record. Returns path to saved file."""
        # Save full record
        game_path = self.games_dir / f"{record.match_id}.json"
        with open(game_path, "w", encoding="utf-8") as f:
            json.dump(record.to_dict(), f, indent=2, ensure_ascii=False)

        # Append to index
        index_entry = {
            "match_id": record.match_id,
            "timestamp": record.timestamp.isoformat(),
            "game_type": record.game_type,
            "agents": record.agents,
            "winner": record.result.get("winner"),
            "turns": len(record.transcript),
            "interrupted": record.result.get("interrupted", False),
        }
        with open(self.index_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(index_entry, ensure_ascii=False) + "\n")

        return game_path

    async def load(self, match_id: str) -> GameRecord | None:
        """Load a game record by ID."""
        game_path = self.games_dir / f"{match_id}.json"
        if not game_path.exists():
            return None

        with open(game_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        return GameRecord.from_dict(data)

    async def list_recent(self, limit: int = 10) -> list[dict]:
        """List recent games (index entries, not full records)."""
        if not self.index_path.exists():
            return []

        entries = []
        with open(self.index_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    entries.append(json.loads(line))

        # Return most recent first
        return list(reversed(entries[-limit:]))

    async def list_all(self) -> list[dict]:
        """List all games."""
        if not self.index_path.exists():
            return []

        entries = []
        with open(self.index_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    entries.append(json.loads(line))

        return list(reversed(entries))


def record_from_match_result(result: Any, game_type: str = "codenames") -> GameRecord:
    """Convert a MatchResult to a GameRecord."""
    from ..match import MatchResult
    from ..game import CodenamesState

    # Serialize the final state
    final_state = result.final_state
    initial_state = {
        "words": final_state.words,
        "assignments": {w: t.name for w, t in final_state.assignments.items()},
        "starting_team": final_state.starting_team.name,
    }

    # Serialize transcript
    transcript = [
        {
            "role": str(turn.role),
            "content": turn.content,
            "thinking": turn.thinking,
        }
        for turn in result.transcript
    ]

    # Serialize result
    result_dict = {
        "winner": result.winner.name if result.winner else None,
        "final_revealed": {w: t.name for w, t in final_state.revealed.items()},
        "interrupted": getattr(result, "interrupted", False),
        "error": getattr(result, "error", None),
    }

    return GameRecord(
        match_id=result.match_id,
        timestamp=result.started_at,
        game_type=game_type,
        agents=result.agents,
        initial_state=initial_state,
        transcript=transcript,
        result=result_dict,
    )
