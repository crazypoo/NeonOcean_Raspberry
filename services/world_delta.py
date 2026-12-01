"""Versioned, read-only live world delta command (BLE Device V1 and TLS LAN).
Cursors are opaque to clients; reset replaces the local resident collection.
"""
import re

MAX_REVISION = (1 << 63) - 1
SESSION = re.compile(r"[0-9]{1,20}:[0-9]{1,20}\Z")
REV = re.compile(r"(?:-1|0|[1-9][0-9]{0,18})\Z")


def validate(command):
    if not isinstance(command, dict) or command.get("op") != "world_delta":
        raise ValueError("world delta command")
    if set(command) == {"op"}:
        return None
    if set(command) != {"op", "cursor"}:
        raise ValueError("world delta envelope")
    cursor = command["cursor"]
    if not isinstance(cursor, dict) or set(cursor) != {"session", "vector"}:
        raise ValueError("world delta cursor")
    session, vector = cursor["session"], cursor["vector"]
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        raise ValueError("world delta session")
    if not isinstance(vector, list) or len(vector) != 3:
        raise ValueError("world delta vector")
    if any(not isinstance(v, str) or not REV.fullmatch(v) or int(v) > MAX_REVISION for v in vector):
        raise ValueError("world delta revision")
    return {"session": session, "vector": vector, "revision": vector[0]}


def query(engine, command, context=None):
    cursor = validate(command)
    if engine is None:
        return {"available": False, "version": 1}
    try:
        result = engine.world_changes(cursor, values=True, context=context) if context else engine.world_changes(cursor, values=True)
    except (OSError, ValueError):
        return {"available": False, "version": 1}
    if not result or "vitals" not in result:
        return {"available": False, "version": 1}
    return {"available": True, "version": 1, **result,
            "cursor": {"session": result["session"], "vector": result["vector"]}}
