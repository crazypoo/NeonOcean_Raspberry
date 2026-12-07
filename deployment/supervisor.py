"""User-session supervisor. No root, no shell execution, no remote administration."""
import argparse
import json
import os
import signal
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from services.neonpack import atomic_json
from .thermal import Thermal
from .boot_guard import check_script
from .display_monitor import DisplayMonitor, Handover, session_summary
from .display_probe import inventory, session_outputs, spi_inventory
from .display_mode import ModeTransaction
from .background_admission import BackgroundAdmission
from .live_world_switch import LiveSwitch, eligible as live_switch_eligible
from services.display_settings import DisplaySettings
from .memory_pressure import MemoryPressure, read_meminfo
from .resource_budget import ResourceCoordinator, apply_profile
from services.runtime_coordinator import RuntimeCoordinator

# Implemented development capabilities are materialized for the supervised
# runtime unless the operator explicitly supplies ``0``.  High-risk lifecycle
# operations (world switching, migration, display handover and physical mode
# changes) are deliberately not in this list and remain explicit opt-ins.
DEFAULT_ON_FEATURE_FLAGS = (
    "NEONOCEAN_COGNITION",
    "NEONOCEAN_MICRO",
    "NEONOCEAN_SCALE_SIM_LOD",
    "NEONOCEAN_SCALE_REGION_BUDGET",
    "NEONOCEAN_SCALE_RENDER_LOD",
    "NEONOCEAN_ATLAS",
    "NEONOCEAN_BACKGROUND_EXPERIMENT",
    "NEONOCEAN_BACKGROUND_STEERING_EXPERIMENT",
    "NEONOCEAN_DYNAMIC_SCALE",
    "NEONOCEAN_UNIVERSE",
    "NEONOCEAN_MESH",
    "NEONOCEAN_SCIENCE_AUTO",
)

def trial_snapshot_ready(world, release_root, sample, started_wall, active_id):
    """A running process is insufficient: validate the durable head against
    the trial's original backup. Uninitialized worlds must stay distinct.
    """
    from services.world_store import WorldStore
    import hashlib
    import math
    from contextlib import closing
    from .software_release import read
    journal=read(Path(release_root)/"trial.json")
    if not journal or journal.get("worldId","legacy")!=active_id:
        return False
    record=journal.get("worldBackups",{}).get(active_id)
    if not isinstance(record,dict):
        return False
    old_head=0
    old_clock=None
    old_mode=None
    if record.get("existed"):
        backup=Path(release_root)/"trial-worlds"/(active_id+".sqlite3")
        with closing(sqlite3.connect(backup.resolve().as_uri()+"?mode=ro",uri=True)) as db:
            table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshots'").fetchone()
            row=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone() if table else None
            if row:
                old_head=row[0]
                if hashlib.sha256(row[1]).hexdigest()!=row[2]: return False
                old_life=json.loads(row[1])["life"]
                old_clock=old_life["clock"]
                old_mode=old_life.get("mode")
    if sample.get("worldInitialized") is False:
        if old_head or sample.get("saveErrors")!=0:
            return False
        # A healthy empty-world heartbeat cannot override a durable snapshot,
        # including a corrupt head that WorldStore.load() might skip.
        database=Path(world)/"world.sqlite3"
        if not database.exists():
            return not record.get("existed")
        with closing(sqlite3.connect(database.resolve().as_uri()+"?mode=ro",uri=True,timeout=.08)) as db:
            return db.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone() is None
    if sample.get("worldInitialized") is not True or sample.get("saveErrors")!=0:
        return False
    store=WorldStore(world,readonly=True)
    try:
        current=store.load()
        if not current or current["snapshotId"]!=current["headSnapshotId"] or current["snapshotId"]<=old_head or current["savedAt"]<started_wall:
            return False
        data=current["data"]
        life=data["life"]
        clock=life.get("clock")
        if type(clock) not in (int,float) or not math.isfinite(clock) or (old_clock is not None and clock<old_clock):
            return False
        # No accidental bootstrap/mode change, missing balance or corrupt water.
        if (life.get("mode")!=sample.get("lifeMode") or (old_mode is not None and life.get("mode")!=old_mode)
                or not isinstance(data.get("balance"),dict)):
            return False
        stocks=data["balance"].get("stocks")
        if not isinstance(stocks,dict) or not stocks or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in stocks.values()):
            return False
        return True
    finally:
        store.close()

def configure_memory_profile(env, meminfo=None):
    """Conservative defaults for boards with up to 2 GiB installed RAM.
    Explicit operator settings win; no changes to simulation or stored world.
    """
    total=read_meminfo(meminfo).get("MemTotal",0)
    if 0<total<=2*1024*1024:
        env.setdefault("NEONOCEAN_LOW_MEMORY","1")
    if env.get("NEONOCEAN_LOW_MEMORY")=="1":
        tiny=0<total<=1024*1024
        env.setdefault("NEONOCEAN_INTERNAL_SCALE","0.375" if tiny else "0.5")
        env.setdefault("NEONOCEAN_CACHE_STRIDE","3" if tiny else "2")
        env.setdefault("NEONOCEAN_DYNAMIC_SCALE","1")
        env.setdefault("NEONOCEAN_ATLAS","0")

def _run_session(ble=False,headless=False,extra=(),session_env=None,worlds=None,active_id="legacy",migration_attempted=None):
    repo=Path(__file__).resolve().parents[1]
    env=dict(session_env) if session_env is not None else os.environ.copy()
    configure_memory_profile(env)
    # Materialise the versioned NEON-LITE profile before any child process or
    # optional worker is admitted.  Legacy low-memory keys remain compatible;
    # the coordinator is the single authority for newer capability decisions.
    apply_profile(env)
    base=Path(env.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean"
    for key,child in (("WORLD","world"),("SCENE","scenes"),("OTA","ota"),("BINDING","binding"),("GRAPHICS","graphics"),("ECOLOGY","ecology")):
        env.setdefault("NEONOCEAN_"+key+"_ROOT",str(base/child))
    world=Path(env["NEONOCEAN_WORLD_ROOT"])
    world.mkdir(parents=True,exist_ok=True,mode=0o700)
    science_root=Path(worlds.root if worlds is not None else world)
    env.setdefault("NEONOCEAN_SCIENCE_RULES",str(science_root/"science-rules-v1.json"))
    import fcntl
    lock=(world/"engine.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    from services.shared_world_fence import require_startable
    try:
        from services.shared_independent_release import recover_pending, recover_terminal_publication
        from services.shared_v2_store import recover_pending as recover_v2
        recover_terminal_publication(world)  # exact committed resource or birth permit only
        recover_v2(world)
        recover_pending(world)  # engine lock held; exact retained candidate only
        released=require_startable(world,independent_release=True)
        if released is not None: env["NEONOCEAN_SHARED_INDEPENDENT_RELEASE"]="1"
        else: env.pop("NEONOCEAN_SHARED_INDEPENDENT_RELEASE",None)
        from services.shared_control import configure_runtime, managed_runtime_allowed
        # Owner-local preapproved roster provisioning precedes generation
        # creation. No network discovery can create trust on its own.
        enrollment=Path(env.get("NEONOCEAN_SHARED_ENROLLMENT",str(base/"shared-enrollment.json")))
        if (managed_runtime_allowed(env) and env.get("NEONOCEAN_SHARED_OBSERVATION")!="0"
                and (enrollment.exists() or enrollment.is_symlink())):
            try:
                from services.shared_enrollment import apply as apply_enrollment
                identity_root=Path(env.get("NEONOCEAN_SHARED_ROOT",str(base/"shared-identity")))
                policy_path=Path(env.get("NEONOCEAN_SHARED_POLICY",str(base/"shared-policy"/"policy.json")))
                apply_enrollment(identity_root,policy_path,enrollment)
                env.setdefault("NEONOCEAN_SHARED_POLICY",str(policy_path))
            except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.SubprocessError) as exc:
                print("NeonOcean shared enrollment rejected: "+type(exc).__name__,flush=True)
        # Expose a private owner BLE provisioning path even before the
        # first policy exists. The path becomes active only after an actual
        # owner-approved policy is published and a healthy save/restart.
        owner_enrollment=(managed_runtime_allowed(env) and released is not None
                          and released.get("kind")=="resident_escrow_v2"
                          and env.get("NEONOCEAN_SHARED_OBSERVATION")!="0"
                          and not env.get("NEONOCEAN_SHARED_TOPOLOGY")
                          and env.get("NEONOCEAN_SHARED_AUTO_TOPOLOGY","1")=="1"
                          and not any(env.get(k) for k in ("NEONOCEAN_SHARED_V2_FRAME_CONFIG","NEONOCEAN_SHARED_V2_DELIVERY_CONFIG")))
        env.pop("NEONOCEAN_SHARED_OWNER_ENROLLMENT",None)
        if owner_enrollment:
            candidate=Path(env.get("NEONOCEAN_SHARED_POLICY",str(base/"shared-policy"/"policy.json"))).absolute()
            env["NEONOCEAN_SHARED_OWNER_ENROLLMENT"]="1"
            env["NEONOCEAN_SHARED_ENROLLMENT_POLICY"]=str(candidate)
            env["NEONOCEAN_SHARED_ENROLLMENT_ROOT"]=str(Path(env.get("NEONOCEAN_SHARED_ROOT",str(base/"shared-identity"))).absolute())
            if candidate.exists() or candidate.is_symlink(): env.setdefault("NEONOCEAN_SHARED_POLICY",str(candidate))
        # Refresh only automatically provisioned LAN endpoints. Manual
        # topology and explicit frame/delivery configurations remain fixed.
        auto_network=(not env.get("NEONOCEAN_SHARED_TOPOLOGY")
                      and not any(env.get(k) for k in ("NEONOCEAN_SHARED_V2_FRAME_CONFIG","NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"))
                      and env.get("NEONOCEAN_SHARED_AUTO_TOPOLOGY","1")=="1"
                      and env.get("NEONOCEAN_SHARED_AUTO_NETWORK","1")=="1"
                      and env.get("NEONOCEAN_SHARED_OBSERVATION")!="0")
        if auto_network and env.get("NEONOCEAN_SHARED_POLICY") and managed_runtime_allowed(env):
            try:
                from services.shared_network_rebind import refresh as refresh_network
                refresh_network(Path(env["NEONOCEAN_SHARED_POLICY"]))
            except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError): pass
        retirement_pending=False
        membership_pending=False
        env.pop("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH",None)
        if env.get("NEONOCEAN_SHARED_TOPOLOGY") or (env.get("NEONOCEAN_SHARED_AUTO_TOPOLOGY","1")=="1"
                and env.get("NEONOCEAN_SHARED_POLICY") and released and released.get("kind")=="resident_escrow_v2"
                and not any(env.get(k) for k in ("NEONOCEAN_SHARED_V2_FRAME_CONFIG","NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"))):
            try:
                from deployment.shared_provision import configure as provision_shared, RetirementPending, MembershipPending
                provision_shared(env,base,world,released)
            except (OSError,ValueError,sqlite3.Error,KeyError,TypeError,AttributeError) as exc:
                retirement_pending=isinstance(exc,RetirementPending) and not env.get("NEONOCEAN_SHARED_TOPOLOGY")
                membership_pending=isinstance(exc,MembershipPending) and not env.get("NEONOCEAN_SHARED_TOPOLOGY")
                # A provisioning failure must not prevent independent life.
                # Do not inherit partial mutation flags from a failed plan.
                print("NeonOcean shared provisioning rejected: "+type(exc).__name__,flush=True)
                env["NEONOCEAN_SHARED_V2_FRAME"]="0"
                env["NEONOCEAN_SHARED_RESOURCE_FRAME"]="0"
                env.pop("NEONOCEAN_SHARED_V2_FRAME_CONFIG",None)
                env.pop("NEONOCEAN_SHARED_V2_DELIVERY_CONFIG",None)
                if retirement_pending or membership_pending:
                    try:
                        from deployment.shared_provision import recovery_only
                        recovery_only(env,base,world)
                    except (OSError,ValueError,sqlite3.Error,KeyError,TypeError,AttributeError):
                        pass # Remain independent if terminal-only admission fails.
        configure_runtime(env,released)
        from services.shared_control import configured as sharing_configured
        if sharing_configured(env):
            from services.shared_identity import private_dir
            try:
                env.setdefault("NEONOCEAN_SHARED_ROOT",str(base/"shared-identity"))
                if not env.get("NEONOCEAN_SHARED_LAYOUT"):
                    env["NEONOCEAN_SHARED_LAYOUT"]=str(private_dir(base/"shared-display")/"layout.json")
            except (OSError,ValueError):
                # Display calibration must never block independent ecology.
                env.pop("NEONOCEAN_SHARED_LAYOUT",None)
    except BaseException:
        lock.close();raise
    try:
        if b"Raspberry Pi" in Path("/proc/device-tree/model").read_bytes():
            env.setdefault("NEONOCEAN_PI_PROFILE","1")
    except OSError:
        pass
    import secrets
    env["NEONOCEAN_IPC_TOKEN"]=secrets.token_hex(32)
    env.setdefault("NEONOCEAN_IPC_PORT","47831")
    stopping=False
    def stop(signum,frame):
        nonlocal stopping
        stopping=True
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    engine=radio=None
    result=0
    update_requested=False
    switch_requested=False
    migration_requested=False
    display_restart=None
    topology_restart=False
    # Observe only supported automatic configurations, not manual topology.
    # Capture policy once at launch, even if provisioning was blocked by a
    # pending retired debit. New changes may safely retry on a fresh session.
    topology_policy=None
    topology_epoch=env.get("NEONOCEAN_SHARED_MEMBERSHIP_EPOCH")
    if (not env.get("NEONOCEAN_SHARED_TOPOLOGY") and env.get("NEONOCEAN_SHARED_AUTO_TOPOLOGY","1")=="1"
            and env.get("NEONOCEAN_SHARED_POLICY") and released and released.get("kind")=="resident_escrow_v2"):
        try:
            from services.shared_auto import read_policy
            topology_policy=read_policy(Path(env["NEONOCEAN_SHARED_POLICY"]))[0]
            # Explicit configurations are never restarted by this path.
            configured_path=env.get("NEONOCEAN_SHARED_V2_FRAME_CONFIG")
            if configured_path and ".shared-provision-v1/generations/" not in configured_path:
                topology_policy=None
        except (OSError,ValueError,TypeError,KeyError): pass
    topology_poll=0.0
    retirement_poll=0.0
    with tempfile.TemporaryDirectory(prefix="neonocean-",dir=env.get("XDG_RUNTIME_DIR") or None) as runtime:
        env["NEONOCEAN_RUNTIME_DIR"]=runtime
        resource=ResourceCoordinator(runtime,env)
        runtime_coordinator=RuntimeCoordinator()
        runtime_scheduler=runtime_coordinator.scheduler
        for task_name, interval, priority in (
            ("v2_delivery", 10.0, 1), ("shared", 2.0, 0), ("universe", 2.0, 1),
            ("notify", 5.0, 2), ("mesh", 10.0, 2), ("science", 5.0, 3),
            ("thermal", 2.0, 0), ("display", 5.0, 2), ("migration", 300.0, 3),
        ):
            runtime_scheduler.register(task_name, interval, priority=priority, start_at=0.0)

        def task_failed(name, code, detail=None):
            """Apply bounded retry backoff and publish one safe error row."""
            try:
                runtime_coordinator.failure(name, code, detail)
            except (KeyError, ValueError, TypeError):
                # A diagnostics failure must never terminate the ecology
                # owner.  The task names above are fixed, so this is only a
                # defensive fallback for a partially initialized session.
                runtime_coordinator.errors.record(name, code, detail)

        def task_succeeded(name):
            """Clear a previous task backoff after a completed run."""
            try:
                runtime_scheduler.success(name)
            except (KeyError, ValueError, TypeError):
                pass
        # Publish a first bounded profile before radio/renderer admission so a
        # low-memory board never gets a window of uncoordinated LiveView or
        # background work during startup.
        resource.sample(thermal={})
        # Background worlds are an optional consumer.  They never start on
        # the 512 MiB target, while normal ecology/persistence remain active.
        background_allowed=resource.permits("background")
        command=[env.get("GODOT_BIN","godot"),"--path",str(repo/"godot")]
        if headless:
            command.append("--headless")
        command.extend(extra)
        background=BackgroundAdmission(worlds,active_id,env,runtime)
        background_configured=background.enabled
        background.enabled=background_configured and background_allowed
        from deployment.shared_lifecycle import SharedLifecycle
        from services.shared_control import allowed as shared_allowed
        shared=SharedLifecycle(env,repo,runtime,base)
        v2_delivery=None
        science_worker=None

        try:
            try: background.acquire()
            except (OSError,ValueError,sqlite3.Error):
                background.close()
                background.roots.clear()
                background.enabled=False
                env.pop("NEONOCEAN_BACKGROUND_SESSION",None)
                env.pop("NEONOCEAN_BACKGROUND_IDS",None)
            engine=subprocess.Popen(command,cwd=repo,env=env)
            if ble:
                radio=subprocess.Popen([env.get("NEONOCEAN_PYTHON","python3"),"-m","services.bluez_server","--port",env["NEONOCEAN_IPC_PORT"]],cwd=repo,env=env)
            started=time.monotonic()
            started_wall=time.time()
            health=Path(runtime)/"health.json"
            thermal=Thermal()
            memory=MemoryPressure()
            display=DisplayMonitor()
            handover=Handover()

            session_display={}
            # Explicit opt-in only. A manually requested headless session is never reversed.
            suspend_display=env.get("NEONOCEAN_AUTO_RENDER_SUSPEND")=="1" and not headless and env.get("NEONOCEAN_LIVE_CAPTURE")!="1"
            render_suspended=False
            auto_display=not suspend_display and env.get("NEONOCEAN_AUTO_DISPLAY_HANDOVER")=="1" and env.get("NEONOCEAN_MANUAL_HEADLESS")!="1"
            presentation=DisplaySettings(env["NEONOCEAN_GRAPHICS_ROOT"],runtime)
            physical=ModeTransaction(env["NEONOCEAN_GRAPHICS_ROOT"],env) if env.get("NEONOCEAN_PHYSICAL_DISPLAY_CONTROL")=="1" else None
            restore_physical=env.get("NEONOCEAN_RESTORE_PHYSICAL_DISPLAY")=="1"
            while not stopping:
                # Only an explicitly provisioned disposable V2 frame session
                # may start the separate read-only delivery worker.
                if runtime_scheduler.reserve("v2_delivery"):
                    if (env.get("NEONOCEAN_SHARED_V2_FRAME")=="1"
                            and env.get("NEONOCEAN_SHARED_V2_FRAME_CONFIG")
                            and env.get("NEONOCEAN_SHARED_V2_DELIVERY_CONFIG")
                            and managed_runtime_allowed(env)
                            and released is not None and released.get("kind")=="resident_escrow_v2"
                            and resource.permits("mesh")
                            and shared_allowed(worlds.root if worlds is not None else world)
                            and (v2_delivery is None or v2_delivery.poll() is not None)):
                        allowed_keys={"PATH","HOME","USER","LOGNAME","LANG","LC_ALL","TZ","NEONOCEAN_RUNTIME_DIR","NEONOCEAN_WORLD_MASTER","NEONOCEAN_SHARED_V2_FRAME","NEONOCEAN_SHARED_V2_FRAME_CONFIG","NEONOCEAN_SHARED_RESOURCE_FRAME","NEONOCEAN_SHARED_POLICY","NEONOCEAN_SHARED_MEMBERSHIP_EPOCH","NEONOCEAN_MANAGED_RELEASE","NEONOCEAN_RELEASE_ROOT","NEONOCEAN_SHARED_STABLE_RUNTIME"}
                        child_env={k:v for k,v in env.items() if k in allowed_keys or k.startswith("LC_")}
                        try:
                            v2_delivery=subprocess.Popen([env.get("NEONOCEAN_PYTHON","python3"),"-m","deployment.shared_v2_delivery",
                                "--master",str(worlds.root if worlds is not None else world),"--world",str(world),"--runtime",runtime,
                                "--frame-config",env["NEONOCEAN_SHARED_V2_FRAME_CONFIG"],"--delivery-config",env["NEONOCEAN_SHARED_V2_DELIVERY_CONFIG"]],
                                cwd=repo,env=child_env)
                            task_succeeded("v2_delivery")
                        except OSError as exc:
                            task_failed("v2_delivery", "spawn", type(exc).__name__)
                if runtime_scheduler.reserve("shared"):
                    # Readiness, pressure and transitions fence the optional worker.
                    allowed=False
                    if shared.enabled and worlds is not None and not headless and not worlds.transitioning():
                        try:
                            if health.stat().st_size<=262144:
                                sample=json.loads(health.read_text())
                                allowed=(resource.state.level<2 and sample.get("worldInitialized") is True and sample.get("enginePid")==engine.pid and sample.get("worldScope")==worlds.context() and 0<=time.time()-float(sample["timestamp"])<=6 and sample.get("thermalLevel")==0 and sample.get("memoryLevel")==0 and sample.get("displayV1",{}).get("renderSuspended") is False)
                        except (OSError,ValueError,KeyError,TypeError,AttributeError): pass
                    shared.tick(allowed)
                if worlds is not None:
                    state=worlds.read()
                    if state.get("last") and state["last"]["state"]=="activating" and health.exists():
                        try:
                            sample=json.loads(health.read_text())
                            if sample.get("worldInitialized") is True and not sample.get("saveErrors",1) and worlds.snapshot(active_id):
                                worlds.finish(active_id,True)
                        except (OSError,ValueError,sqlite3.Error): pass
                    # Five-ocean initialization is a default-on, bounded
                    # coordinator over the existing durable world transition.
                    # It never writes ecology directly and pauses on any error.
                    if runtime_scheduler.reserve("universe"):
                        try:
                            from services.universe import Universe
                            Universe(worlds).tick()
                            task_succeeded("universe")
                        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as exc:
                            task_failed("universe", "tick", type(exc).__name__)
                    # PUSH synchronization is local and post-commit only.  It
                    # imports the active world's durable outbox into the
                    # provider-neutral sidecar; it never sends APNs traffic.
                    if runtime_scheduler.reserve("notify"):
                        if resource.permits("auxiliary"):
                            try:
                                from services.notify import Notify
                                Notify(worlds.root).sync_active(worlds)
                                task_succeeded("notify")
                            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as exc:
                                task_failed("notify", "sync", type(exc).__name__)
                    if runtime_scheduler.reserve("mesh"):
                        if resource.permits("mesh"):
                            try:
                                from services.mesh import Mesh
                                Mesh(worlds.root).sweep_expired()
                                task_succeeded("mesh")
                            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as exc:
                                task_failed("mesh", "sweep", type(exc).__name__)
                    # Science acquisition is a bounded, single-flight
                    # auxiliary job.  Keep network IO off the render/snapshot
                    # loop; the coordinator may defer it under pressure.
                    if runtime_scheduler.reserve("science"):
                        if (resource.permits("science") and (science_worker is None or not science_worker.is_alive())
                                and runtime_coordinator.single_flight.try_acquire("science")):
                            import threading
                            from services.science_auto import ScienceAuto
                            science_root=Path(worlds.root if worlds is not None else world)
                            science_resource={"level":resource.state.level,"stale":False}
                            def run_science(root=science_root, budget=science_resource):
                                completed=False
                                try:
                                    ScienceAuto(root).run_once(resource=budget, max_sources=1)
                                    completed=True
                                except (OSError,ValueError,KeyError,TypeError,sqlite3.Error,ConnectionError) as exc:
                                    task_failed("science", "run_once", type(exc).__name__)
                                finally:
                                    if completed:
                                        task_succeeded("science")
                                    runtime_coordinator.single_flight.release("science")
                            science_worker=threading.Thread(target=run_science, name="neonocean-science", daemon=True)
                            science_worker.start()
                    state=worlds.read()
                    if state.get("pending") and time.monotonic()-started>=5:
                        if live_switch_eligible(env,background,state["pending"]):
                            handover_switch=LiveSwitch(runtime,engine,background,worlds,env,state)
                            prepared=False
                            try:
                                prepared=handover_switch.prepare()
                            except (OSError,ValueError,KeyError,TypeError,sqlite3.Error): pass
                            if prepared:
                                try:
                                    shared.stop()
                                    # Stop old environment-bound BLE/LAN owner before activation.
                                    if radio is not None:
                                        radio.terminate()
                                        try: radio.wait(timeout=5)
                                        except subprocess.TimeoutExpired:
                                            radio.kill();radio.wait()
                                        radio=None
                                    (Path(runtime)/"radio-ready").unlink(missing_ok=True)
                                    (Path(runtime)/"pairing.json").unlink(missing_ok=True)
                                    handover_switch.activate_and_bind(require_frame=not headless)
                                    target=handover_switch.target
                                    old=active_id
                                    # Both existing descriptors remain locked; exchange roles.
                                    target_lock=background.locks.pop(target)
                                    background.locks[old]=lock
                                    lock=target_lock
                                    background.roots={old:handover_switch.source_roots}
                                    background.opening={old:handover_switch.before[old]}
                                    background.active=target
                                    active_id=target
                                    env.update({"NEONOCEAN_"+k.upper()+"_ROOT":value for k,value in handover_switch.target_roots.items()})
                                    env["NEONOCEAN_WORLD_ID"]=target
                                    env["NEONOCEAN_IPC_TOKEN"]=handover_switch.token
                                    world=Path(env["NEONOCEAN_WORLD_ROOT"])
                                    background.publish(allow_admit=False)
                                    handover_switch.release(require_frame=not headless)
                                    if ble:
                                        radio=subprocess.Popen([env.get("NEONOCEAN_PYTHON","python3"),"-m","services.bluez_server","--port",env["NEONOCEAN_IPC_PORT"]],cwd=repo,env=env)
                                    started=time.monotonic()
                                    started_wall=time.time()
                                    continue
                                except (OSError,ValueError,KeyError,TypeError,sqlite3.Error,subprocess.SubprocessError):
                                    # Do not let an uncertain binding write another snapshot.
                                    if engine.poll() is None: engine.kill();engine.wait()
                                    if radio is not None and radio.poll() is None:
                                        radio.terminate()
                                        try: radio.wait(timeout=5)
                                        except subprocess.TimeoutExpired: radio.kill();radio.wait()
                                    state=worlds.read()
                                    if (state.get("last") or {}).get("state")=="activating":
                                        worlds.finish(state["active"],False)
                                    elif state.get("pending"):
                                        worlds.fail_pending(state["active"])
                                    result=80 # restart the durable manifest's chosen world
                                    break
                            # Pre-activation failure: old process still owns both worlds.
                            switch_requested=True
                            break
                        if time.time()-worlds.path.stat().st_mtime>=5:
                            switch_requested=True
                            break
                if runtime_scheduler.reserve("thermal"):
                    memory_sample=memory.sample()
                    thermal_sample=thermal.read() if env.get("NEONOCEAN_PI_PROFILE")=="1" else {}
                    resource.sample(thermal=thermal_sample)
                    atomic_json(Path(runtime)/"memory.json",memory_sample)
                    # A constrained/critical profile is persisted for the
                    # renderer and companion diagnostics; it is bounded and
                    # contains no world identities or transport secrets.
                    background.enabled=background_configured and resource.permits("background")
                    try: background.publish()
                    except (OSError,ValueError,sqlite3.Error): pass
                    try:
                        state_display=display.sample()
                        if runtime_scheduler.reserve("display"):
                            if physical is not None:
                                try:
                                    atomic_json(physical.root/"physical-guardian.json",{"version":1,"pid":os.getpid()})
                                    physical.recover()
                                    if restore_physical and not physical.read().get("pending"):
                                        physical.restore()
                                        restore_physical=False
                                except (OSError,ValueError,subprocess.SubprocessError): pass
                            report=session_outputs(env)
                            session_display=session_summary(report)
                            if suspend_display:
                                drm=inventory()
                                spi=spi_inventory()
                                # Unknown output state or a newly detected SPI device must wake rendering.
                                if not report.get("available") or not drm.get("connectors") or spi.get("spiDevices") or spi.get("panelRisk") or any(r.get("status")!="disconnected" or "-HDMI-" not in r.get("connector","") for r in drm["connectors"]) or any(r.get("activeMode") or r.get("connected") is not False for r in report.get("outputs",[])):
                                    render_suspended=False
                                    handover.sample(False,drm,report,spi)
                                elif handover.sample(render_suspended,drm,report,spi) is True and not presentation.read()["pending"]:
                                    render_suspended=True
                            if auto_display and time.monotonic()-started>=30 and not presentation.read()["pending"]:
                                release=env.get("NEONOCEAN_RELEASE_ROOT")
                                ready=env.get("NEONOCEAN_LAUNCH_READY")
                                if not (release and (Path(release)/"trial.json").exists()) and (not ready or Path(ready).exists()) and health.exists() and time.time()-health.stat().st_mtime<5:
                                    sample=json.loads(health.read_text())
                                    if sample.get("saveErrors")==0 and sample.get("worldInitialized") is True:
                                        display_restart=handover.sample(headless,inventory(),report,spi_inventory())
                            task_succeeded("display")
                        atomic_json(Path(runtime)/"display.json",{**state_display,**session_display,"suspendRender":render_suspended and not presentation.read()["pending"]})
                        presentation.settle()
                        if display_restart is not None:
                            break
                    except (OSError,ValueError) as exc:
                        task_failed("display", "observation", type(exc).__name__)
                        # Display observation cannot terminate the ecology session.
                    if env.get("NEONOCEAN_PI_PROFILE")=="1":
                        atomic_json(Path(runtime)/"thermal.json",thermal_sample)
                    atomic_json(Path(runtime)/"coordinator-v1.json",runtime_coordinator.snapshot())
                # Owner policy changes are rare; restart only with a healthy
                # saved world, never during a pending switch or OTA trial.
                if (topology_policy is not None or owner_enrollment) and time.monotonic()>=topology_poll:
                    topology_poll=time.monotonic()+5
                    try:
                        from services.shared_control import managed_runtime_allowed
                        policy_path=Path(env.get("NEONOCEAN_SHARED_POLICY",env.get("NEONOCEAN_SHARED_ENROLLMENT_POLICY","")))
                        from services.shared_auto import read_policy
                        if auto_network and managed_runtime_allowed(env):
                            try:
                                from services.shared_network_rebind import refresh as refresh_network
                                refresh_network(policy_path)
                            except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError): pass
                        current_policy=read_policy(policy_path)[0]
                        from deployment.shared_provision import membership_epoch
                        current_epoch=membership_epoch(env,base,current_policy)
                        epoch_ready=(current_epoch is not None and current_epoch!=topology_epoch
                                     and (membership_pending or topology_epoch is not None))
                        retry_ready=False
                        if retirement_pending and current_policy==topology_policy and time.monotonic()>=retirement_poll:
                            retirement_poll=time.monotonic()+30
                            from deployment.shared_provision import retirement_ready
                            retry_ready=retirement_ready(env,base,world)
                        if ((current_policy!=topology_policy or retry_ready or epoch_ready) and managed_runtime_allowed(env)
                                and worlds is not None and not worlds.transitioning()
                                and health.exists() and time.time()-health.stat().st_mtime<5):
                            sample=json.loads(health.read_text())
                            if sample.get("worldInitialized") is True and sample.get("saveErrors")==0 and float(sample.get("savedAt",0))>=started_wall:
                                topology_restart=True
                                break
                    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error): pass
                marker=Path(runtime)/"software-restart"
                if env.get("NEONOCEAN_MANAGED_RELEASE")=="1" and marker.exists() and time.time()-marker.stat().st_mtime>=1.0:
                    update_requested=True
                    break
                ready=env.get("NEONOCEAN_LAUNCH_READY")
                # Live scheduling is separately opt-in. Never interrupt a
                # trial launch, pending switch, failed save, or stale heartbeat.
                if (worlds is not None and migration_attempted is not None
                        and env.get("NEONOCEAN_AUTO_MIGRATION")=="1"
                        and env.get("NEONOCEAN_LIVE_MIGRATION")=="1"
                        and runtime_scheduler.reserve("migration")):
                    if (not ready or Path(ready).exists()) and health.exists() and time.time()-health.stat().st_mtime<5:
                        try:
                            sample=json.loads(health.read_text())
                            if sample.get("worldInitialized") is True and not sample.get("saveErrors",1) and float(sample.get("savedAt",0))>=started_wall:
                                from services.world_migration import seasonal_preview
                                candidate=seasonal_preview(worlds)
                                if candidate is not None and candidate[0]==active_id and candidate not in migration_attempted:
                                    migration_attempted.add(candidate)
                                    migration_requested=True
                                    break
                            task_succeeded("migration")
                        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as exc:
                            task_failed("migration", "preview", type(exc).__name__)
                if ready and not Path(ready).exists() and time.monotonic()-started>=20 and health.exists() and time.time()-health.stat().st_mtime<5 and (not ble or Path(runtime,"radio-ready").exists()):
                    try:
                        sample=json.loads(health.read_text())
                        release_root=env.get("NEONOCEAN_RELEASE_ROOT")
                        trial=bool(release_root and (Path(release_root)/"trial.json").exists())
                        healthy=not sample.get("saveErrors",1) and (sample.get("worldInitialized") is False or float(sample.get("savedAt",0))>=started_wall)
                        if healthy and (not trial or trial_snapshot_ready(world,release_root,sample,started_wall,active_id)):
                            Path(ready).touch()
                    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                        pass
                if engine.poll() is not None:
                    result=engine.returncode or 0
                    print(f"NeonOcean engine exited code={engine.returncode} elapsed={time.monotonic()-started:.1f}s heartbeat={health.exists()}",flush=True)
                    break
                if radio is not None and radio.poll() is not None:
                    print(f"NeonOcean radio exited code={radio.returncode} elapsed={time.monotonic()-started:.1f}s heartbeat={health.exists()}",flush=True)
                    result=1
                    break
                # A missing or stale heartbeat signals a wedged engine, not low FPS.
                if time.monotonic()-started>45 and (not health.exists() or time.time()-health.stat().st_mtime>30):
                    result=1
                    print(f"NeonOcean heartbeat stale elapsed={time.monotonic()-started:.1f}s exists={health.exists()} enginePid={engine.pid}",flush=True)
                    break
                time.sleep(.25)
        finally:
            if v2_delivery is not None and v2_delivery.poll() is None:
                v2_delivery.terminate()
                try: v2_delivery.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    v2_delivery.kill();v2_delivery.wait()
            shared.stop()
            if env.get("NEONOCEAN_PHYSICAL_DISPLAY_CONTROL")=="1":
                try: (Path(env["NEONOCEAN_GRAPHICS_ROOT"])/"physical-guardian.json").unlink(missing_ok=True)
                except OSError: pass
            if radio is not None and radio.poll() is None:
                radio.terminate()
            if engine is not None and engine.poll() is None:
                Path(runtime,"stop").touch()
                try:
                    engine.wait(timeout=20)
                    if engine.returncode and not result:
                        result=1
                except subprocess.TimeoutExpired:
                    engine.kill()
                    engine.wait()
                    result=1
            if radio is not None and radio.poll() is None:
                try:
                    radio.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    radio.kill()
                    radio.wait()
            if not result and engine is not None and background.roots:
                if not Path(runtime,"save-ok").exists() or not background.verify_closed():
                    result=1
                    print("NeonOcean background save barrier incomplete",flush=True)
            if science_worker is not None and science_worker.is_alive():
                science_worker.join(timeout=3)
            background.close()
        if display_restart is not None:
            result=(78 if display_restart else 79) if not result and Path(runtime,"save-ok").exists() else 1
        elif topology_restart:
            result=81 if not result and Path(runtime,"save-ok").exists() else 1
        elif switch_requested:
            if not result and Path(runtime,"save-ok").exists(): result=76
            else: result=1
        elif migration_requested:
            if not result and Path(runtime,"save-ok").exists(): result=77
            else: result=1
        elif update_requested:
            if not result and Path(runtime,"save-ok").exists():
                result=75
            else:
                result=1
        lock.close()
    return result

def run(ble=False,headless=False,extra=()):
    from services.worlds import Worlds
    import fcntl
    env=os.environ.copy()
    # Development features default on; explicit diagnostic overrides win.
    # Keep mutually exclusive lifecycle transports and physical-device policies
    # under their existing admission/ownership checks.
    for flag in DEFAULT_ON_FEATURE_FLAGS:
        env.setdefault(flag,"1")
    # Check the entry script before touching the durable world or starting radios.
    repo=Path(__file__).resolve().parents[1]
    result=check_script(env.get("GODOT_BIN","godot"),repo/"godot","res://render/ocean_view.gd",env=env)
    if result != 0:
        print(f"NeonOcean boot preflight failed code={result}; world and radio not started",flush=True)
        return result
    base=Path(env.get("XDG_DATA_HOME",Path.home()/".local/share"))/"neonocean"
    master=Path(env.get("NEONOCEAN_WORLD_ROOT",str(base/"world")))
    master.mkdir(parents=True,exist_ok=True,mode=0o700)
    worlds=Worlds(master)
    # Explicit disposable terminal maintenance can reconcile BEFORE
    # the supervisor takes the master lock. It remains available to
    # return signed receipts after independent engine launch.
    from deployment.shared_terminal_lifecycle import TerminalLifecycle
    # One supervisor across all world roots; each engine also holds its old lock.
    with TerminalLifecycle(env,worlds), (master/"supervisor.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        env["NEONOCEAN_LEGACY_SCENE_ROOT"]=env.get("NEONOCEAN_SCENE_ROOT",str(base/"scenes"))
        env["NEONOCEAN_LEGACY_ECOLOGY_ROOT"]=env.get("NEONOCEAN_ECOLOGY_ROOT",str(base/"ecology"))
        migration_attempted=set()
        env["NEONOCEAN_MANUAL_HEADLESS"]="1" if headless else "0"
        while True:
            # Default off. Live maintenance requires a separate explicit opt-in.
            if env.get("NEONOCEAN_AUTO_MIGRATION")=="1":
                from services.world_migration import seasonal_pass_locked
                try:
                    outcome=seasonal_pass_locked(worlds)
                    print("NeonOcean seasonal migration:",json.dumps(outcome),flush=True)
                except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as exc:
                    print("NeonOcean seasonal migration skipped:",type(exc).__name__,flush=True)
            active=worlds.renew_activation()["worldId"]
            child=dict(env,NEONOCEAN_WORLD_MASTER=str(master),NEONOCEAN_WORLD_ID=active,NEONOCEAN_WORLD_ROOT=str(worlds.world_root(active)))
            if active!="legacy":
                root=worlds.world_root(active).parent
                child["NEONOCEAN_SCENE_ROOT"]=str(root/"scenes")
                child["NEONOCEAN_ECOLOGY_ROOT"]=str(root/"ecology")
                child["NEONOCEAN_OFFLINE_LIFE"]="0"
            result=_run_session(ble,headless,extra,child,worlds,active,migration_attempted)
            if result in (80,81):
                continue
            if result in (78,79):
                headless=result==78
                continue
            if result==77:
                # The next pass revalidates both snapshots under the master
                # lock; activation epoch fences the disconnected mobile session.
                continue
            if result==76:
                source=worlds.read()["active"]
                try: worlds.activate(source)
                except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
                    worlds.fail_pending(source)
                continue
            state=worlds.read()
            if result not in (0,75) and state.get("last") and state["last"]["state"]=="activating":
                worlds.finish(state["active"],False)
                continue
            if result not in (0,75): worlds.fail_pending(state["active"])
            return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--ble",action="store_true")
    p.add_argument("--headless",action="store_true")
    args,extra=p.parse_known_args()
    return run(args.ble,args.headless,extra)
if __name__=="__main__":
    raise SystemExit(main())
