"""LLM-based agent implementation."""

import asyncio
import json as json_mod
import re
import httpx
from dataclasses import dataclass

from .protocol import Agent, Turn
from ..game import CodenamesRole, SpymasterAction, GuesserAction
from ..prompts import load as load_prompt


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

    # Native reasoning opt-in. When True, we enable provider-specific
    # thinking/reasoning channels (Anthropic extended thinking, OpenAI
    # reasoning_effort). Only set this for models that actually support it
    # — the API will reject otherwise. The reasoning scaffold in the prompt
    # is independent and always on, so non-reasoners still reason in prose.
    #
    # Caveat: enabling this on Anthropic forces temperature=1 and bumps
    # max_tokens to make room for the thinking budget. Your `temperature`
    # field will be silently overridden on those calls.
    extended_thinking: bool = False
    thinking_budget: int = 2000  # tokens, used only when extended_thinking=True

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
            transcript_text += "\n" + load_prompt("admin_error", last_error=last_error)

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

        prompt = load_prompt(
            "system_base",
            team=team,
            role_name=role_name,
            board_display=board_display,
            red_remaining=visible_state["red_remaining"],
            blue_remaining=visible_state["blue_remaining"],
        )

        waiting_guesser = not role.is_spymaster and not visible_state.get("current_clue")

        if role.is_spymaster:
            key = visible_state.get("key", {})
            key_display = ", ".join(
                f"{w}={t}" for w, t in sorted(key.items(), key=lambda x: x[1])
            )
            template = "spymaster_tool" if self.use_tool_calls else "spymaster_text"
            prompt += "\n" + load_prompt(template, key_display=key_display, team=team)
        elif not waiting_guesser:
            template = "guesser_tool" if self.use_tool_calls else "guesser_text"
            prompt += "\n" + load_prompt(
                template,
                current_clue=visible_state["current_clue"],
                guesses_remaining=visible_state["guesses_remaining"],
            )
        else:
            prompt += "\n" + load_prompt("guesser_waiting")

        # Reasoning scaffold: always included unless the guesser is waiting
        # for a clue (nothing to reason about yet). Native reasoners and
        # prose-reasoners both benefit — the scaffold gives them a structure
        # to work through, in their thinking channel or in prose respectively.
        if not waiting_guesser:
            scaffold = "spymaster_reasoning" if role.is_spymaster else "guesser_reasoning"
            prompt += "\n" + load_prompt(scaffold)

        prompt += "\n" + load_prompt("admin_footer")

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

        # Anthropic extended thinking requires temperature=1 and max_tokens
        # greater than the thinking budget. We honor those constraints
        # silently when extended_thinking is enabled.
        if self.extended_thinking:
            max_tokens = self.thinking_budget + 1024
            temperature = 1.0
        else:
            max_tokens = 1024
            temperature = self.temperature

        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": prompt["system"],
            "messages": [{"role": "user", "content": prompt["user"]}],
        }

        if self.extended_thinking:
            body["thinking"] = {
                "type": "enabled",
                "budget_tokens": self.thinking_budget,
            }

        if self.use_tool_calls and role is not None:
            tool = SPYMASTER_TOOL if role.is_spymaster else GUESSER_TOOL
            body["tools"] = [tool]
            # Always "any": the model must call a tool, but may emit text/thinking
            # blocks first. Forced-specific ({"type": "tool"}) would structurally
            # prevent the reasoning we ask for in prompted mode, and Anthropic
            # disallows it entirely with extended thinking.
            body["tool_choice"] = {"type": "any"}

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

        # Scan response blocks: thinking (native), text (fallback + legacy
        # <thinking> tags), tool_use.
        thinking_text = None
        tool_input = None
        for block in data.get("content", []):
            btype = block.get("type")
            if btype == "thinking":
                # Native extended-thinking block — capture for spymaster log.
                native_thought = block.get("thinking", "")
                if native_thought and role and role.is_spymaster:
                    self.thinking_log.append(native_thought)
            elif btype == "text":
                text = block["text"]
                # Legacy: some models still emit <thinking> tags in text.
                t = self._extract_thinking(text)
                if t and role and role.is_spymaster:
                    self.thinking_log.append(t)
                    thinking_text = t
                if tool_input is None:
                    # Keep text as fallback if no tool call
                    thinking_text = text
            elif btype == "tool_use":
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

        if self.extended_thinking:
            # Map budget tokens to OpenAI-style effort levels. o-series and
            # most reasoning models on OpenRouter accept `reasoning_effort`.
            if self.thinking_budget >= 4000:
                body["reasoning_effort"] = "high"
            elif self.thinking_budget >= 1500:
                body["reasoning_effort"] = "medium"
            else:
                body["reasoning_effort"] = "low"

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
            # "required" means "must call some tool" — the OpenAI equivalent of
            # Anthropic's "any". Leaves room for reasoning text before the call.
            body["tool_choice"] = "required"

        response = await self.client.post(
            f"{self.api_base}/chat/completions",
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

        # Capture native reasoning traces. OpenRouter exposes these for
        # reasoning models (DeepSeek-R1, Gemini thinking, o-series via OR)
        # in a non-standard `reasoning` field. OpenAI direct doesn't return
        # them at all, so this is a no-op there.
        native_reasoning = msg.get("reasoning")
        if native_reasoning and role is not None:
            self.thinking_log.append(native_reasoning)

        # Capture any prose the model emitted alongside the tool call. Many
        # OpenAI-compatible models will produce scaffold reasoning here even
        # when `tool_choice="required"`. For native reasoners, `content` is
        # usually empty (their reasoning went to the field above), so this
        # branch only fires for prose-reasoners — the two paths don't double-
        # count in practice.
        content = msg.get("content") or ""
        if content and role is not None and not native_reasoning:
            self.thinking_log.append(content.strip())

        if msg.get("tool_calls"):
            return json_mod.loads(msg["tool_calls"][0]["function"]["arguments"])

        return content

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
