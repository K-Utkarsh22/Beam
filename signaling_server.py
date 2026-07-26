"""
WebRTC Signaling Server
------------------------
This server's ONLY job: help two browsers find each other and exchange
connection setup info. It does NOT touch any file data.

Flow:
1. Browser A connects, asks to "create" a room -> gets a room code
2. Browser B connects, sends "join" with that room code
3. Server pairs them up (stores which websocket belongs to which room)
4. From here on, server just forwards whatever messages A and B send
   to each other (this carries the SDP offer/answer + ICE candidates)
5. Once browsers establish a direct connection, they stop needing this
   server entirely for the actual file transfer.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import string
from typing import Any, Optional

import websockets

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("signaling_server")

HOST = "localhost"
PORT = 8765
ROOM_CODE_LENGTH = 6
ROOM_CODE_ALPHABET = string.ascii_uppercase + string.digits

# The websockets library's connection object type has changed across
# major versions (WebSocketServerProtocol -> ServerConnection). Typing it
# as Any keeps this file working regardless of which version is installed,
# at the cost of losing autocomplete/type-checking on the object itself.
WebSocket = Any


def generate_room_code() -> str:
    """Return a random 6-character room code, e.g. 'K3F9QA'."""
    return "".join(random.choices(ROOM_CODE_ALPHABET, k=ROOM_CODE_LENGTH))


class RoomManager:
    """
    Owns all in-memory state about active rooms.

    A room is just: {"host": <websocket|None>, "guest": <websocket|None>}
    Pulling this into its own class (instead of a bare module-level dict
    with functions scattered around) means the room-related rules
    (uniqueness, pairing, cleanup) live in one place and can be unit
    tested without spinning up a real WebSocket server.
    """

    def __init__(self) -> None:
        self._rooms: dict[str, dict[str, Optional[WebSocket]]] = {}

    def create_room(self, websocket: WebSocket) -> str:
        """Create a new room hosted by `websocket` and return its code."""
        code = self._generate_unique_code()
        self._rooms[code] = {"host": websocket, "guest": None}
        return code

    def _generate_unique_code(self) -> str:
        # Collision odds are astronomically low (36^6 ≈ 2.2 billion
        # combinations) but "what if it collides?" is a fair interview
        # question, so we guard against it explicitly rather than assume.
        code = generate_room_code()
        while code in self._rooms:
            code = generate_room_code()
        return code

    def join_room(self, code: str, websocket: WebSocket) -> bool:
        """Attempt to seat `websocket` as the guest of room `code`.

        Returns True on success, False if the room doesn't exist or is
        already full.
        """
        room = self._rooms.get(code)
        if room is None or room["guest"] is not None:
            return False
        room["guest"] = websocket
        return True

    def get_host(self, code: str) -> Optional[WebSocket]:
        room = self._rooms.get(code)
        return room["host"] if room else None

    def get_peer(self, code: str, role: str) -> Optional[WebSocket]:
        """Given "my role" in a room, return the other side's socket."""
        room = self._rooms.get(code)
        if room is None:
            return None
        other_role = "guest" if role == "host" else "host"
        return room.get(other_role)

    def leave_room(self, code: str, role: str) -> Optional[WebSocket]:
        """
        Remove `role`'s socket from room `code`.

        The room is only deleted once BOTH sides are gone. If the other
        peer is still connected, its socket is returned so the caller can
        notify it that its partner disconnected -- previously the whole
        room was deleted the moment either side dropped, silently
        stranding the remaining peer with no explanation.
        """
        room = self._rooms.get(code)
        if room is None:
            return None

        room[role] = None
        other_role = "guest" if role == "host" else "host"
        other_socket = room.get(other_role)

        if other_socket is None:
            del self._rooms[code]

        return other_socket


room_manager = RoomManager()


async def _send_json(websocket: WebSocket, payload: dict) -> None:
    """Send a JSON message, swallowing errors from a peer that's already
    mid-disconnect. Best-effort notifications shouldn't crash the caller.
    """
    try:
        await websocket.send(json.dumps(payload))
    except websockets.exceptions.ConnectionClosed:
        pass


async def handler(websocket: WebSocket) -> None:
    room_code: Optional[str] = None
    role: Optional[str] = None  # "host" or "guest"

    try:
        async for raw_message in websocket:
            data = json.loads(raw_message)
            msg_type = data.get("type")

            # --- Case 1: Someone wants to create a new room ---
            if msg_type == "create":
                room_code = room_manager.create_room(websocket)
                role = "host"
                await _send_json(websocket, {
                    "type": "room_created",
                    "room_code": room_code,
                })
                logger.info("Room created: %s", room_code)

            # --- Case 2: Someone wants to join an existing room ---
            elif msg_type == "join":
                requested_code = data.get("room_code")
                if room_manager.join_room(requested_code, websocket):
                    room_code = requested_code
                    role = "guest"
                    await _send_json(websocket, {"type": "joined"})
                    # Tell the host someone joined, so the host can start
                    # the WebRTC offer process.
                    host_socket = room_manager.get_host(room_code)
                    await _send_json(host_socket, {"type": "peer_joined"})
                    logger.info("Guest joined room: %s", room_code)
                else:
                    await _send_json(websocket, {
                        "type": "error",
                        "message": "Room not found or already full",
                    })

            # --- Case 3: Relay WebRTC setup messages (SDP/ICE) ---
            # These message types just get forwarded as-is to the OTHER
            # peer in the same room. The server never reads or
            # understands the content, just passes it along.
            elif msg_type in ("offer", "answer", "ice_candidate"):
                if room_code and role:
                    peer_socket = room_manager.get_peer(room_code, role)
                    if peer_socket:
                        await peer_socket.send(raw_message)

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        if room_code and role:
            logger.info("Cleaning up %s from room: %s", role, room_code)
            remaining_peer = room_manager.leave_room(room_code, role)
            if remaining_peer:
                await _send_json(remaining_peer, {"type": "peer_left"})


async def main() -> None:
    logger.info("Signaling server running on ws://%s:%s", HOST, PORT)
    async with websockets.serve(handler, HOST, PORT):
        await asyncio.Future()  # run forever


if __name__ == "__main__":
    asyncio.run(main())
