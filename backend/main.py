"""Codenames v2 backend server entrypoint."""

import uvicorn


def main():
    """Start the FastAPI server."""
    uvicorn.run(
        "src.codenames.api.server:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )


if __name__ == "__main__":
    main()
