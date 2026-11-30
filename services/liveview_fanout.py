"""Bounded encoded access-unit fanout. No Gst objects cross this boundary."""
from collections import deque
from dataclasses import dataclass
import re
import threading
import time

MAX_AU=1024*1024
MAX_PENDING=4

@dataclass(frozen=True)
class AccessUnit:
    data: bytes
    timestamp_ns: int
    duration_ns: int
    random_access: bool

def independent_au(data):
    # Annex B AU with IDR and its parameter sets; do not start at a delta frame.
    if not data or len(data)>MAX_AU:
        return False
    types={n[0]&31 for n in re.split(rb"\x00\x00(?:\x00)?\x01",data)[1:] if n}
    return {5,7,8}<=types

class Subscription:
    def __init__(self):
        self.lock=threading.Lock()
        self.queue=deque()
        self.waiting=True
        self.dropped=0
        self.delivered=0
        self.closed=False
        self.keyframe_requested=True
        self.last_delivery=time.monotonic()
    def publish(self,au):
        with self.lock:
            if self.closed:
                return
            if len(self.queue)>=MAX_PENDING:
                self.dropped+=len(self.queue)
                self.queue.clear()
                self.waiting=True
                self.keyframe_requested=True
            if self.waiting:
                if not au.random_access:
                    self.dropped+=1
                    return
                self.waiting=False
                self.keyframe_requested=False
            self.queue.append(au)
    def take(self):
        with self.lock:
            if self.closed or not self.queue:
                return None
            au=self.queue.popleft()
            self.delivered+=1
            self.last_delivery=time.monotonic()
            return au
    def request_keyframe(self):
        with self.lock:
            self.keyframe_requested=True
    def consume_request(self):
        with self.lock:
            value=self.keyframe_requested
            self.keyframe_requested=False
            return value
    def snapshot(self):
        with self.lock:
            return {"queued":len(self.queue),"dropped":self.dropped,"delivered":self.delivered,
                    "waitingForIDR":self.waiting,"closed":self.closed}
    def close(self):
        with self.lock:
            self.closed=True
            self.queue.clear()

class Fanout:
    def __init__(self,limit=2):
        self.limit=limit
        self.lock=threading.Lock()
        self.peers={}
    def subscribe(self,sid):
        with self.lock:
            if sid in self.peers or len(self.peers)>=self.limit:
                raise ValueError("fanout capacity")
            sub=Subscription()
            self.peers[sid]=sub
            return sub
    def unsubscribe(self,sid):
        with self.lock:
            sub=self.peers.pop(sid,None)
        if sub:
            sub.close()
    def publish(self,data,timestamp_ns,duration_ns):
        if not data or len(data)>MAX_AU:
            # Losing a coded AU invalidates each peer's pending prediction chain.
            for sub in self.subscriptions():
                with sub.lock:
                    sub.dropped+=len(sub.queue)+1
                    sub.queue.clear()
                    sub.waiting=True
                    sub.keyframe_requested=True
            return False
        au=AccessUnit(bytes(data),timestamp_ns,duration_ns,independent_au(data))
        for sub in self.subscriptions():
            sub.publish(au)
        return True
    def subscriptions(self):
        with self.lock:
            return list(self.peers.values())
    def snapshot(self):
        with self.lock:
            return {sid:sub.snapshot() for sid,sub in self.peers.items()}
