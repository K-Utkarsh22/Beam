# Beam — Secure Peer-to-Peer File Transfer

A web app that lets two people transfer files directly, browser-to-browser,
using WebRTC. A lightweight signaling server only helps the two peers find
each other — it never sees, stores, or relays the actual file data.

## How it works

1. Peer A opens the site and clicks **Create Room** → gets a 6-character
   room code from the signaling server.
2. Peer A shares that code with Peer B (any channel — text, chat, whatever).
3. Peer B enters the code and clicks **Join Room**.
4. The signaling server relays a short handshake between the two browsers
   (WebRTC's SDP offer/answer and ICE candidates) so they can discover how
   to reach each other directly.
5. Once the handshake completes, a **direct peer-to-peer connection**
   opens between the two browsers using `RTCDataChannel`.
6. Peer A selects a file → it's split into chunks and streamed directly
   to Peer B, with a live progress bar on both ends.
7. The signaling server is never involved in step 6 — if you kill the
   server after the handshake, the file transfer still completes.

## Why this architecture

Two options exist for real-time browser communication:

- **WebSockets (relay):** all data passes through the server. Simple,
  but the server is a bottleneck and technically handles every byte.
- **WebRTC (peer-to-peer):** a server is only needed briefly, to help two
  browsers exchange connection setup info (this is called *signaling*).
  After that, data flows directly between browsers.

This project uses **both**, for their appropriate roles: WebSockets for
signaling (small, one-time handshake messages), WebRTC for the actual
file transfer (the real payload, kept off the server entirely).

## Core networking concepts this project demonstrates

- **Client-server vs peer-to-peer models**
- **Signaling** — why two peers need a third party to introduce them
  before they can connect directly
- **NAT traversal** — most devices sit behind a router that hides their
  real public IP; a public **STUN server** (Google's, in this project)
  tells each browser its own reachable address
- **ICE candidates** — the possible network paths two peers exchange to
  find the best way to connect
- **SDP (Session Description Protocol)** — the "profile" each browser
  generates describing what kind of connection it's proposing
- **Data channels & chunked transfer** — large files can't be sent in
  one message, so they're split into fixed-size chunks and reassembled
  on the receiving end using the `Blob` API

## Project structure

```
.
├── signaling_server.py      # Python WebSocket signaling server (RoomManager + handler)
├── test_signaling_server.py # Unit tests for RoomManager (no real sockets needed)
├── index.html                # Frontend: UI + WebRTC + file transfer logic
├── requirements.txt           # Runtime dependency (websockets)
├── requirements-dev.txt        # + pytest, for running the test suite
├── SETUP_INSTRUCTIONS.md        # Detailed run instructions (incl. ngrok)
└── README.md                     # This file
```

`signaling_server.py` separates two concerns that used to live in one
function:

- **`RoomManager`** — pure in-memory bookkeeping (create a room, seat a
  guest, look up "the other peer", clean up on disconnect). No sockets
  are opened here, no `asyncio` — which is exactly why it's unit-testable
  in isolation (see `test_signaling_server.py`).
- **`handler()`** — the actual WebSocket event loop: reads messages,
  decides what they mean, calls into `RoomManager`, and sends replies.

## Quick start

```bash
# 1. Set up a virtual environment
python -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate

# 2. Install dependencies (add -r requirements-dev.txt if you want to run tests)
pip install -r requirements.txt

# 3. Run the signaling server
python signaling_server.py

# 4. Open index.html in your browser (two tabs/windows to test locally)
```

See `SETUP_INSTRUCTIONS.md` for full details, including how to test
across two different computers using ngrok.

## Running the tests

```bash
pip install -r requirements-dev.txt
pytest test_signaling_server.py -v
```

## Known limitations / future work

- **Strict NAT/firewalls:** WebRTC can fail to establish a direct
  connection on some corporate/college networks. The standard fix is a
  **TURN server** as a relay fallback — not implemented here, but a
  well-understood extension.
- **1-to-many transfer:** currently supports one sender, one receiver.
  Extending to multiple peers would use a mesh of `RTCPeerConnection`s
  (practical for a handful of peers) or a media/data relay server for
  larger groups.
- **Signaling server is local-only by default:** for use across two
  separate networks, it needs to be tunneled (e.g. ngrok) or deployed
  to a public host.

## Tech stack

- Python 3, `websockets` library — signaling server
- Vanilla HTML/CSS/JavaScript — frontend, WebRTC APIs
  (`RTCPeerConnection`, `RTCDataChannel`)
- No frameworks, no external file-transfer libraries — the transfer
  logic (chunking, reassembly) is implemented from scratch
