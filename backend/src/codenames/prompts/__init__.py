"""Prompt template loader.

Reads markdown templates from this directory and formats them with
runtime variables. Templates use Python str.format() placeholders.
"""

from pathlib import Path

_PROMPT_DIR = Path(__file__).parent
_cache: dict[str, str] = {}


def load(name: str, **kwargs) -> str:
    """Load a prompt template and format it with the given variables.

    Args:
        name: Template name without extension (e.g. "system_base").
        **kwargs: Variables to interpolate into the template.

    Returns:
        The formatted prompt string.
    """
    if name not in _cache:
        path = _PROMPT_DIR / f"{name}.md"
        _cache[name] = path.read_text()
    template = _cache[name]
    return template.format(**kwargs) if kwargs else template


def load_raw(name: str) -> str:
    """Load a prompt template without formatting (for inspection/testing)."""
    if name not in _cache:
        path = _PROMPT_DIR / f"{name}.md"
        _cache[name] = path.read_text()
    return _cache[name]
