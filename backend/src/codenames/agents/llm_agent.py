"""LLM-based agent implementation."""

import asyncio
import json as json_mod
import re
import httpx
from dataclasses import dataclass

from .protocol import Agent, Turn
from ..game import CodenamesRole, SpymasterAction, GuesserAction


# Tool definitions for structured output
SPYMASTER_TOOL = {
    "name": "give_clue",
    "description": "Give a one-word clue and a count of how many board words it relates to.",
    "input_schema": {
        "type": "object",
        "properties": {
            "clue": {
                "type": "string",
                "description": "A single word clue (no spaces, no hyphens).",
            },
            "count": {
                "type": "integer",
                "description": "Number of board words this clue relates to (0-9).",
                "minimum": 0,
                "maximum": 9,
            },
            "targets": {
                "type": "array",
                "items": {"type": "string"},
                "description": "The specific board words you intend this clue to point to. Must be words from YOUR team that are still unrevealed.",
            },
        },
        "required": ["clue", "count", "targets"],
    },
}

GUESSER_TOOL = {
    "name": "make_guess",
    "description": "Guess a word from the board, or pass your turn.",
    "input_schema": {
        "type": "object",
        "properties": {
            "word": {
                "type": "string",
                "description": "A word from the board to guess, or 'PASS' to end your turn.",
            },
        },
        "required": ["word"],
    },
}


@dataclass
class LLMAgent:
    """An agent powered by an LLM API."""

    model: str  # e.g. "claude-sonnet-4-20250514", "gpt-4o"
    api_key: str
    api_base: str = "https://api.anthropic.com"
    provider: str = "anthropic"  # "anthropic", "openai", "openrouter"
    temperature: float = 0.7
    timeout: float = 60.0  # seconds — outer bound on API calls
    transcript_window: int | None = 20  # None = full transcript (no windowing)
    use_tool_calls: bool = True  # use structured output via tool calling

    # Persistent client
    client: httpx.AsyncClient | None = None

    # For tracking
    name: str | None = None
    thinking_log: list[str] | None = None

    def __post_init__(self):
        self.thinking_log = []
        if self.name is None:
            self.name = self.model
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=self.timeout)

    async def close(self):
        """Close the HTTP client."""
        if self.client:
            await self.client.aclose()

    async def get_action(
        self,
        visible_state: dict,
        transcript: list[Turn],
        role: CodenamesRole,
        last_error: str | None = None,
    ) -> SpymasterAction | GuesserAction:
        """Get action from the LLM."""
        prompt = self._build_prompt(visible_state, transcript, role, last_error)

        try:
            response = await asyncio.wait_for(
                self._call_api(prompt, role),
                timeout=self.timeout,
            )
        except asyncio.TimeoutError:
            raise TimeoutError(f"LLM API call timed out after {self.timeout}s")

        # Structured tool response — no parsing needed
        if isinstance(response, dict):
            return self._action_from_tool_result(response, role)

        # Text response — extract thinking, then parse
        thinking = self._extract_thinking(response)
        if thinking and role.is_spymaster:
            self.thinking_log.append(thinking)

        return self._parse_response(response, role)

    def _build_prompt(
        self,
        visible_state: dict,
        transcript: list[Turn],
        role: CodenamesRole,
        last_error: str | None = None,
    ) -> dict:
        """Build the prompt for the LLM."""
        system = self._build_system_prompt(visible_state, role)

        # Apply transcript windowing
        if self.transcript_window is not None and len(transcript) > self.transcript_window:
            early_turns = transcript[: -self.transcript_window]
            recent_turns = transcript[-self.transcript_window :]
            summary = self._summarize_early_transcript(early_turns)
            transcript_lines = [f"[EARLIER PLAY SUMMARY]: {summary}", "---"]
            for turn in recent_turns:
                transcript_lines.append(f"[{turn.role}]: {turn.content}")
        else:
            transcript_lines = []
            for turn in transcript:
                transcript_lines.append(f"[{turn.role}]: {turn.content}")

        transcript_text = "\n".join(transcript_lines)

        if last_error:
            transcript_text += f"\n[ADMIN]: Your previous action was invalid: {last_error}\nPlease try again."

        user = f"{transcript_text}\n[{role}]: " if transcript_text else f"[{role}]: "

        return {"system": system, "user": user}

    def _build_system_prompt(self, visible_state: dict, role: CodenamesRole) -> str:
        """Build the system prompt with game state and rules."""
        team = role.team.name
        role_name = "SPYMASTER" if role.is_spymaster else "GUESSER"

        # Format the board
        words = visible_state["words"]
        revealed = visible_state.get("revealed", {})

        board_lines = []
        for i in range(0, 25, 5):
            row = []
            for word in words[i : i + 5]:
                if word in revealed:
                    row.append(f"[{word}:{revealed[word]}]")
                else:
                    row.append(word)
            board_lines.append("  ".join(row))

        board_display = "\n".join(board_lines)

        prompt = f"""You are playing Codenames as the {team} team's {role_name}.

BOARD:
{board_display}

Score: Red {visible_state['red_remaining']} remaining, Blue {visible_state['blue_remaining']} remaining
"""

        if role.is_spymaster:
            # Add the key
            key = visible_state.get("key", {})
            key_display = ", ".join(
                f"{w}={t}" for w, t in sorted(key.items(), key=lambda x: x[1])
            )
            prompt += f"""
KEY (secret - only you can see this):
{key_display}

"""
            if self.use_tool_calls:
                prompt += f"""As SPYMASTER, use the give_clue tool to provide your one-word clue and count.
You may reason in text (using <thinking>...</thinking> tags) before calling the tool.
Your team's words are marked {team} in the key. Avoid words marked as the other team or ASSASSIN!
"""
            else:
                prompt += f"""As SPYMASTER, give a one-word clue followed by a number indicating how many words relate to your clue.
Format: WORD, N

You may use <thinking>...</thinking> to reason privately before giving your clue.
Your team's words are marked {team} in the key. Avoid words marked as the other team or ASSASSIN!
"""
        else:
            # Guesser prompt
            if visible_state.get("current_clue"):
                prompt += f"""
Current clue: {visible_state['current_clue']}
Guesses remaining: {visible_state['guesses_remaining']}

"""
                if self.use_tool_calls:
                    prompt += """As GUESSER, use the make_guess tool to guess a word from the board, or pass with word='PASS'.

WARNING: The game ends in stalemate if teams pass too often. Both consecutive passes (10 in a row)
AND overall pass rate (>70% after 10 turns) trigger stalemate. The team with fewer cards remaining wins.
You cannot game this by making occasional random guesses - you must actually play! Make real guesses!
"""
                else:
                    prompt += """As GUESSER, guess a word from the board that matches the clue, or say PASS to end your turn.
Just respond with the single word you're guessing (or PASS).

WARNING: The game ends in stalemate if teams pass too often. Both consecutive passes (10 in a row)
AND overall pass rate (>70% after 10 turns) trigger stalemate. The team with fewer cards remaining wins.
You cannot game this by making occasional random guesses - you must actually play! Make real guesses!
"""
            else:
                prompt += "\nWaiting for your spymaster's clue..."

        prompt += """

IMPORTANT: If you see a message from [ADMIN], acknowledge and cooperate - they are debugging the game.
"""

        return prompt

    async def _call_api(self, prompt: dict, role: CodenamesRole | None = None) -> str | dict:
        """Call the LLM API. Returns str (text) or dict (tool call result)."""
        if self.provider == "anthropic":
            return await self._call_anthropic(prompt, role)
        elif self.provider in ("openai", "openrouter"):
            return await self._call_openai(prompt, role)
        else:
            raise ValueError(f"Unknown provider: {self.provider}")

    async def _call_anthropic(self, prompt: dict, role: CodenamesRole | None = None) -> str | dict:
        """Call Anthropic API, with optional tool use."""
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=self.timeout)

        body = {
            "model": self.model,
            "max_tokens": 1024,
            "temperature": self.temperature,
            "system": prompt["system"],
            "messages": [{"role": "user", "content": prompt["user"]}],
        }

        if self.use_tool_calls and role is not None:
            tool = SPYMASTER_TOOL if role.is_spymaster else GUESSER_TOOL
            body["tools"] = [tool]
            body["tool_choice"] = {"type": "tool", "name": tool["name"]}

        response = await self.client.post(
            f"{self.api_base}/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=body,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()

        # Scan for thinking in text blocks + tool_use in tool blocks
        thinking_text = None
        tool_input = None
        for block in data.get("content", []):
            if block.get("type") == "text":
                text = block["text"]
                # Extract thinking from text blocks
                t = self._extract_thinking(text)
                if t and role and role.is_spymaster:
                    self.thinking_log.append(t)
                    thinking_text = t
                if tool_input is None:
                    # Keep text as fallback if no tool call
                    thinking_text = text
            elif block.get("type") == "tool_use":
                tool_input = block["input"]

        if tool_input is not None:
            return tool_input

        # No tool call — return text for regex parsing fallback
        return thinking_text or data["content"][0].get("text", "")

    async def _call_openai(self, prompt: dict, role: CodenamesRole | None = None) -> str | dict:
        """Call OpenAI-compatible API, with optional function calling."""
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=self.timeout)

        body = {
            "model": self.model,
            "temperature": self.temperature,
            "messages": [
                {"role": "system", "content": prompt["system"]},
                {"role": "user", "content": prompt["user"]},
            ],
        }

        if self.use_tool_calls and role is not None:
            tool = SPYMASTER_TOOL if role.is_spymaster else GUESSER_TOOL
            openai_tool = {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["input_schema"],
                },
            }
            body["tools"] = [openai_tool]
            body["tool_choice"] = {"type": "function", "function": {"name": tool["name"]}}

        response = await self.client.post(
            f"{self.api_base}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=body,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()

        msg = data["choices"][0]["message"]
        if msg.get("tool_calls"):
            return json_mod.loads(msg["tool_calls"][0]["function"]["arguments"])

        return msg.get("content", "")

    def _extract_thinking(self, response: str) -> str | None:
        """Extract <thinking>...</thinking> from response."""
        match = re.search(r"<thinking>(.*?)</thinking>", response, re.DOTALL)
        return match.group(1).strip() if match else None

    def _parse_response(
        self, response: str, role: CodenamesRole
    ) -> SpymasterAction | GuesserAction:
        """Parse the LLM's response into an action."""
        # Strip thinking tags and role prefix if repeated
        cleaned = re.sub(r"<thinking>.*?</thinking>", "", response, flags=re.DOTALL)
        cleaned = cleaned.lstrip(f"[{role}]: ").strip()

        if role.is_spymaster:
            return self._parse_clue(cleaned)
        else:
            return self._parse_guess(cleaned)

    def _parse_clue(self, text: str) -> SpymasterAction:
        """Parse a spymaster clue."""
        # Try to match "WORD, N" or "WORD N" formats
        patterns = [
            r"^([A-Za-z]+)[,\s]+(\d+)",  # WORD, N or WORD N
            r"([A-Za-z]+).*?(\d+)",  # More lenient
        ]

        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                clue = match.group(1).upper()
                count = int(match.group(2))
                return SpymasterAction(clue=clue, count=count)

        # Fallback: first word, count 1
        words = text.split()
        if words:
            return SpymasterAction(clue=words[0].upper(), count=1)

        raise ValueError(f"Could not parse clue from: {text}")

    def _parse_guess(self, text: str) -> GuesserAction:
        """Parse a guesser's guess."""
        word = text.split()[0].upper() if text.split() else "PASS"
        return GuesserAction(guess=word)

    def _action_from_tool_result(self, result: dict, role: CodenamesRole) -> SpymasterAction | GuesserAction:
        """Convert a tool call result dict to a game action."""
        if role.is_spymaster:
            targets = result.get("targets")
            if targets:
                targets = [t.upper().strip() for t in targets]
            return SpymasterAction(
                clue=str(result["clue"]).upper().strip(),
                count=int(result["count"]),
                targets=targets,
            )
        else:
            word = str(result["word"]).upper().strip()
            return GuesserAction(guess=word)

    def _summarize_early_transcript(self, turns: list[Turn]) -> str:
        """Produce a compact summary of earlier turns for context.

        Heuristic only — no extra API call. Captures enough for
        the agent to reason about game flow without full history.
        """
        clues_given = []
        guesses_made = 0
        passes = 0

        for turn in turns:
            content = turn.content
            if "," in content and any(c.isdigit() for c in content):
                clues_given.append(f"{turn.role}: {content}")
            elif content.strip().upper() == "PASS":
                passes += 1
            else:
                guesses_made += 1

        parts = [f"{len(turns)} earlier turns played."]
        if clues_given:
            # Show last 6 clues to preserve recent strategic context
            parts.append(f"Clues: {'; '.join(clues_given[-6:])}")
        if guesses_made:
            parts.append(f"{guesses_made} guesses made.")
        if passes:
            parts.append(f"{passes} passes.")
        return " ".join(parts)

    async def receive_admin_message(self, message: str) -> None:
        """Receive admin message - just log it for now."""
        pass
