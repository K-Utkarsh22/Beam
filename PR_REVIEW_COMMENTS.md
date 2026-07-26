# PR: `refactor/room-manager-and-tests` → `main`

**Title:** Refactor signaling server: extract RoomManager, fix disconnect bug, add tests

**Description (write this yourself in the real PR):**
Extracts room-pairing logic out of `handler()` into a testable `RoomManager`
class, fixes a real bug where a room was deleted the instant either peer
disconnected (stranding the other side mid-handshake), adds unit tests,
replaces `print` with `logging`, and adds a `SETUP_INSTRUCTIONS.md` file
that the README referenced but never actually shipped.

---

Below are the kind of inline comments a reviewer would realistically leave
on this diff — good practice to read these *before* your interview, since
they mirror the questions you'll get asked live.

### On `signaling_server.py`

> **Reviewer:** Why a class here instead of just keeping the module-level
> `rooms` dict? This is a 90-line file.
>
> **Response:** Fair pushback — for a file this size either is defensible.
> I chose the class because it made `RoomManager` unit-testable in
> isolation (see `test_signaling_server.py`) without needing a live
> WebSocket connection. If the project stayed at this size forever, I
> could see an argument for keeping it as free functions over a dict —
> the class isn't free, it's a small amount of ceremony traded for
> testability.

> **Reviewer:** `WebSocket = Any` — isn't that just giving up on typing?
>
> **Response:** Partially, yes. The honest reason is that `websockets`'
> connection class has changed name/shape across major versions
> (`WebSocketServerProtocol` → `ServerConnection`), so a version-specific
> import would make this file fragile to the installed version. `Any`
> here documents "this is deliberately loose," not an oversight — worth
> saying that explicitly if asked, rather than let it look like you
> didn't think about it.

> **Reviewer:** `leave_room` — walk me through why the old cleanup was
> wrong, specifically.
>
> **Response:** The old code ran `del rooms[room_code]` inside `finally`
> for *whichever* peer's connection closed first — even if the other peer
> was still fully connected and mid-handshake. That peer's next SDP/ICE
> message would then look up a room code that no longer existed and
> silently do nothing. From the user's side, the app just "hangs" with no
> error message. The fix: only delete the room once both `host` and
> `guest` slots are empty, and notify the surviving peer explicitly via
> `peer_left`.

> **Reviewer:** What happens if `_generate_unique_code`'s `while` loop
> never terminates?
>
> **Response:** In practice it can't in any realistic scenario — 36^6 ≈
> 2.2 billion codes, and you'd need billions of simultaneous rooms before
> collisions became likely at all (birthday-paradox math puts meaningful
> collision risk somewhere past ~tens of thousands of concurrent rooms).
> I'd flag this as a known, accepted limit rather than pretend it's
> impossible — a truly bulletproof version might fall back to a longer
> code or a UUID once the room count crosses some threshold, but that's
> over-engineering for this project's actual scale.

### On `index.html`

> **Reviewer:** The new `peer_left` handler checks `dataChannel.readyState
> !== "open"` — why gate on that instead of just always showing the
> message?
>
> **Response:** Once the data channel is open, the two browsers are
> talking directly and no longer touch the signaling server at all — so a
> signaling-socket disconnect after that point is irrelevant noise, not a
> real problem. Showing "your friend disconnected" during an active
> transfer would be actively misleading.

### On `test_signaling_server.py`

> **Reviewer:** These use plain strings as fake websockets — isn't that
> too loose? What if `RoomManager` starts calling `.send()` on them later?
>
> **Response:** Correct risk to flag. Right now `RoomManager` never calls
> any method on the socket objects it stores — it only stores and returns
> references, so a string is a valid stand-in *today*. If `RoomManager`
> ever grew a method that called `.send()` directly, these tests would
> need real mock objects (e.g. `unittest.mock.AsyncMock`) instead. Worth
> saying that limitation out loud rather than presenting the tests as
> more complete than they are.

### General thread

> **Reviewer:** No integration test that spins up the actual WebSocket
> server end-to-end?
>
> **Response:** Correct gap — these tests cover `RoomManager`'s logic in
> isolation, not the `handler()` function or real network behavior. Given
> another month, that's the first testing gap I'd close (see
> `INTERVIEW_PREP.md`, Q10).
