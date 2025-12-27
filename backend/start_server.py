"""Quick server starter for development."""

import subprocess
import sys

if __name__ == "__main__":
    print("Starting Codenames v2 server...")
    print("Access the UI at: http://localhost:8000")
    print("Press Ctrl+C to stop the server\n")

    try:
        subprocess.run([
            "uv", "run", "python", "main.py"
        ])
    except KeyboardInterrupt:
        print("\n\nServer stopped.")
        sys.exit(0)
