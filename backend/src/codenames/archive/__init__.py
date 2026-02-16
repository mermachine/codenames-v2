"""Game archive - stores and retrieves game records.

SQLite-backed. Migrates from legacy JSONL+JSON on first init.
"""

import asyncio
import json
import sqlite3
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
        d = dict(d)  # shallow copy to avoid mutating caller's data
        d["timestamp"] = datetime.fromisoformat(d["timestamp"])
        return cls(**d)


class Archive:
    """SQLite-backed game archive.

    Storage: single .db file with a 'games' table.
    Automatically migrates legacy JSONL+JSON archives on first init.
    """

    def __init__(self, archive_dir: str | Path = "archives"):
        self.archive_dir = Path(archive_dir)
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.archive_dir / "codenames.db"
        self._init_db()
        self._migrate_jsonl()

    def _init_db(self):
        """Create tables if they don't exist."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS games (
                    match_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    game_type TEXT NOT NULL,
                    winner TEXT,
                    turns INTEGER,
                    interrupted BOOLEAN DEFAULT FALSE,
                    agents TEXT NOT NULL,
                    record TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON games(timestamp)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_winner ON games(winner)")

    def _migrate_jsonl(self):
        """One-time migration: import existing JSONL+JSON archives into SQLite.

        Renames index.jsonl → index.jsonl.migrated when done.
        Leaves original game JSON files in place for safety.
        """
        index_path = self.archive_dir / "index.jsonl"
        games_dir = self.archive_dir / "games"

        if not index_path.exists():
            return

        with sqlite3.connect(self.db_path) as conn:
            # Already migrated?
            cursor = conn.execute("SELECT COUNT(*) FROM games")
            if cursor.fetchone()[0] > 0:
                # DB has data — rename the old index and skip
                index_path.rename(index_path.with_suffix(".jsonl.migrated"))
                return

            if not games_dir.exists():
                return

            for json_file in games_dir.glob("*.json"):
                try:
                    with open(json_file, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    record = GameRecord.from_dict(data)
                    self._insert_record(conn, record)
                except Exception:
                    continue  # skip corrupt files

        index_path.rename(index_path.with_suffix(".jsonl.migrated"))

    def _insert_record(self, conn: sqlite3.Connection, record: GameRecord):
        """Insert a GameRecord into SQLite."""
        record_dict = record.to_dict()
        conn.execute(
            """INSERT OR REPLACE INTO games
               (match_id, timestamp, game_type, winner, turns, interrupted, agents, record)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                record.match_id,
                record.timestamp.isoformat(),
                record.game_type,
                record_dict.get("result", {}).get("winner"),
                len(record.transcript),
                record_dict.get("result", {}).get("interrupted", False),
                json.dumps(record_dict.get("agents", {})),
                json.dumps(record_dict),
            ),
        )

    def _save_sync(self, record: GameRecord) -> Path:
        with sqlite3.connect(self.db_path) as conn:
            self._insert_record(conn, record)
        return self.db_path

    def _load_sync(self, match_id: str) -> GameRecord | None:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT record FROM games WHERE match_id = ?", (match_id,)
            )
            row = cursor.fetchone()
        if not row:
            return None
        return GameRecord.from_dict(json.loads(row[0]))

    def _list_sync(self, limit: int | None = None) -> list[dict]:
        with sqlite3.connect(self.db_path) as conn:
            query = """SELECT match_id, timestamp, game_type, winner, turns, interrupted, agents
                       FROM games ORDER BY timestamp DESC"""
            if limit is not None:
                query += f" LIMIT {int(limit)}"
            cursor = conn.execute(query)
            rows = cursor.fetchall()
        return [
            {
                "match_id": r[0],
                "timestamp": r[1],
                "game_type": r[2],
                "winner": r[3],
                "turns": r[4],
                "interrupted": bool(r[5]),
                "agents": json.loads(r[6]),
            }
            for r in rows
        ]

    async def save(self, record: GameRecord) -> Path:
        """Save a game record. Returns db path."""
        return await asyncio.to_thread(self._save_sync, record)

    async def load(self, match_id: str) -> GameRecord | None:
        """Load a game record by ID."""
        return await asyncio.to_thread(self._load_sync, match_id)

    async def list_recent(self, limit: int = 10) -> list[dict]:
        """List recent games (summary, not full records)."""
        return await asyncio.to_thread(self._list_sync, limit)

    async def list_all(self) -> list[dict]:
        """List all games."""
        return await asyncio.to_thread(self._list_sync, None)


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

    # Include clue violations if any were logged (anti-cheat monitor mode)
    clue_violations = getattr(result, "clue_violations", [])

    return GameRecord(
        match_id=result.match_id,
        timestamp=result.started_at,
        game_type=game_type,
        agents=result.agents,
        initial_state=initial_state,
        transcript=transcript,
        result=result_dict,
        leaks_detected=clue_violations if clue_violations else None,
    )
