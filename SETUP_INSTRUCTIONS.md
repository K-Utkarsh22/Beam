# Setup Instructions

## Local testing (both peers on the same machine)

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python signaling_server.py        # runs on ws://localhost:8765
```

Open `index.html` in two separate browser tabs (or two different
browsers). Click **Create Room** in one tab, copy the code, paste it
into **Join Room** in the other. Send a file between them.

## Testing across two different computers

The signaling server listens on `localhost` by default, which only
accepts connections from the same machine. To let a friend on another
network join your room, you need to expose port 8765 publicly. The
simplest way, without touching router/firewall settings, is
[ngrok](https://ngrok.com/):

```bash
# In a separate terminal, with the signaling server already running:
ngrok http 8765
```

ngrok prints a public URL like `https://abcd1234.ngrok-free.app`. Two things to update:

1. In `index.html`, change `SIGNALING_SERVER_URL` from
   `ws://localhost:8765` to the `wss://` version of that ngrok URL
   (ngrok terminates TLS for you, so `ws://` becomes `wss://`).
2. Send your friend the `index.html` file (or host it somewhere) so
   their browser points at the same signaling server.

Note: ngrok's free tier URL changes every time you restart it, so
you'll need to update `SIGNALING_SERVER_URL` again on each restart.

## Running the tests

```bash
pip install -r requirements-dev.txt
pytest test_signaling_server.py -v
```

## Common issues

- **"Room not found or already full"** — the code was typed wrong, the
  room already has a guest, or the host's tab was closed (rooms are
  deleted once both sides disconnect).
- **Connection hangs after "Establishing direct connection..."** — likely
  a restrictive NAT/firewall on one side that WebRTC can't traverse
  without a TURN relay (not implemented in this project — see the
  README's "Known limitations" section).
