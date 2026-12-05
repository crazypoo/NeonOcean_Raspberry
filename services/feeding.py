"""BLE v1 compact feeding frames; independent of D-Bus and renderer."""
from __future__ import annotations

import struct
import time
import uuid
from dataclasses import dataclass

VERSION = 1
BEGIN, STREAM, END, ACK = 1, 2, 3, 128
OK, INVALID, BUSY, EXPIRED, ORDER, ENGINE, LIMITED = range(7)
FOODS = ("flake", "meat", "krill", "shrimp", "plankton")
BEGIN_FRAME = struct.Struct("<BBIB")
DATA_FRAME = struct.Struct("<BBIHHHBB")
ACK_FRAME = struct.Struct("<BBIBHHH")
TIMEOUT = 0.5
MAX_DELTA = 32
MAX_TOTAL = 4096
MAX_SESSIONS = 8192


@dataclass
class Session:
    owner: str
    sid: int
    food: str
    last: float
    sequence: int = 0
    requested: int = 0
    accepted: int = 0
    last_frame: bytes = b""
    last_ack: bytes = b""
    pending: bytes = b""
    namespace: str = ""
    world_epoch: int | None = None


def ack(sid=0, status=OK, seq=0, requested=0, accepted=0):
    return ACK_FRAME.pack(VERSION, ACK, sid, status, seq, requested, accepted)


class Feeding:
    def __init__(self, drop, clock=time.monotonic, world_context=None):
        self.drop = drop
        self.world_context=world_context
        self.clock = clock
        self.active = None
        # Never reuse a session ID within a service process. Bounded; fail closed.
        self.closed = {}

    def expire(self):
        if self.active and self.clock() - self.active.last >= TIMEOUT:
            self.close(EXPIRED)

    def close(self, status=EXPIRED):
        s = self.active
        if s:
            self.closed[(s.owner, s.sid)] = (s.last_frame, s.last_ack, ack(
                s.sid, status, s.sequence, s.requested, s.accepted))
            self.active = None

    def disconnect(self, owner):
        if self.active and self.active.owner == owner:
            self.close()

    def handle(self, owner, raw):
        self.expire()
        data = bytes(raw)
        if len(data) < 6:
            return ack(status=INVALID)
        version, op, sid = struct.unpack_from("<BBI", data)
        if version != VERSION or sid == 0:
            return ack(sid, INVALID)
        s = self.active
        context=None
        if self.world_context is not None:
            try: context=self.world_context()
            except (OSError,ValueError):
                self.close(); return ack(sid,EXPIRED)
            if s and s.world_epoch!=context["worldEpoch"]:
                self.close(); return ack(sid,EXPIRED)
        if op == BEGIN:
            expected=BEGIN_FRAME.size+(4 if context is not None else 0)
            if len(data) != expected or data[6] >= len(FOODS):
                return ack(sid, INVALID)
            if context is not None and struct.unpack_from("<I",data,BEGIN_FRAME.size)[0]!=context["worldEpoch"]:
                return ack(sid,EXPIRED)
            if s:
                if (s.owner, s.sid, s.food) == (owner, sid, FOODS[data[6]]):
                    return ack(sid, OK, s.sequence, s.requested, s.accepted)
                return ack(sid, BUSY)
            if (owner, sid) in self.closed or len(self.closed) >= MAX_SESSIONS:
                return ack(sid, EXPIRED)
            self.active = Session(owner, sid, FOODS[data[6]], self.clock(),
                                  namespace=uuid.uuid4().hex,world_epoch=context["worldEpoch"] if context is not None else None)
            return ack(sid)
        if op not in (STREAM, END) or len(data) != DATA_FRAME.size:
            return ack(sid, INVALID)
        if (owner, sid) in self.closed:
            previous, receipt, expired = self.closed[(owner, sid)]
            # Only replay a completed END, not an old stream after timeout.
            return receipt if op == END and data == previous and receipt else expired
        if s is None or (s.owner, s.sid) != (owner, sid):
            return ack(sid, BUSY if s else EXPIRED)
        _, _, _, seq, total, x, tilt, shake = DATA_FRAME.unpack(data)
        def response(status):
            return ack(sid, status, s.sequence, s.requested, s.accepted)
        if data == s.last_frame:
            return s.last_ack
        if s.pending and data != s.pending:
            return response(ENGINE)
        delta = total - s.requested
        if seq <= s.sequence or seq == 0 or delta < 0:
            return response(ORDER)
        if x > 1000 or tilt > 180 or shake > 100 or total > MAX_TOTAL or delta > MAX_DELTA:
            return response(INVALID)
        if delta:
            s.pending = data
            try:
                args=(s.namespace + ":" + str(seq),s.food,delta,x)
                count=self.drop(*args,context=context) if context is not None else self.drop(*args)
                if type(count) is not int or not 0 <= count <= delta:
                    raise ValueError("invalid engine receipt")
            except (OSError, ValueError, RuntimeError):
                return response(ENGINE)
            s.accepted += count
            status = LIMITED if count != delta else OK
        else:
            status = OK
        s.pending = b""
        s.sequence, s.requested = seq, total
        s.last = self.clock()
        s.last_frame = data
        s.last_ack = response(status)
        result = s.last_ack
        if op == END:
            self.close()
        return result
