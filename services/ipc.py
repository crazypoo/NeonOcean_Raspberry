"""Local authenticated request/reply transport to Godot. No public listener."""
import json
import socket


class EngineClient:
    def __init__(self, token, port=47831):
        if len(token) < 32:
            raise ValueError("IPC token must contain at least 32 characters")
        self.token = token
        self.port = port

    def drop(self, request_id, food, count, x, context=None):
        frame = {"token": self.token, "id": request_id, "op": "drop",
                 "food": food, "count": count, "x": x}
        if context is not None: frame.update(context)
        with socket.create_connection(("127.0.0.1", self.port), timeout=0.18) as conn:
            conn.settimeout(0.18)
            conn.sendall(json.dumps(frame, separators=(",", ":")).encode() + b"\n")
            with conn.makefile("rb") as reader:
                line = reader.readline(513)
            if not line.endswith(b"\n") or len(line) > 512:
                raise ValueError("missing or oversized engine reply")
            reply = json.loads(line)
            if not isinstance(reply, dict) or reply.get("id") != request_id or reply.get("ok") is not True:
                raise ValueError("engine rejected request")
            return reply.get("accepted")

    def world_changes(self, cursor=None, values=False, context=None):
        """Independent coalesced native change cursor, authenticated loopback."""
        command = {"op": "world_changes", "cursor": "-1", "session": ""}
        if cursor is not None:
            command["cursor"] = str(cursor["revision"])
            command["session"] = cursor["session"]
            if "vector" in cursor:
                command["vector"] = [str(value) for value in cursor["vector"]]
        if values:
            command["values"] = True
        if context is not None:
            command.update(worldId=context["worldId"],worldEpoch=context["worldEpoch"])
        result = self.population(command)
        if result.get("ok") is not True:
            return None
        if not isinstance(result.get("session"), str) or not isinstance(result.get("fields"), list):
            raise ValueError("invalid native change receipt")
        int(result["revision"])
        return result

    def population(self, command):
        import uuid
        request_id = str(uuid.uuid4())
        frame = dict(command, token=self.token, id=request_id)
        wire = json.dumps(frame, separators=(",", ":")).encode() + b"\n"
        if len(wire) > 512:
            raise ValueError("population request too large")
        with socket.create_connection(("127.0.0.1", self.port), timeout=0.5) as conn:
            conn.settimeout(4.0)
            conn.sendall(wire)
            with conn.makefile("rb") as reader:
                line = reader.readline(32769)
        if not line.endswith(b"\n") or len(line) > 32768:
            raise OSError("missing population receipt")
        reply = json.loads(line)
        if not isinstance(reply, dict) or reply.pop("id", None) != request_id:
            raise OSError("invalid population receipt")
        return reply
