"""Export archived games from codenames.db to static JSON for the replay viewer.

Reads the SQLite archive (read-only) and writes:

    site/data/index.json           — game list with metadata
    site/data/games/<match_id>.json — full game record + merged per-turn analyses

The generated JSON is committed to the repo: it *is* the content of the
static site (GitHub Pages serves it with zero keys and zero backend).

Usage:
    python3 backend/export_archives.py            # export everything
    python3 backend/export_archives.py --db PATH --out DIR

Games whose transcript has fewer than MIN_TURNS entries (no complete
clue → guess exchange) are skipped; there is nothing to replay.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = REPO_ROOT / "backend" / "archives" / "codenames.db"
DEFAULT_OUT = REPO_ROOT / "site" / "data"

# Minimum transcript entries for a game to be worth replaying
# (1 = a lone clue with no guesses; 0 = setup-only records).
MIN_TURNS = 2

# Editorial pick, surfaced as the "start here" game on the site.
# 9624c3cf: complete Claude Haiku vs Mistral match — coherent semantic
# clues on both sides, and a dramatic ending (BLUE clues LUMINOUS and
# its own guesser flips SUN, the assassin). Every turn renders cleanly.
FEATURED_MATCH_ID = "9624c3cf-636f-4630-a863-50de18516a2a"

CLUE_RE = re.compile(r"^(.+?),\s*(\d+)\s*$")


def parse_clue(content: str) -> tuple[str, int] | None:
    """Parse a spymaster turn's content like 'ARROW, 2' -> ('ARROW', 2)."""
    m = CLUE_RE.match(content.strip())
    if not m:
        return None
    return m.group(1).strip().upper(), int(m.group(2))


def summarize(record: dict, analyses_turns: list[int]) -> dict:
    """Build the index entry for one game."""
    transcript = record.get("transcript") or []
    result = record.get("result") or {}
    clue_turns = [t for t in transcript if t.get("role", "").endswith("_SPY")]
    return {
        "match_id": record["match_id"],
        "timestamp": record.get("timestamp"),
        "agents": record.get("agents") or {},
        "winner": result.get("winner"),
        "interrupted": bool(result.get("interrupted")),
        "turns": len(transcript),
        "clues": len(clue_turns),
        "starting_team": (record.get("initial_state") or {}).get("starting_team"),
        "has_thinking": any(t.get("thinking") for t in transcript),
        "analyses_turns": analyses_turns,
    }


def export(db_path: Path, out_dir: Path) -> None:
    # mode=ro: the archive is the source of truth; never open it writable here.
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        games = con.execute(
            "SELECT match_id, record FROM games ORDER BY timestamp"
        ).fetchall()
        analysis_rows = con.execute(
            "SELECT match_id, turn_index, embedding_model, analysis FROM analyses"
        ).fetchall()
    finally:
        con.close()

    # match_id -> {turn_index: analysis dict}
    analyses: dict[str, dict[int, dict]] = {}
    for match_id, turn_index, embedding_model, blob in analysis_rows:
        entry = json.loads(blob)
        entry.setdefault("embedding_model", embedding_model)
        analyses.setdefault(match_id, {})[turn_index] = entry

    games_dir = out_dir / "games"
    games_dir.mkdir(parents=True, exist_ok=True)

    index_entries = []
    skipped = []
    for match_id, record_blob in games:
        record = json.loads(record_blob)
        transcript = record.get("transcript") or []
        if len(transcript) < MIN_TURNS:
            skipped.append((match_id, len(transcript)))
            continue

        game_analyses = analyses.get(match_id, {})
        # JSON object keys are strings; keep turn indices as strings, sorted.
        record["analyses"] = {
            str(idx): game_analyses[idx] for idx in sorted(game_analyses)
        }

        game_path = games_dir / f"{match_id}.json"
        game_path.write_text(
            json.dumps(record, indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        index_entries.append(summarize(record, sorted(game_analyses)))

    # Newest first for the site's game list.
    index_entries.sort(key=lambda e: e.get("timestamp") or "", reverse=True)

    featured = FEATURED_MATCH_ID if any(
        e["match_id"] == FEATURED_MATCH_ID for e in index_entries
    ) else None

    index = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "featured": featured,
        "games": index_entries,
    }
    (out_dir / "index.json").write_text(
        json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"Exported {len(index_entries)} games -> {out_dir}")
    if featured is None:
        print(f"WARNING: featured match {FEATURED_MATCH_ID} not in export")
    for match_id, n in skipped:
        print(f"Skipped {match_id} ({n} transcript turns)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    export(args.db, args.out)


if __name__ == "__main__":
    main()
