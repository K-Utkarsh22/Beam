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
5. Once browsers establish direct connection, they stop needing this
   server entirely for the actual file transfer.
"""

import asyncio
import json
import random
import string
import websockets

# rooms = { "ABC123": {"host": websocket_A, "guest": websocket_B} }
rooms = {}

def generate_room_code():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))

async def handler(websocket):
    room_code = None
    role = None  # "host" or "guest"

    try:
        async for raw_message in websocket:
            data = json.loads(raw_message)
            msg_type = data.get("type")

            # --- Case 1: Someone wants to create a new room ---
            if msg_type == "create":
                room_code = generate_room_code()
                rooms[room_code] = {"host": websocket, "guest": None}
                role = "host"
                await websocket.send(json.dumps({
                    "type": "room_created",
                    "room_code": room_code
                }))
                print(f"[+] Room created: {room_code}")

            # --- Case 2: Someone wants to join an existing room ---
            elif msg_type == "join":
                room_code = data.get("room_code")
                if room_code in rooms and rooms[room_code]["guest"] is None:
                    rooms[room_code]["guest"] = websocket
                    role = "guest"
                    # Tell the guest they joined successfully
                    await websocket.send(json.dumps({"type": "joined"}))
                    # Tell the host someone joined, so host can start
                    # the WebRTC offer process
                    await rooms[room_code]["host"].send(json.dumps({
                        "type": "peer_joined"
                    }))
                    print(f"[+] Guest joined room: {room_code}")
                else:
                    await websocket.send(json.dumps({
                        "type": "error",
                        "message": "Room not found or already full"
                    }))

            # --- Case 3: Relay WebRTC setup messages (SDP/ICE) ---
            # These message types just get forwarded as-is to the
            # OTHER peer in the same room. The server never reads
            # or understands the content, just passes it along.
            elif msg_type in ("offer", "answer", "ice_candidate"):
                if room_code and room_code in rooms:
                    target = "guest" if role == "host" else "host"
                    peer_socket = rooms[room_code][target]
                    if peer_socket:
                        await peer_socket.send(raw_message)

    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        # Cleanup when someone disconnects
        if room_code and room_code in rooms:
            print(f"[-] Cleaning up room: {room_code}")
            del rooms[room_code]


async def main():
    print("Signaling server running on ws://localhost:8765")
    async with websockets.serve(handler, "localhost", 8765):
        await asyncio.Future()  # run forever

if __name__ == "__main__":
    asyncio.run(main())
