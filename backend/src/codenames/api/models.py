"""Pydantic models for API requests and responses."""

from pydantic import BaseModel, Field
from datetime import datetime


class AgentConfig(BaseModel):
    """Configuration for a single agent."""

    model: str = Field(..., description="Model name (e.g., 'claude-3-5-haiku-20241022')")
    provider: str = Field(
        default="anthropic",
        description="Provider name: 'anthropic', 'openai', or 'openrouter'",
    )
    base_url: str | None = Field(
        default=None, description="Optional custom base URL for API"
    )
    timeout: float = Field(default=60.0, description="API call timeout in seconds")
    transcript_window: int | None = Field(
        default=20, description="Transcript window size (None = full transcript)"
    )
    use_tool_calls: bool = Field(
        default=True, description="Use structured output via tool calling"
    )


class MatchConfig(BaseModel):
    """Configuration for starting a new match."""

    red_spy: AgentConfig
    red_guesser: AgentConfig
    blue_spy: AgentConfig
    blue_guesser: AgentConfig
    theme: str = Field(default="default", description="Word list theme")
    clue_rules: str = Field(
        default="monitor",
        description="Clue validation mode: 'strict', 'monitor', or 'off'",
    )


class MatchStatus(BaseModel):
    """Status of a running or completed match."""

    match_id: str
    status: str  # "running", "completed", "error"
    started_at: datetime
    turn_count: int = 0
    winner: str | None = None


class MatchCreateResponse(BaseModel):
    """Response when creating a new match."""

    match_id: str
    status: str = "running"


class ErrorResponse(BaseModel):
    """Error response."""

    error: str
    detail: str | None = None
