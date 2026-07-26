# Beam — Repository Review & Goldman Sachs Interview Prep

## Scorecard (out of 10)

| Category              | Score | Why |
|-----------------------|:-----:|-----|
| Scalability           | 6/10  | Fine for its stated scope (a demo signaling server for 1:1 transfers). In-memory `dict` state means it can't run on more than one process/machine without a shared store — you should be able to say this out loud, not hide from it. |
| Readability           | 9/10  | Clear names, one responsibility per function, comments explain *why* not *what*. This is the strongest part of the project. |
| Performance           | 8/10  | Signaling messages are tiny and infrequent (a handful per connection), so performance was never the bottleneck here — the actual file transfer bypasses the server entirely, which is the correct design call. |
| Interview Readiness   | 8/10  | You can explain every line now (see below) and every design choice has a real reason behind it. |
| Production Readiness  | 4/10  | No TURN fallback, no persistence, no auth, single process, `ws://` not `wss://`. All reasonable gaps for a demo — but say so proactively rather than waiting to be asked. |
| Documentation         | 9/10  | README explains the *why* of the architecture, not just how to run it. Rare for a student project. |
| Testing Readiness     | 7/10  | `RoomManager` now has real unit tests. The WebSocket `handler()` itself and the frontend are untested — reasonable to leave for a project this size, but know that's the gap. |
| Git Hygiene           | 8/10  | Small, logically-scoped commits with messages that explain *why*, not just *what* (see `git log`). Would be a 9-10 with a linked PR description and CI running the tests automatically. |

**Overall: this is a strong, honestly-scoped intern project.** The biggest risk in the interview isn't the code — it's if you get defensive or vague under a "what if this happened at scale" question. Practice below.

---

## What actually changed and why (be ready to justify these)

1. **`rooms` dict → `RoomManager` class.**
   *Old:* a bare module-level dict, mutated directly inside `handler()`.
   *New:* a class owning that state with methods (`create_room`, `join_room`, `get_peer`, `leave_room`).
   *Why better:* the room-pairing *rules* (uniqueness, "guest slot must be empty", "delete only when both sides are gone") are now testable without a real WebSocket connection, and `handler()` reads as a sequence of decisions instead of dict manipulation.
   *Could an interviewer disagree?* Yes — a strong reviewer might say "for a 90-line file, a class is unnecessary ceremony; the dict-with-functions version was already fine." That's a fair point. My counter: the class exists because it made the code *testable*, not because "classes are professional" — if you can't state that reason, don't keep the change.

2. **Room-code collision guarded (`_generate_unique_code`).**
   *Old:* no check — a fresh code could theoretically overwrite an existing room silently.
   *New:* regenerate until unique.
   *Trade-off:* the `while` loop has no exit safety net (if the code space were ever exhausted you'd spin forever) — acceptable at 36^6 combinations, but say that limit out loud rather than pretend it's impossible.

3. **Disconnect cleanup no longer strands the remaining peer.**
   *Old:* if the host disconnected mid-handshake, the room was deleted immediately — the guest never learned why messages stopped arriving.
   *New:* the room is only deleted once both sides are gone; the remaining peer gets a `peer_left` message.
   *Why this matters in an interview:* it's a genuine bug you can describe precisely — a good sign, because "I found and fixed a real bug" is a much stronger answer than "everything worked."

4. **`print()` → `logging`.**
   *Why:* cost is nearly zero, and shows you know `print` doesn't give you levels, timestamps, or the ability to redirect output in production — even though you're not using those capabilities yet.

5. **Type hints added.**
   *Why:* no runtime behavior change; documents intent and lets `mypy`/IDEs catch mistakes. The one honest caveat: `WebSocket = Any` — say plainly that the `websockets` library's connection type changed across versions, so `Any` was the pragmatic choice over a version-specific import.

6. **Added missing `SETUP_INSTRUCTIONS.md`.**
   *Why:* the README referenced this file, but it never actually existed in the repo. A small but real "did you review your own docs?" catch.

---

## Part 11 — Goldman Sachs Mock Interview

This is a **reference answer key**, not a substitute for practicing out loud. Read a question, answer it yourself first, *then* check the model answer.

### Easy — warm-up / does he understand his own project

**Q1. Walk me through what happens, end to end, when two people transfer a file.**
*Model answer:* Peer A connects to the signaling server over WebSocket and requests a room; gets back a 6-character code. Peer A shares that code out of band. Peer B connects and sends "join" with the code. The server pairs the two sockets. From there, the server just relays WebRTC's SDP offer/answer and ICE candidates between them — it never inspects that content. Once that handshake completes, an `RTCDataChannel` opens directly between the two browsers, and the file is chunked (16KB pieces) and streamed peer-to-peer, with the server no longer involved at all.

**Q2. Why WebSocket for signaling instead of plain HTTP polling?**
*Model answer:* Signaling needs low-latency, bidirectional, unprompted messages in both directions (the server pushes "peer_joined" to the host without the host asking) — a persistent WebSocket connection fits that naturally, whereas HTTP polling would mean either high latency (slow polling) or wasted requests (fast polling).

*Weak answer to avoid:* "WebSockets are just better/modern." — an interviewer will immediately ask "better how, specifically?" Always tie it to the actual requirement (bidirectional, server-initiated push).

### Medium — does he understand the trade-offs he made

**Q3. Why does the file transfer not go through your server at all?**
*Model answer:* That's the entire point of WebRTC — once two peers know how to reach each other directly (from the ICE/SDP exchange), a direct connection is faster (no extra hop), doesn't cost the server bandwidth or storage, and gives better privacy (server operator literally cannot see file contents). The trade-off is that direct connections aren't always possible — see Q7.

**Q4. Why is `rooms` an in-memory dict instead of a database?**
*Model answer:* Room state is transient by nature — it only matters for the few seconds of the handshake, and is meaningless once the peers are connected directly. There's nothing to persist across a server restart; a room that existed before a restart is dead anyway (the browsers reconnect and get a new code). A database would add latency and complexity with zero benefit here.
*Follow-up they'll ask:* "What if you needed multiple signaling server instances behind a load balancer?" → Then the in-memory dict breaks, because peer A's room might live on server 1 while peer B connects to server 2. You'd need shared state — e.g. Redis holding room → socket-owner mappings, with the actual socket connections tracked per-instance and cross-instance messages routed through something like Redis pub/sub. **You should say this proactively, not wait to be cornered.**

**Q5. What's a STUN server, and why do you need one?**
*Model answer:* Most devices sit behind a router doing NAT (Network Address Translation), so a device's local IP isn't the address other people on the internet can reach it at. A STUN server is a public server (Google's, in this project) that a browser asks "what does the outside world see as my address?" — the browser gets back its public IP:port, includes it as an ICE candidate, and shares it with the other peer through the signaling server.

### Hard — pressure-testing design decisions

**Q6. What happens with 1,000,000 concurrent rooms?**
*Model answer, honestly:* Each room is a tiny dict entry (two socket references), so memory for the dict itself isn't the bottleneck — the real limit is how many concurrent WebSocket connections a single Python `asyncio` process (and OS) can hold open, generally tens of thousands per process before you'd need to shard across multiple processes/machines, which brings back the shared-state problem from Q4. I'd also point out: this server is designed for a *handshake*, not a persistent connection — rooms should be short-lived, so "1M concurrent rooms" likely means "1M handshakes happening around the same time," which is a request-rate problem more than a memory problem, and horizontal scaling (multiple stateless signaling instances + shared room store) is the standard fix.

**Q7. What if WebRTC can't establish a direct connection?**
*Model answer:* This happens on strict NATs/corporate firewalls where no ICE candidate pair actually works. The standard fix is a **TURN server** — a relay server that both peers connect to when a direct path fails, so all traffic proxies through it. It's not implemented here; I scoped it out deliberately because it adds real infrastructure cost (TURN servers are bandwidth-expensive to run) and isn't needed to demonstrate the core signaling/P2P concept.
*Follow-up:* "Isn't leaving that out a production blocker?" → Yes, for a real product it's not optional — most real-world WebRTC apps report needing TURN for roughly 10-20% of connections. I'd flag that explicitly as the #1 gap between this and something production-ready, rather than let them find it.

**Q8. Your `leave_room` cleanup — what's the actual bug you fixed, in detail?**
*Model answer:* Previously, `finally: del rooms[room_code]` ran unconditionally whenever *either* peer's connection closed — even if the other peer was mid-handshake and still fully connected. That peer's subsequent SDP/ICE messages would look up a room code that no longer existed and silently do nothing — from that peer's perspective, the app just "hangs" with no error. I fixed it by only deleting the room once *both* sides are confirmed gone, and by sending the surviving peer an explicit `peer_left` message so the UI can tell the user what happened instead of hanging silently.

### Very Hard — architecture judgment, no single correct answer

**Q9. Would you use this architecture for a 1-to-many broadcast (one sender, many receivers)?**
*Model answer:* Not as-is. `RTCDataChannel` is inherently point-to-point, so 1-to-many needs either (a) a full mesh of individual peer connections from the sender to each receiver — fine for a handful of peers, but sender upload bandwidth scales linearly with receiver count, or (b) an SFU (Selective Forwarding Unit) — a media/data relay server the sender uploads to once, which then forwards to all receivers. For anything beyond a handful of peers, I'd pick the SFU approach and accept that it reintroduces a server in the data path, trading away the "server never sees your data" property this project currently has.

**Q10. If you had another month, what would you change?**
*Model answer:* In priority order: (1) TURN server fallback, since that's the biggest real-world reliability gap; (2) integration tests that spin up the actual WebSocket server rather than only testing `RoomManager` in isolation; (3) `wss://` (TLS) instead of plain `ws://`, since signaling messages currently travel in the clear; (4) rate limiting on room creation, since nothing currently stops one client from spamming "create" requests.

---

## A note on how to *sound* in the actual interview

Don't present any of this defensively. The strongest version of you in this interview says, unprompted: *"here's what this handles well, and here's exactly where it would break at scale — I scoped those out deliberately, and here's what I'd add next."* That's a senior-engineer instinct, and it's worth more than pretending the project has no gaps.
