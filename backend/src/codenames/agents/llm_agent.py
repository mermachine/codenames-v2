"""LLM-based agent implementation."""

import re
import httpx
from dataclasses import dataclass

from .protocol import Agent, Turn
from ..game import CodenamesRole, SpymasterAction, GuesserAction


@dataclass
class LLMAgent:
    """An agent powered by an LLM API."""

    model: str  # e.g. "claude-sonnet-4-20250514", "gpt-4o"
    api_key: str
    api_base: str = "https://api.anthropic.com"  # or openai, etc.
    temperature: float = 0.7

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
            self.client = httpx.AsyncClient(timeout=60.0)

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

        response = await self._call_api(prompt)

        # Extract thinking if present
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

        # Format transcript as labeled dialogue
        transcript_lines = []
        for turn in transcript:
            transcript_lines.append(f"[{turn.role}]: {turn.content}")

        transcript_text = "\n".join(transcript_lines)

        # Add trailing turn marker for completion
        if last_error:
            # Inject error feedback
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

As SPYMASTER, give a one-word clue followed by a number indicating how many words relate to your clue.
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

As GUESSER, guess a word from the board that matches the clue, or say PASS to end your turn.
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

    async def _call_api(self, prompt: dict) -> str:
        """Call the LLM API."""
        # Detect API type from base URL
        if "anthropic" in self.api_base:
            return await self._call_anthropic(prompt)
        elif "openai" in self.api_base or "openrouter" in self.api_base:
            return await self._call_openai(prompt)
        else:
            raise ValueError(f"Unknown API base: {self.api_base}")

    async def _call_anthropic(self, prompt: dict) -> str:
        """Call Anthropic API."""
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=60.0)

        response = await self.client.post(
            f"{self.api_base}/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": self.model,
                "max_tokens": 1024,
                "temperature": self.temperature,
                "system": prompt["system"],
                "messages": [{"role": "user", "content": prompt["user"]}],
            },
            timeout=60.0,
        )
        response.raise_for_status()
        data = response.json()
        return data["content"][0]["text"]

    async def _call_openai(self, prompt: dict) -> str:
        """Call OpenAI-compatible API."""
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=60.0)

        response = await self.client.post(
            f"{self.api_base}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "temperature": self.temperature,
                "messages": [
                    {"role": "system", "content": prompt["system"]},
                    {"role": "user", "content": prompt["user"]},
                ],
            },
            timeout=60.0,
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]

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

    async def receive_admin_message(self, message: str) -> None:
        """Receive admin message - just log it for now."""
        # In a full implementation, this would be injected into the next prompt
        pass
