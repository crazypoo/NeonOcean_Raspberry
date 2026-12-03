"""Explicit one-shot terminal maintenance lifecycle owned by the supervisor.

Starts before the supervisor lock/activation epoch is acquired, so the
existing stopped-world transaction executor can obtain its own locks.
No production migration initiation or automatic trust/discovery.
"""
import ipaddress
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from services import shared_offline_apply as offline, shared_world_fence as fence
from services import shared_terminal_link as link, shared_tls as tls
from services import shared_settlement as settlement, shared_transaction as tx
from services import shared_discovery as dns, shared_independent_release as release
from services.worlds import Worlds

FIELDS={"version","confirm","worldId","identityRoot","intent","peerCertificate",
        "network","address","port","peerAddress","peerPort"}

def configuration(path,world_id):
    value=settlement.private_read(path)
    if not isinstance(value,dict) or set(value)-{"autoExport","resumeInTransit"}!=FIELDS or type(value["version"]) is not int or value["version"]!=1 or value["worldId"]!=world_id:
        raise ValueError("terminal lifecycle config scope")
    if any(type(value.get(k,False)) is not bool for k in ("autoExport","resumeInTransit")): raise ValueError("terminal lifecycle owner flags")
    offline.require_confirmation(value["confirm"])
    if not isinstance(value["identityRoot"],str) or not Path(value["identityRoot"]).is_absolute():
        raise ValueError("terminal lifecycle identity path")
    tx.intent(value["intent"])
    net=ipaddress.IPv4Network(value["network"],strict=True)
    link.peer.private_endpoint(value["address"],net)
    if type(value["port"]) is not int or not 1<=value["port"]<=65535:
        raise ValueError("terminal lifecycle port")
    if value["peerAddress"]=="auto":
        if type(value["peerPort"]) is not int or value["peerPort"]!=0:
            raise ValueError("terminal automatic discovery port")
    else:
        link.peer.private_endpoint(value["peerAddress"],net)
        if type(value["peerPort"]) is not int or not 1<=value["peerPort"]<=65535:
            raise ValueError("terminal lifecycle port")
    if (value["address"],value["port"])==(value["peerAddress"],value["peerPort"]):
        raise ValueError("terminal lifecycle self endpoint")
    return value,net

class TerminalLifecycle:
    def __init__(self,env,worlds,*,startup_budget=600):
        self.worlds=worlds;self.env=env
        self.path=Path(env["NEONOCEAN_SHARED_TERMINAL_CONFIG"]) if env.get("NEONOCEAN_SHARED_TERMINAL_CONFIG") else None
        self.stop_event=threading.Event();self.worker=None
        self.startup_budget=startup_budget
        self.endpoint=None
        self.listener=None
        self.listener_thread=None
        self.failure=None
        self.publisher=None;self.next_publish=0;self.cursor=0
        self.background_stop=threading.Event();self.background_worker=None

    def __enter__(self):
        if self.path is None: return self
        try:
            # This is deliberately not a production/OTA feature.
            if self.env.get("NEONOCEAN_MANAGED_RELEASE")=="1" or self.env.get("NEONOCEAN_RELEASE_ROOT"):
                raise ValueError("terminal lifecycle requires disposable developer session")
            self.world_id=self.worlds.context()["worldId"]
            self.config,net=configuration(self.path,self.world_id)
            # A crash after external checkpoint publication but before SQL
            # commit must be recovered before Endpoint.state reads the head.
            # The existing stopped-owner guard provides both locks.
            root=self.worlds.world_root(self.world_id)
            if release.present(root):
                def recover(store,scope):
                    body,_=release.guard(store.root,store.db,replay=True)
                    if body.get("kind") not in ("independent_release",release.IN_TRANSIT) or body.get("intent")!=self.config["intent"] or scope["worldId"]!=self.world_id:
                        raise ValueError("terminal lifecycle recovery binding")
                    return release.recover_pending(store.root)
                fence.with_stopped_active(self.worlds.root,recover)
            self.endpoint=link.Endpoint(self.worlds.root,self.config["identityRoot"],
                tls.Trust([self.config["peerCertificate"]]),self.config["intent"],net,
                confirm=self.config["confirm"])
            if any(self.config.get(k,False) for k in ("autoExport","resumeInTransit")) and self.endpoint.role!="source":
                raise ValueError("terminal lifecycle owner flags source only")
            self.worker=threading.Thread(target=self.run,daemon=True)
            self.worker.start()
            if self.env.get("NEONOCEAN_SHARED_PENDING_BACKGROUND")=="1":
                self.background_worker=threading.Thread(target=self.background_wait,daemon=True)
                self.background_worker.start()
            end=time.monotonic()+self.startup_budget
            # No master/engine lock held here. The maintenance worker can
            # complete the exact staged transaction before engine activation.
            while True:
                if self.failure is not None: raise ValueError("terminal lifecycle stopped")
                if self.worlds.context()["worldId"]!=self.world_id or self.worlds.transitioning():
                    raise ValueError("terminal lifecycle world changed")
                try:
                    fence.require_activation_ready(self.worlds.world_root(self.world_id))
                    self.stop_background()
                    return self
                except (OSError,ValueError,sqlite3.Error):
                    if time.monotonic()>=end: raise ValueError("terminal lifecycle startup pending")
                    self.stop_event.wait(.25)
        except BaseException:
            self.close();raise

    def stop_publisher(self):
        publisher=self.publisher;self.publisher=None
        if publisher is not None:
            if publisher.poll() is None: publisher.terminate()
            try: publisher.wait(timeout=1)
            except subprocess.TimeoutExpired:
                publisher.kill();publisher.wait(timeout=1)

    def publish(self):
        if self.listener is None or self.listener_thread is None or not self.listener_thread.is_alive():
            self.stop_publisher();return
        if self.publisher is not None and self.publisher.poll() is None: return
        if time.monotonic()<self.next_publish: return
        self.next_publish=time.monotonic()+10
        self.stop_publisher()
        try: self.publisher=dns.publish(self.listener.port,terminal=True)
        except (OSError,ValueError,subprocess.SubprocessError): pass

    def cycle(self):
        # Always process local timeout/retained evidence before DNS or dial.
        in_transit=self.config.get("resumeInTransit",False)
        state=self.endpoint.tick(resume_in_transit=in_transit)
        if state["released"] and not state.get("deliveryPending"): return state
        if self.config["peerAddress"]!="auto":
            return self.endpoint.tick(self.config["peerAddress"],self.config["peerPort"],auto_export=self.config.get("autoExport",False),resume_in_transit=in_transit)
        # Untrusted candidates only. No identities, intent IDs or receipts
        # in discovery. A single bounded probe per cycle; exact TLS pin
        # and canonical intent binding still required for any effect.
        candidates=dns.browse(self.endpoint.network,terminal=True)
        local=(self.config["address"],self.config["port"])
        endpoints=[(row["address"],row["port"]) for row in candidates
                   if (row["address"],row["port"])!=local]
        if not endpoints: return state
        address,port=endpoints[self.cursor%len(endpoints)]
        self.cursor+=1
        return self.endpoint.tick(address,port,auto_export=self.config.get("autoExport",False),resume_in_transit=in_transit)

    def close_listener(self):
        self.stop_publisher()
        if self.listener is not None:
            self.listener.close()
            self.listener=None
        if self.listener_thread is not None:
            self.listener_thread.join(7)
            if not self.listener_thread.is_alive(): self.listener_thread=None

    def run(self):
        try:
            while not self.stop_event.is_set():
                # Config removal/replacement stops this pinned worker. Never
                # silently follow another intent, world, or peer certificate.
                try:
                    current,_=configuration(self.path,self.world_id)
                    if current!=self.config or self.worlds.context()["worldId"]!=self.world_id or self.worlds.transitioning():
                        raise ValueError("terminal lifecycle config or world changed")
                except (OSError,ValueError,TypeError,KeyError):
                    self.failure="configuration_changed";return
                if self.listener_thread is None or not self.listener_thread.is_alive():
                    self.close_listener()
                    try:
                        self.listener=link.Listener(self.endpoint,self.config["address"],self.config["port"])
                        self.listener_thread=threading.Thread(target=self.listener.serve,daemon=True)
                        self.listener_thread.start()
                    except OSError:
                        # A disconnected interface must not postpone a local
                        # irreversible timeout decision. Retry the bind later.
                        self.close_listener()
                try:
                    if self.config["peerAddress"]=="auto": self.publish()
                    self.cycle()
                except (OSError,EOFError,ValueError,sqlite3.Error,subprocess.SubprocessError):
                    # Fail closed and retry; no new authority based on network
                    # errors, busy locks, or mismatched external evidence.
                    pass
                self.stop_event.wait(1)
        finally:
            self.close_listener()

    def background_wait(self):
        import subprocess
        from .shared_pending_background import run_chunk
        while not self.background_stop.is_set():
            try:
                fence.require_activation_ready(self.worlds.world_root(self.world_id))
                return
            except (OSError,ValueError,sqlite3.Error): pass
            try: run_chunk(self.worlds,self.world_id,self.env)
            except (OSError,ValueError,sqlite3.Error,subprocess.SubprocessError):
                # A failed background context never blocks the terminal worker
                # or authorizes an affected world to resume.
                return
            self.background_stop.wait(2)

    def stop_background(self):
        self.background_stop.set()
        if self.background_worker is not None:
            self.background_worker.join(60)
            if self.background_worker.is_alive():
                raise ValueError("pending background ownership not retired")
            self.background_worker=None

    def close(self):
        self.stop_event.set()
        self.stop_background()
        if self.worker is not None: self.worker.join(20)

    def __exit__(self,*exc):
        self.close()
