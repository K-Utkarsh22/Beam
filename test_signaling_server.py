"""
Unit tests for RoomManager (the pure in-memory logic of the signaling
server, with no real network sockets involved).

We use plain objects/strings as fake "websockets" -- RoomManager never
calls any method on them, it only stores and returns references, so a
string is a perfectly valid stand-in. This keeps the tests fast and
free of any actual networking.

Run with:  pytest test_signaling_server.py -v
"""

from signaling_server import RoomManager, generate_room_code, ROOM_CODE_LENGTH


def test_generate_room_code_length_and_alphabet():
    code = generate_room_code()
    assert len(code) == ROOM_CODE_LENGTH
    assert code.isalnum()
    assert code == code.upper()


def test_create_room_returns_unique_codes():
    manager = RoomManager()
    codes = {manager.create_room(f"host-{i}") for i in range(50)}
    assert len(codes) == 50  # no collisions across 50 rooms


def test_join_room_success():
    manager = RoomManager()
    code = manager.create_room("host-socket")
    assert manager.join_room(code, "guest-socket") is True
    assert manager.get_peer(code, "host") == "guest-socket"
    assert manager.get_peer(code, "guest") == "host-socket"


def test_join_room_fails_for_unknown_code():
    manager = RoomManager()
    assert manager.join_room("NOPE99", "guest-socket") is False


def test_join_room_fails_when_already_full():
    manager = RoomManager()
    code = manager.create_room("host-socket")
    manager.join_room(code, "guest-socket")
    assert manager.join_room(code, "second-guest") is False


def test_leave_room_deletes_when_both_sides_gone():
    manager = RoomManager()
    code = manager.create_room("host-socket")
    manager.join_room(code, "guest-socket")

    # Host leaves first -> guest is still there, room should survive
    remaining = manager.leave_room(code, "host")
    assert remaining == "guest-socket"
    assert manager.get_peer(code, "guest") is None  # host slot cleared

    # Guest leaves next -> nobody left, room should be gone
    remaining = manager.leave_room(code, "guest")
    assert remaining is None
    assert manager.get_peer(code, "host") is None  # room no longer exists


def test_leave_room_on_unknown_code_is_a_noop():
    manager = RoomManager()
    assert manager.leave_room("GHOST1", "host") is None
