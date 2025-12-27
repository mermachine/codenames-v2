"""WebSocket connection manager for live game updates."""

import asyncio
from typing import Dict, Set
from fastapi import WebSocket, WebSocketDisconnect


class ConnectionManager:
    """Manages WebSocket connections for live match updates."""

    def __init__(self):
        # match_id -> set of connected WebSocket clients
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, match_id: str):
        """Accept a new WebSocket connection for a match."""
        await websocket.accept()
        async with self._lock:
            if match_id not in self.active_connections:
                self.active_connections[match_id] = set()
            self.active_connections[match_id].add(websocket)

    async def disconnect(self, websocket: WebSocket, match_id: str):
        """Remove a WebSocket connection."""
        async with self._lock:
            if match_id in self.active_connections:
                self.active_connections[match_id].discard(websocket)
                if not self.active_connections[match_id]:
                    del self.active_connections[match_id]

    async def broadcast(self, match_id: str, message: dict):
        """Broadcast a message to all clients watching a match."""
        async with self._lock:
            if match_id not in self.active_connections:
                return

            # Make a copy to avoid modification during iteration
            connections = list(self.active_connections[match_id])

        # Send to all connections (outside lock to avoid blocking)
        disconnected = []
        for connection in connections:
            try:
                await connection.send_json(message)
            except WebSocketDisconnect:
                disconnected.append(connection)
            except RuntimeError:
                # Connection already closed
                disconnected.append(connection)

        # Clean up disconnected clients
        if disconnected:
            async with self._lock:
                if match_id in self.active_connections:
                    for conn in disconnected:
                        self.active_connections[match_id].discard(conn)
                    if not self.active_connections[match_id]:
                        del self.active_connections[match_id]


# Global connection manager instance
manager = ConnectionManager()
