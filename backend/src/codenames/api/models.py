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


class MatchConfig(BaseModel):
    """Configuration for starting a new match."""

    red_spy: AgentConfig
    red_guesser: AgentConfig
    blue_spy: AgentConfig
    blue_guesser: AgentConfig
    theme: str = Field(default="default", description="Word list theme")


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
