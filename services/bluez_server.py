"""Linux BlueZ GATT peripheral. Run as module, with system D-Bus access."""
import argparse
import logging
import os
import re
import signal
import time
import threading
import subprocess
from .lan import LAN
from .liveview_router import create_live_service, request_media_reset, media_idle
from .liveview_evidence import EvidenceSampler
from .liveview_wire import LiveWireError
from pathlib import Path
from .binding import Binding, identity
from .pairing_agent import Agent, PATH as AGENT_PATH
from .neonpack import atomic_json
from .software_ota import SoftwareOTA
from .graphics import Graphics
from .ecology_settings import EcologySettings

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from .feeding import Feeding, ack, VERSION, BEGIN, STREAM, END
from .ipc import EngineClient
from .scenes import Scenes
from .device import Device
from .ota import OTA, MAX_FRAME, DATA as OTA_DATA, BEGIN as OTA_BEGIN, QUERY as OTA_QUERY, VERIFY as OTA_VERIFY, INSTALL as OTA_INSTALL, CANCEL as OTA_CANCEL, SELECT as OTA_SELECT, ACK_FRAME as OTA_ACK_FRAME, CATALOG as OTA_CATALOG, SELECT_CATALOG as OTA_SELECT_CATALOG, CREATOR_CHUNK, CREATOR_COMMIT, CREATOR_REVOKE

BLUEZ = "org.bluez"
OM = "org.freedesktop.DBus.ObjectManager"
PROPS = "org.freedesktop.DBus.Properties"
GATT = "org.bluez.GattService1"
CHAR = "org.bluez.GattCharacteristic1"
ADV = "org.bluez.LEAdvertisement1"
BASE = "/org/neonocean"
SERVICE = "8d7e0001-6b5a-4c99-a110-4e454f4e0001"
CONTROL = "8d7e0002-6b5a-4c99-a110-4e454f4e0001"
STREAM_UUID = "8d7e0003-6b5a-4c99-a110-4e454f4e0001"
STATUS = "8d7e0004-6b5a-4c99-a110-4e454f4e0001"
INFO = "8d7e0005-6b5a-4c99-a110-4e454f4e0001"
OTA_SERVICE = "8d7e0010-6b5a-4c99-a110-4e454f4e0001"
OTA_CONTROL = "8d7e0011-6b5a-4c99-a110-4e454f4e0001"
OTA_STREAM = "8d7e0012-6b5a-4c99-a110-4e454f4e0001"
OTA_STATUS = "8d7e0013-6b5a-4c99-a110-4e454f4e0001"
SCENE_SERVICE = "8d7e0020-6b5a-4c99-a110-4e454f4e0001"
SCENE_CONTROL = "8d7e0021-6b5a-4c99-a110-4e454f4e0001"
SCENE_DATA = "8d7e0022-6b5a-4c99-a110-4e454f4e0001"
SCENE_STATUS = "8d7e0023-6b5a-4c99-a110-4e454f4e0001"
DEVICE_SERVICE="8d7e0030-6b5a-4c99-a110-4e454f4e0001"
DEVICE_CONTROL="8d7e0031-6b5a-4c99-a110-4e454f4e0001"
DEVICE_DATA="8d7e0032-6b5a-4c99-a110-4e454f4e0001"
DEVICE_STATUS="8d7e0033-6b5a-4c99-a110-4e454f4e0001"
BIND_SERVICE="8d7e0040-6b5a-4c99-a110-4e454f4e0001"
BIND_INFO="8d7e0041-6b5a-4c99-a110-4e454f4e0001"
BIND_CONTROL="8d7e0042-6b5a-4c99-a110-4e454f4e0001"
BIND_STATUS="8d7e0043-6b5a-4c99-a110-4e454f4e0001"
BIND_MEMBERS="8d7e0044-6b5a-4c99-a110-4e454f4e0001"
BIND_FAMILY="8d7e0045-6b5a-4c99-a110-4e454f4e0001"
SOFTWARE_SERVICE="8d7e0050-6b5a-4c99-a110-4e454f4e0001"
SOFTWARE_CONTROL="8d7e0051-6b5a-4c99-a110-4e454f4e0001"
SOFTWARE_STATUS="8d7e0052-6b5a-4c99-a110-4e454f4e0001"
GRAPHICS_SERVICE="8d7e0060-6b5a-4c99-a110-4e454f4e0001"
GRAPHICS_CONTROL="8d7e0061-6b5a-4c99-a110-4e454f4e0001"
GRAPHICS_STATUS="8d7e0062-6b5a-4c99-a110-4e454f4e0001"
DISPLAY_CONTROL="8d7e0063-6b5a-4c99-a110-4e454f4e0001"
DISPLAY_STATUS="8d7e0064-6b5a-4c99-a110-4e454f4e0001"
RENDER_CONTROL="8d7e0065-6b5a-4c99-a110-4e454f4e0001"
RENDER_STATUS="8d7e0066-6b5a-4c99-a110-4e454f4e0001"
ECO_SERVICE="8d7e0070-6b5a-4c99-a110-4e454f4e0001"
ECO_CONTROL="8d7e0071-6b5a-4c99-a110-4e454f4e0001"
ECO_STATUS="8d7e0072-6b5a-4c99-a110-4e454f4e0001"
ECO_COMBAT="8d7e0073-6b5a-4c99-a110-4e454f4e0001"
ECO_MODE="8d7e0074-6b5a-4c99-a110-4e454f4e0001"
ECO_BALANCE="8d7e0075-6b5a-4c99-a110-4e454f4e0001"
ECO_LIFETIME="8d7e0076-6b5a-4c99-a110-4e454f4e0001"
LAN_SERVICE="8d7e0080-6b5a-4c99-a110-4e454f4e0001"
LAN_TICKET="8d7e0081-6b5a-4c99-a110-4e454f4e0001"
LAN_WRITE="8d7e0082-6b5a-4c99-a110-4e454f4e0001"
LAN_RESOURCE="8d7e0083-6b5a-4c99-a110-4e454f4e0001"
LAN_SETTINGS="8d7e0084-6b5a-4c99-a110-4e454f4e0001"
LAN_SESSION="8d7e0085-6b5a-4c99-a110-4e454f4e0001"
LAN_EVENTS="8d7e0086-6b5a-4c99-a110-4e454f4e0001"


class NotPermitted(dbus.DBusException):
    _dbus_error_name = "org.bluez.Error.NotPermitted"


class InvalidArgs(dbus.DBusException):
    _dbus_error_name = "org.bluez.Error.InvalidArguments"


def byte_array(data):
    return dbus.Array([dbus.Byte(x) for x in data], signature="y")


class Object(dbus.service.Object):
    def __init__(self, bus, path, iface):
        self.path, self.iface = path, iface
        super().__init__(bus, path)

    @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        if interface != self.iface:
            raise InvalidArgs("unknown interface")
        return self.properties()

    @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
    def Get(self, interface, prop):
        return self.GetAll(interface)[prop]

    @dbus.service.signal(PROPS, signature="sa{sv}as")
    def PropertiesChanged(self, interface, changed, invalidated):
        pass


class Service(Object):
    def __init__(self, bus, index=0, uuid=SERVICE):
        self.uuid = uuid
        super().__init__(bus, BASE + "/service" + str(index), GATT)

    def properties(self):
        return {"UUID": self.uuid, "Primary": dbus.Boolean(True),
                "Includes": dbus.Array([], signature="o")}


class Characteristic(Object):
    def __init__(self, app, index, uuid, flags, role, service=None):
        self.app, self.uuid, self.flags, self.role = app, uuid, flags, role
        if app.binding is not None and not role.startswith("bind_"):
            self.flags = [flag.replace("encrypt-read","encrypt-authenticated-read").replace("encrypt-write","encrypt-authenticated-write") for flag in flags if flag != "notify"]
        self.notifying = False
        self.service = service or app.service
        self.value = ack() if role == "status" else bytes([VERSION, 1 | (2 if app.ota else 0) | (4 if app.scenes else 0) | (8 if app.device else 0) | (16 if app.binding else 0) | (32 if app.software else 0) | (64 if app.graphics else 0) | (128 if app.ecology_settings else 0)])
        if role == "device_status":
            self.value=app.device.ack(0,0)
        if role == "scene_status":
            self.value = app.scenes.ack(0,0)
        if role == "ota_status":
            self.value = OTA_ACK_FRAME.pack(1, 144, 0, 0, 0, 0, 0)
        super().__init__(app.bus, self.service.path + "/char" + str(index), CHAR)

    def properties(self):
        props = {"UUID": self.uuid, "Service": dbus.ObjectPath(self.service.path),
                 "Flags": dbus.Array(self.flags, signature="s")}
        if self.app.binding is None and self.role in ("status", "info", "ota_status", "scene_status","device_status"):
            props["Value"] = byte_array(self.value)
        if "notify" in self.flags:
            props["Notifying"] = dbus.Boolean(self.notifying)
        return props

    @dbus.service.method(CHAR, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        if self.role in ("bind_info","bind_status","bind_members","bind_family"):
            if self.role=="bind_info":
                data=self.app.binding.info()
            else:
                path,info=self.app.peer(options)
                try:
                    key=identity(info)
                    if self.role=="bind_members":
                        data=self.app.binding.members(key)
                    elif self.role=="bind_family":
                        data=self.app.binding.family(key)
                    else:
                        slot,role=self.app.binding.role(key)
                        data=bytes([1,0,slot,role,len(self.app.binding.phones()),int(self.app.binding.active())])
                except ValueError as exc:
                    raise NotPermitted(str(exc)) from exc
            offset=int(options.get("offset",0))
            if offset>len(data):
                raise InvalidArgs("offset")
            return byte_array(data[offset:])
        self.app.authorize(options,self.role)
        if self.role in ("lan_write","lan_resource","lan_settings","lan_events"):
            return byte_array(bytes([1]) if int(options.get("offset",0))==0 else b"")
        if self.role in ("lan_ticket","lan_session"):
            try:
                data=self.app.lan.ticket(str(options.get("device")),self.app.transaction_owner,self.role=="lan_session")
            except (ValueError,OSError):
                # Optional transport unavailable is not an ATT failure: some clients
                # quarantine a link on any read error. Return version 0, keep BLE ready.
                data=b"\x00"
            offset=int(options.get("offset",0))
            if not 0<=offset<=len(data):
                raise InvalidArgs("offset")
            return byte_array(data[offset:])
        if self.role in ("ecology_combat","ecology_mode","ecology_balance","ecology_lifetime"):
            data={"ecology_mode":self.app.ecology_settings.mode_status,"ecology_combat":self.app.ecology_settings.combat_status,"ecology_balance":self.app.ecology_settings.balance_status,"ecology_lifetime":self.app.ecology_settings.lifetime_status}[self.role]()
            offset=int(options.get("offset",0))
            if offset>len(data):
                raise InvalidArgs("invalid offset")
            return byte_array(data[offset:])
        if self.role in ("software_status","graphics_status","ecology_status"):
            target={"software_status":self.app.software,"graphics_status":self.app.graphics,"ecology_status":self.app.ecology_settings}[self.role]
            data=(target.presentation if self.uuid==DISPLAY_STATUS else target.ceiling if self.uuid==RENDER_STATUS else target).status()
            offset=int(options.get("offset",0))
            if offset>len(data):
                raise InvalidArgs("invalid offset")
            return byte_array(data[offset:])
        if self.role not in ("status", "info", "ota_status", "scene_status","device_status"):
            raise NotPermitted("not readable")
        offset = int(options.get("offset", 0))
        if offset > len(self.value):
            raise InvalidArgs("invalid offset")
        return byte_array(self.value[offset:])

    @dbus.service.method(CHAR, in_signature="aya{sv}", out_signature="")
    def WriteValue(self, value, options):
        raw = bytes(value)
        if self.app.software and self.app.software.installing():
            raise NotPermitted("software restart queued")
        if self.role=="bind_control":
            if int(options.get("offset",0)) or options.get("prepare-authorize"):
                raise NotPermitted("prepared write")
            self.app.bind_command(options,raw)
            return
        owner = self.app.authorize(options,self.role)
        worlds=getattr(self.app.scenes,"worlds",None)
        release=os.getenv("NEONOCEAN_RELEASE_ROOT")
        if release and (Path(release)/"trial.json").exists() and self.role not in ("device_control","device_data","scene_control","scene_data"):
            raise NotPermitted("software trial pending")
        if worlds is not None and worlds.transitioning() and self.role not in ("device_control","device_data","scene_control","scene_data"):
            raise NotPermitted("world transition pending")
        if int(options.get("offset", 0)) or options.get("prepare-authorize"):
            raise NotPermitted("prepared/offset writes unsupported")
        if worlds is not None and self.role in ("ecology_control","ecology_combat","ecology_mode","ecology_balance","ecology_lifetime"):
            raise NotPermitted("world-scoped setting required")
        if self.role in ("ecology_combat","ecology_mode","ecology_balance","ecology_lifetime"):
            try:
                {"ecology_mode":self.app.ecology_settings.write_mode,"ecology_combat":self.app.ecology_settings.write_combat,"ecology_balance":self.app.ecology_settings.write_balance,"ecology_lifetime":self.app.ecology_settings.write_lifetime}[self.role](raw)
            except (ValueError,OSError) as exc:
                raise NotPermitted(str(exc)) from exc
            return
        if self.role in ("graphics_control","ecology_control"):
            try:
                target=self.app.graphics if self.role=="graphics_control" else self.app.ecology_settings
                if self.uuid in (DISPLAY_CONTROL,RENDER_CONTROL):
                    self.app.feeding.expire()
                    if self.app.feeding.active is not None or (self.app.ota and (self.app.ota.future is not None or self.app.ota.state.get("phase") in (1,2,3,4))) or (self.app.scenes and self.app.scenes.transfer and self.app.scenes.clock()-self.app.scenes.transfer["last"]<=60):
                        raise ValueError("busy")
                    target=target.presentation if self.uuid==DISPLAY_CONTROL else target.ceiling
                target.write(raw)
            except (ValueError,OSError) as exc:
                raise NotPermitted(str(exc)) from exc
            return
        if self.role=="software_control":
            self.app.feeding.expire()
            resource_busy=self.app.ota is not None and (self.app.ota.future is not None or self.app.ota.state.get("phase") in (1,2,3,4))
            scene_busy=self.app.scenes is not None and self.app.scenes.transfer is not None and self.app.scenes.clock()-self.app.scenes.transfer["last"]<=60
            try:
                self.app.software.handle(raw,self.app.feeding.active is not None or resource_busy or scene_busy)
            except ValueError as exc:
                raise NotPermitted(str(exc)) from exc
            return
        if len(raw) < 2 or len(raw) > (MAX_FRAME if self.role in ("ota_data","scene_data","device_data") else 20):
            raise InvalidArgs("invalid compact frame")
        if self.role in ("device_control","device_data"):
            if raw[1] not in ((33,) if self.role=="device_data" else (32,34,35,36)):
                raise InvalidArgs("opcode on wrong device characteristic")
            self.app.feeding.expire()
            self.app.device_status.publish(self.app.device.handle(self.app.transaction_owner,raw,self.app.feeding.active is not None))
            return
        if self.role in ("scene_control","scene_data"):
            if raw[1] not in ((33,) if self.role=="scene_data" else (32,34,35,36)):
                raise InvalidArgs("opcode on wrong scene characteristic")
            self.app.feeding.expire()
            # The new enrollment operations use the existing owner-only
            # scene lane. Legacy allow-address sessions cannot supply a
            # bonded owner identity to the enrollment command.
            self.app.scene_status.publish(self.app.scenes.handle(self.app.transaction_owner,raw,self.app.feeding.active is not None))
            return
        if self.role in ("ota_control", "ota_data"):
            permitted = (OTA_DATA,) if self.role == "ota_data" else (OTA_BEGIN, OTA_QUERY, OTA_VERIFY, OTA_INSTALL, OTA_CANCEL, OTA_SELECT, OTA_CATALOG, OTA_SELECT_CATALOG, CREATOR_CHUNK, CREATOR_COMMIT, CREATOR_REVOKE)
            if raw[1] not in permitted:
                raise InvalidArgs("opcode on wrong OTA characteristic")
            self.app.feeding.expire()
            # Same allowlisted identity persists across reconnect / adapter path changes.
            value = self.app.ota.handle(self.app.transaction_owner, raw, self.app.feeding.active is not None)
            self.app.ota_status.publish(value)
            return
        if self.role == "control":
            permitted = (BEGIN, END)
        elif self.role == "stream":
            permitted = (STREAM,)
        else:
            raise NotPermitted("not writable")
        if raw[1] not in permitted:
            raise InvalidArgs("opcode on wrong characteristic")
        self.app.status.publish(self.app.feeding.handle(owner, raw))

    @dbus.service.method(CHAR, in_signature="", out_signature="")
    def StartNotify(self):
        if "notify" not in self.flags:
            raise NotPermitted("not notifiable")
        self.notifying = True
        self.PropertiesChanged(CHAR, {"Notifying": dbus.Boolean(True)}, [])

    @dbus.service.method(CHAR, in_signature="", out_signature="")
    def StopNotify(self):
        self.notifying = False
        self.PropertiesChanged(CHAR, {"Notifying": dbus.Boolean(False)}, [])

    def publish(self, value):
        self.value = value
        if self.notifying and "notify" in self.flags:
            self.PropertiesChanged(CHAR, {"Value": byte_array(value)}, [])


class Application(dbus.service.Object):
    def __init__(self, bus, allowed, feeding, ota=None, scenes=None, device=None, binding=None, adapter=None, changed=lambda:None, software=None, graphics=None, ecology_settings=None):
        super().__init__(bus, BASE)
        self.bus, self.allowed, self.feeding = bus, allowed, feeding
        self.binding=binding
        self.lan=None
        self.software=software if binding is not None else None
        self.graphics=graphics if binding is not None else None
        self.ecology_settings=ecology_settings if binding is not None else None
        self.adapter=adapter
        self.changed=changed
        self.active_path=None
        self.active_at=0.0
        self.transaction_owner=allowed
        self.ota = ota
        self.scenes = scenes
        self.device=device
        self.service = Service(bus)
        self.chars = [
            Characteristic(self, 0, CONTROL, ["write", "encrypt-write"], "control"),
            Characteristic(self, 1, STREAM_UUID, ["write-without-response", "encrypt-write"], "stream"),
            Characteristic(self, 2, STATUS, ["read", "notify", "encrypt-read"], "status"),
            Characteristic(self, 3, INFO, ["read", "encrypt-read"], "info"),
        ]
        self.status = self.chars[2]
        self.services = [self.service]
        if ota is not None:
            service = Service(bus, 1, OTA_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self, 0, OTA_CONTROL, ["write", "encrypt-write"], "ota_control", service),
                Characteristic(self, 1, OTA_STREAM, ["write", "encrypt-write"], "ota_data", service),
                Characteristic(self, 2, OTA_STATUS, ["read", "notify", "encrypt-read"], "ota_status", service),
            ])
            self.ota_status = self.chars[-1]
        if scenes is not None:
            service = Service(bus, 2, SCENE_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self,0,SCENE_CONTROL,["write","encrypt-write"],"scene_control",service),
                Characteristic(self,1,SCENE_DATA,["write","encrypt-write"],"scene_data",service),
                Characteristic(self,2,SCENE_STATUS,["read","notify","encrypt-read"],"scene_status",service),
            ])
            self.scene_status=self.chars[-1]
        if device is not None:
            service=Service(bus,3,DEVICE_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self,0,DEVICE_CONTROL,["write","encrypt-write"],"device_control",service),
                Characteristic(self,1,DEVICE_DATA,["write","encrypt-write"],"device_data",service),
                Characteristic(self,2,DEVICE_STATUS,["read","notify","encrypt-read"],"device_status",service),
            ])
            self.device_status=self.chars[-1]
        if binding is not None:
            service=Service(bus,4,BIND_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self,0,BIND_INFO,["read"],"bind_info",service),
                Characteristic(self,1,BIND_CONTROL,["write","encrypt-authenticated-write"],"bind_control",service),
                Characteristic(self,2,BIND_STATUS,["read","encrypt-authenticated-read"],"bind_status",service),
                Characteristic(self,3,BIND_MEMBERS,["read","encrypt-authenticated-read"],"bind_members",service),
                Characteristic(self,4,BIND_FAMILY,["read","encrypt-authenticated-read"],"bind_family",service),
            ])

        if self.software:
            service=Service(bus,5,SOFTWARE_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self,0,SOFTWARE_CONTROL,["write","encrypt-write"],"software_control",service),
                Characteristic(self,1,SOFTWARE_STATUS,["read","encrypt-read"],"software_status",service),
            ])

        if self.graphics:
            service=Service(bus,6,GRAPHICS_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self,0,GRAPHICS_CONTROL,["write","encrypt-write"],"graphics_control",service),
                Characteristic(self,1,GRAPHICS_STATUS,["read","encrypt-read"],"graphics_status",service),
                Characteristic(self,2,DISPLAY_CONTROL,["write","encrypt-write"],"graphics_control",service),
                Characteristic(self,3,DISPLAY_STATUS,["read","encrypt-read"],"graphics_status",service),
                Characteristic(self,4,RENDER_CONTROL,["write","encrypt-write"],"graphics_control",service),
                Characteristic(self,5,RENDER_STATUS,["read","encrypt-read"],"graphics_status",service),
            ])

        if self.ecology_settings:
            service=Service(bus,7,ECO_SERVICE)
            self.services.append(service)
            self.chars.extend([
                Characteristic(self,0,ECO_CONTROL,["write","encrypt-write"],"ecology_control",service),
                Characteristic(self,1,ECO_STATUS,["read","encrypt-read"],"ecology_status",service),
                Characteristic(self,2,ECO_COMBAT,["read","write","encrypt-read","encrypt-write"],"ecology_combat",service),
                Characteristic(self,3,ECO_MODE,["read","write","encrypt-read","encrypt-write"],"ecology_mode",service),
                Characteristic(self,4,ECO_BALANCE,["read","write","encrypt-read","encrypt-write"],"ecology_balance",service),
                Characteristic(self,5,ECO_LIFETIME,["read","write","encrypt-read","encrypt-write"],"ecology_lifetime",service),
            ])

    def enable_lan(self,runtime):
        self.lan=LAN(runtime,self.lan_dispatch,self.binding.device_id)
        self.live_test=create_live_service(self.live_authorized)
        self.live_reset_marker=Path(runtime)/"liveview-reset"
        self.live_reset_pending=False
        self.live_evidence=EvidenceSampler(runtime) if os.getenv("NEONOCEAN_LIVE_EVIDENCE")=="1" else None
        service=Service(self.bus,8,LAN_SERVICE)
        self.services.append(service)
        self.chars.append(Characteristic(self,0,LAN_TICKET,["read","encrypt-read"],"lan_ticket",service))
        if self.scenes is not None:
            self.chars.append(Characteristic(self,1,LAN_WRITE,["read","encrypt-read"],"lan_write",service))
        if self.ota is not None:
            self.chars.append(Characteristic(self,2,LAN_RESOURCE,["read","encrypt-read"],"lan_resource",service))
        if self.graphics or self.ecology_settings or self.software:
            self.chars.append(Characteristic(self,3,LAN_SETTINGS,["read","encrypt-read"],"lan_settings",service))
        self.chars.append(Characteristic(self,4,LAN_SESSION,["read","encrypt-read"],"lan_session",service))
        self.chars.append(Characteristic(self,5,LAN_EVENTS,["read","encrypt-read"],"lan_events",service))

    def media_tick(self):
        # Private runtime marker is local-operator-only; never exposed over LAN.
        try:
            self.live_reset_marker.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            logging.warning("LIVEVIEW media reset marker unavailable")
        else:
            request_media_reset(self.live_test)
            self.live_reset_pending=True
            logging.info("LIVEVIEW media reset requested")
        self.live_test.tick()
        if self.live_reset_pending and media_idle(self.live_test):
            self.live_reset_pending=False
            logging.info("LIVEVIEW media reset complete")
        if self.live_evidence is not None:
            try:
                self.live_evidence.tick(self.live_test)
            except Exception as exc:
                logging.warning("LIVEVIEW evidence sampling failed type=%s",type(exc).__name__)
        return True

    def live_authorized(self,token,key):
        if self.lan is None or self.lan.closed:
            return False
        path,actual=self.lan.tickets.resolve(token)
        if actual!=key:
            return False
        self.authorize_lan(path,key,"device_control",passive=True)
        if not self.lan.tickets.independent(path):
            _,info=self.peer({"device":path})
            if not info.get("Connected"):
                return False
        if self.software and self.software.installing():
            return False
        return True

    def lan_dispatch(self,token,endpoint,command):
        # HTTP worker never touches SQLite binding or business state directly.
        event=threading.Event()
        result=[]
        def perform():
            try:
                if event.is_set() or self.lan.closed:
                    return False
                path,key=self.lan.tickets.resolve(token)
                if endpoint=="live":
                    # Media is a passive independent lease; do not acquire the feeding/business lease.
                    if not self.live_authorized(token,key):
                        raise PermissionError("live authorization")
                    if self.live_reset_pending and command["op"] in ("offer","probe"):
                        raise LiveWireError("live_encoder_busy")
                    data=self.live_test.command(token,key,command)
                    if self.live_reset_pending and command["op"]=="capabilities":
                        data=dict(data,mediaBusy=True)
                    result.append({"revision":0,"data":data})
                    return False
                role={"device":"device_control","events":"device_control","live":"device_control","resource-data":"ota_data"}.get(endpoint,"scene_control")
                if endpoint=="settings":
                    role={"graphics":"graphics_control","display-v2":"graphics_control","render-v2":"graphics_control","ecology":"ecology_control","combat":"ecology_combat","mode":"ecology_mode","balance":"ecology_balance","lifetime":"ecology_lifetime","software-status":"software_status"}[command["kind"]]
                if self.lan.tickets.independent(path):
                    self.authorize_lan(path,key,role,passive=endpoint=="events")
                else:
                    self.authorize({"device":path},role)
                if endpoint!="events" and self.transaction_owner!=key:
                    raise PermissionError("identity changed")
                self.feeding.expire()
                if endpoint=="events":
                    # Snapshot-only stream; never reserve the business lease or write.
                    result.append({"revision":0,"data":self.device.command({"op":"status"})})
                    return False
                if self.feeding.active is not None or (self.software and self.software.installing()):
                    raise ValueError("busy")
                worlds=getattr(self.scenes,"worlds",None)
                release=os.getenv("NEONOCEAN_RELEASE_ROOT")
                if release and (Path(release)/"trial.json").exists() and (endpoint=="scene-write" or endpoint=="resource-data" or (endpoint=="settings" and "frame" in command)):
                    raise ValueError("software trial pending")
                if worlds is not None and worlds.transitioning() and endpoint in ("settings","resource-data"):
                    raise ValueError("world transition pending")
                if endpoint=="settings":
                    kind=command["kind"]
                    target={"graphics":self.graphics,"display-v2":self.graphics.presentation if self.graphics else None,"render-v2":self.graphics.ceiling if self.graphics else None,"ecology":self.ecology_settings,"combat":self.ecology_settings,"mode":self.ecology_settings,"balance":self.ecology_settings,"lifetime":self.ecology_settings,"software-status":self.software}[kind]
                    if target is None:
                        raise ValueError("setting unavailable")
                    if "frame" in command:
                        if worlds is not None and kind in ("ecology","mode","combat","balance","lifetime"):
                            raise ValueError("world-scoped setting required")
                        if kind=="software-status":
                            raise ValueError("software write denied")
                        if self.ota and (self.ota.future is not None or self.ota.state.get("phase") in (1,2,3,4)):
                            raise ValueError("resource busy")
                        if self.scenes and self.scenes.transfer and self.scenes.clock()-self.scenes.transfer["last"]<=60:
                            raise ValueError("scene busy")
                        ({"combat":target.write_combat,"mode":target.write_mode,"balance":target.write_balance,"lifetime":target.write_lifetime}[kind] if kind in ("combat","mode","balance","lifetime") else target.write)(command["frame"])
                    value=target.lifetime_status() if kind=="lifetime" else target.balance_status() if kind=="balance" else target.mode_status() if kind=="mode" else target.combat_status() if kind=="combat" else target.status()
                    result.append({"status":value.hex()})
                    return False
                if endpoint=="resource-data":
                    if self.ota is None:
                        raise ValueError("resource unavailable")
                    if self.scenes and self.scenes.transfer and self.scenes.clock()-self.scenes.transfer["last"]<=60:
                        raise ValueError("scene busy")
                    sid,offset,payload=command
                    reply=self.ota.append_data(key,sid,offset,payload)
                    self.ota_status.publish(reply)
                    result.append({"ack":reply.hex()})
                    return False
                target=self.device if endpoint=="device" else self.scenes
                if target is None or (target.transfer and target.clock()-target.transfer["last"]<=60):
                    raise ValueError("busy")
                if endpoint=="scene-write":
                    if self.ota is not None and (self.ota.future is not None or self.ota.state.get("phase") in (1,2,3,4)):
                        raise ValueError("resource busy")
                    def execute(payload):
                        data=target.command(payload,owner=key)
                        return {"revision":target.state["revision"],"data":data,"requestId":command["requestId"]}
                    result.append(self.lan.writes.execute(key,command,execute))
                else:
                    revision=target.state["revision"]
                    data=target.command(command,owner=key)
                    if target.state["revision"]!=revision:
                        raise ValueError("read changed revision")
                    result.append({"revision":revision,"data":data})
            except LiveWireError as exc:
                result.append(exc)
            except (ValueError,NotPermitted,PermissionError):
                if endpoint=="live": logging.warning("LIVEVIEW authorization/session rejected")
                result.append(PermissionError("LAN request unavailable"))
            except Exception as exc:
                if endpoint=="live": logging.error("LIVEVIEW dispatch exception type=%s",type(exc).__name__)
                result.append(OSError("LAN query failed"))
            finally:
                event.set()
            return False
        GLib.idle_add(perform)
        if not event.wait(5):
            event.set()
            raise TimeoutError("LAN timeout")
        if not result or isinstance(result[0],Exception):
            raise result[0] if result else OSError("LAN closed")
        return result[0]

    @dbus.service.method(OM, out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        return {dbus.ObjectPath(o.path): {o.iface: o.properties()}
                for o in self.services + self.chars}

    def peer(self, options):
        path=str(options.get("device",""))
        if not path.startswith("/org/bluez/"):
            raise NotPermitted("missing BlueZ device")
        try:
            props=dbus.Interface(self.bus.get_object(BLUEZ,path),PROPS)
            return path,props.GetAll("org.bluez.Device1")
        except dbus.DBusException as exc:
            raise NotPermitted("unknown device") from exc

    def authorize(self, options, service="info"):
        path,info=self.peer(options)
        if self.binding is None:
            if (str(info.get("Address","")).upper()!=self.allowed or not info.get("Paired") or not info.get("Trusted") or not info.get("Connected")):
                raise NotPermitted("device not authorized")
            return path
        try:
            key=identity(info)
        except ValueError as exc:
            raise NotPermitted("bond required") from exc
        slot,role=self.binding.role(key)
        if not self.binding.allowed(key,service):
            raise NotPermitted("insufficient binding permission")
        if self.active_path is not None and time.monotonic()-self.active_at>30.0:
            self.feeding.disconnect(self.active_path)
            self.active_path=None
        if self.active_path not in (None,path):
            raise NotPermitted("another phone is controlling")
        if self.active_path is None or self.transaction_owner!=key:
            if self.active_path is not None:
                self.feeding.disconnect(self.active_path)
            self.clear_responses()
        self.active_path=path
        self.active_at=time.monotonic()
        self.transaction_owner=key
        return path

    def authorize_lan(self,path,key,service,passive=False):
        # Ticket was issued on authenticated BLE. Recheck registry and existing bond
        # on every request, even after the physical connection has ended.
        try:
            _,info=self.peer({"device":path})
            actual=str(info.get("AddressType",""))+":"+str(info.get("Address","")).upper()
            if actual!=key or not info.get("Paired") or not info.get("Bonded",True) or not self.binding.role(key)[1]:
                raise NotPermitted("LAN authorization revoked")
        except (ValueError,NotPermitted):
            self.lan.tickets.revoke(path)
            raise
        if not self.binding.allowed(key,service):
            raise NotPermitted("insufficient binding permission")
        if passive:
            return
        if self.active_path is not None and time.monotonic()-self.active_at>30.0:
            self.feeding.disconnect(self.active_path)
            self.active_path=None
        if self.active_path not in (None,path):
            raise NotPermitted("another phone is controlling")
        if self.active_path is None or self.transaction_owner!=key:
            self.clear_responses()
        self.active_path=path
        self.active_at=time.monotonic()
        self.transaction_owner=key

    def clear_responses(self):
        # New control lease must never read another phone's cached response.
        for char in self.chars:
            if char.role=="status":
                char.value=ack()
            elif char.role=="scene_status":
                char.value=self.scenes.ack(0,0)
            elif char.role=="device_status":
                char.value=self.device.ack(0,0)
            elif char.role=="ota_status":
                char.value=OTA_ACK_FRAME.pack(1,144,0,0,0,0,0)

    def disconnected(self,path):
        if self.lan:
            self.lan.tickets.disconnect(path)
        self.feeding.disconnect(path)
        if self.active_path==path:
            self.active_path=None
            self.clear_responses()
        if self.binding:
            self.binding.cancel(path)
            self.changed()

    def remove_bonds(self,keys):
        if self.lan:
            for key in keys: self.lan.tickets.revoke_identity(key)
        objects=dbus.Interface(self.bus.get_object(BLUEZ,"/"),OM).GetManagedObjects()
        for path,interfaces in objects.items():
            info=interfaces.get("org.bluez.Device1",{})
            key=str(info.get("AddressType",""))+":"+str(info.get("Address","")).upper()
            if key in keys:
                self.disconnected(str(path))
                try:
                    self.adapter.RemoveDevice(path)
                except dbus.DBusException:
                    logging.warning("Could not remove revoked bond; app permission already revoked")

    def revoke_bonds(self,keys):
        try:
            self.remove_bonds(keys)
        except dbus.DBusException:
            logging.warning("Bond cleanup failed; permissions already revoked")
        return False

    def bind_command(self,options,raw):
        if len(raw) not in (2,3,4) or raw[0]!=1:
            raise InvalidArgs("binding frame")
        path,info=self.peer(options)
        try:
            key=identity(info)
            op=raw[1]
            if op==1 and len(raw)==2:
                self.binding.claim(path,key)
                try:
                    dbus.Interface(self.bus.get_object(BLUEZ,path),PROPS).Set("org.bluez.Device1","Trusted",dbus.Boolean(True))
                except dbus.DBusException:
                    logging.warning("Trust flag unavailable; bond and app registry remain authoritative")
            elif op==2 and len(raw)==2 and self.binding.role(key)[1]==2:
                if not self.binding.open():
                    raise ValueError("pairing unavailable")
            elif op==3 and len(raw)==3:
                removed=self.binding.remove(key,raw[2])
                if self.lan: self.lan.tickets.revoke_identity(removed)
                self.clear_responses()
                GLib.idle_add(self.revoke_bonds,[removed])
            elif op==4 and len(raw)==4:
                self.binding.set_family(key,raw[2],raw[3])
                # A changed family policy invalidates its detached LAN ticket.
                for slot,member,role in self.binding.phones():
                    if slot==raw[2] and self.lan:
                        self.lan.tickets.revoke_identity(member)
                self.clear_responses()
            else:
                raise ValueError("unsupported or unauthorized command")
        except ValueError as exc:
            raise NotPermitted(str(exc)) from exc
        self.changed()


class Advertisement(Object):
    def __init__(self, bus, name):
        self.name = name
        super().__init__(bus, BASE + "/advertisement0", ADV)

    def properties(self):
        return {"Type": "peripheral", "ServiceUUIDs": dbus.Array([SERVICE], signature="s"),
                "LocalName": self.name}

    @dbus.service.method(ADV, in_signature="", out_signature="")
    def Release(self):
        logging.info("advertisement released")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-address", default=os.getenv("NEONOCEAN_PHONE_ADDRESS", ""))
    parser.add_argument("--adapter", default="hci0")
    parser.add_argument("--port", type=int, default=47831)
    parser.add_argument("--ota-root", default=os.getenv("NEONOCEAN_OTA_ROOT", ""))
    parser.add_argument("--ota-public-key", default=os.getenv("NEONOCEAN_OTA_PUBLIC_KEY", ""))
    parser.add_argument("--ota-creator-public-key", default=os.getenv("NEONOCEAN_OTA_CREATOR_PUBLIC_KEY", ""))
    args = parser.parse_args()
    if args.ota_creator_public_key and not os.path.isfile(args.ota_creator_public_key):
        parser.error("creator OTA key file missing")
    if args.allow_address and not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", args.allow_address):
        parser.error("set an explicitly paired and trusted phone identity address")
    logging.basicConfig(level=logging.INFO)
    client = EngineClient(os.getenv("NEONOCEAN_IPC_TOKEN", ""), args.port)
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    loop = GLib.MainLoop()
    ota = None
    if args.ota_public_key and not os.path.isfile(args.ota_public_key):
        logging.warning("Resource OTA official key missing; owner creator authorization remains available")
        args.ota_public_key=""
    if not args.ota_root and not args.allow_address:
        args.ota_root=str(Path.home()/".local/share/neonocean/ota")
    scene_root=os.getenv("NEONOCEAN_SCENE_ROOT","")
    scenes=Scenes(scene_root,args.ota_root or None,engine=client) if scene_root else None
    world_root=os.getenv("NEONOCEAN_WORLD_ROOT","")
    device=Device(world_root,engine=client) if world_root else None
    adapter = bus.get_object(BLUEZ, "/org/bluez/" + args.adapter)
    adapter_api=dbus.Interface(adapter,"org.bluez.Adapter1")
    adapter_props=dbus.Interface(adapter,PROPS)
    runtime=os.getenv("NEONOCEAN_RUNTIME_DIR","")
    binding=None
    agent=None
    manager=None
    last_screen=None
    last_pairable=None
    reset_until=0
    if not args.allow_address:
        if not runtime:
            parser.error("use deployment/run_ble_preview.sh for pairing display")
        root=os.getenv("NEONOCEAN_BINDING_ROOT",str(Path.home()/".local/share/neonocean/binding"))
        binding=Binding(root)
    if args.ota_root and (binding or args.ota_public_key or args.ota_creator_public_key):
        if binding and args.ota_creator_public_key:
            logging.info("Managed owner mode ignores legacy creator PEM; use phone authorization")
        ota=OTA(args.ota_root,args.ota_public_key or None,args.ota_creator_public_key or None,binding=binding)
        logging.info("Resource OTA enabled (owner authorization: %s; official key: %s)",bool(binding),bool(args.ota_public_key))
    else:
        logging.warning("Resource OTA disabled: resource root or trust policy unavailable")
    def changed():
        nonlocal last_screen,last_pairable
        if binding:
            screen=binding.screen()
            screen["resetPending"]=time.monotonic()<reset_until
            if screen!=last_screen:
                atomic_json(Path(runtime)/"pairing.json",screen)
                last_screen=screen
            if last_pairable!=binding.active():
                adapter_props.Set("org.bluez.Adapter1","Pairable",dbus.Boolean(binding.active()))
                last_pairable=binding.active()
    if binding:
        agent=Agent(bus,binding,changed)
        manager=dbus.Interface(bus.get_object(BLUEZ,"/org/bluez"),"org.bluez.AgentManager1")
        manager.RegisterAgent(dbus.ObjectPath(AGENT_PATH),"DisplayOnly")
        manager.RequestDefaultAgent(dbus.ObjectPath(AGENT_PATH))
        adapter_props.Set("org.bluez.Adapter1","Powered",dbus.Boolean(True))
        adapter_props.Set("org.bluez.Adapter1","PairableTimeout",dbus.UInt32(120))
        changed()
    software=None
    release_root=os.getenv("NEONOCEAN_RELEASE_ROOT","")
    release_url=os.getenv("NEONOCEAN_SOFTWARE_URL","")
    release_key=os.getenv("NEONOCEAN_SOFTWARE_PUBLIC_KEY","")
    # Report why capability 0x20 is absent without logging keys, tokens or URLs.
    software_blockers=[]
    if binding is None:
        software_blockers.append("owner binding disabled (legacy MAC mode)")
    if os.getenv("NEONOCEAN_MANAGED_RELEASE")!="1":
        software_blockers.append("not launched by managed OTA bootstrap")
    if not release_root or not runtime:
        software_blockers.append("managed release/runtime directory missing")
    if not release_url.startswith("https://"):
        software_blockers.append("HTTPS release URL not configured")
    if not release_key or not Path(release_key).is_file():
        software_blockers.append("pinned software signing public key missing")
    if software_blockers:
        logging.warning("Software OTA disabled: %s", "; ".join(software_blockers))
    else:
        software=SoftwareOTA(release_root,runtime,release_url,release_key)
        logging.info("Software OTA enabled: GATT 0050 (owner only)")
    graphics=Graphics(os.environ["NEONOCEAN_GRAPHICS_ROOT"],runtime,os.environ) if binding and runtime and os.getenv("NEONOCEAN_GRAPHICS_ROOT") else None
    ecology_settings=EcologySettings(os.environ["NEONOCEAN_ECOLOGY_ROOT"],runtime) if binding and runtime and os.getenv("NEONOCEAN_ECOLOGY_ROOT") else None
    if binding and device and scenes:
        from .bootstrap import Bootstrap
        bootstrap=Bootstrap(world_root,binding,ecology_settings)
        device.bootstrap=bootstrap
        scenes.bootstrap=bootstrap
        if os.getenv("NEONOCEAN_WORLD_MASTER"):
            from .worlds import Worlds
            worlds=Worlds(os.environ["NEONOCEAN_WORLD_MASTER"])
            device.worlds=worlds
            scenes.worlds=worlds
        if ecology_settings:
            ecology_settings.bootstrap=bootstrap
    managed_worlds=getattr(scenes,"worlds",None)
    def feeding_context():
        context=managed_worlds.context()
        managed_worlds.require_context(context,os.getenv("NEONOCEAN_WORLD_ID"))
        return context
    app = Application(bus, args.allow_address.upper(), Feeding(client.drop,world_context=feeding_context if managed_worlds is not None else None), ota, scenes,device,binding,adapter_api,changed,software,graphics,ecology_settings)
    if scenes and ecology_settings:
        def world_setting(kind,frame):
            target=ecology_settings
            if frame is not None:
                if app.feeding.active is not None or (app.software and app.software.installing()) or (app.ota and (app.ota.future is not None or app.ota.state.get("phase") in (1,2,3,4))):
                    raise ValueError("busy")
                {"ecology":target.write,"mode":target.write_mode,"combat":target.write_combat,"balance":target.write_balance,"lifetime":target.write_lifetime}[kind](frame)
            return {"ecology":target.status,"mode":target.mode_status,"combat":target.combat_status,"balance":target.balance_status,"lifetime":target.lifetime_status}[kind]()
        scenes.settings=world_setting
    if binding and runtime and device and os.getenv("NEONOCEAN_LAN","1")!="0":
        try:
            app.enable_lan(runtime)
            logging.info("Hybrid LAN read transport enabled (0080)")
        except (OSError,ValueError,subprocess.SubprocessError):
            logging.warning("Hybrid LAN unavailable; BLE remains active")
    adv = Advertisement(bus,binding.name if binding else "NeonOcean")
    gatt = dbus.Interface(adapter, "org.bluez.GattManager1")
    advertising = dbus.Interface(adapter, "org.bluez.LEAdvertisingManager1")
    registered = {"gatt": False, "adv": False}
    failure = []

    def failed(exc):
        logging.error("BlueZ registration failed: %s", exc)
        failure.append(exc)
        loop.quit()

    def advertised():
        registered["adv"] = True
        logging.info("NeonOcean GATT ready")
        if runtime:
            Path(runtime,"radio-ready").touch()

    def app_ready():
        registered["gatt"] = True
        advertising.RegisterAdvertisement(dbus.ObjectPath(adv.path), {},
                                             reply_handler=advertised, error_handler=failed)

    def disconnected(interface, changed, invalidated, path=None):
        if interface == "org.bluez.Device1" and (("Connected" in changed and not changed["Connected"]) or ("Paired" in changed and not changed["Paired"])):
            app.disconnected(str(path))

    def pairing_tick():
        nonlocal reset_until
        if not binding:
            return False
        try:
            expired=binding.expire()
            if expired:
                try:
                    adapter_api.RemoveDevice(dbus.ObjectPath(expired))
                except dbus.DBusException:
                    pass
            for name in ("pair-open","pair-reset"):
                marker=Path(runtime)/name
                if not marker.exists():
                    continue
                marker.unlink()
                if name=="pair-open":
                    binding.open()
                elif time.monotonic()<reset_until:
                    candidate=binding.candidate
                    if ota is not None and not ota.reset_owner():
                        return True
                    app.revoke_bonds(binding.reset())
                    if candidate:
                        try:
                            adapter_api.RemoveDevice(dbus.ObjectPath(candidate))
                        except dbus.DBusException:
                            pass
                    reset_until=0
                else:
                    reset_until=time.monotonic()+10
            changed()
        except (OSError,dbus.DBusException):
            logging.exception("pairing maintenance failed")
        return True

    def watchdog():
        app.feeding.expire()
        if software:
            software.poll()
        if ota is not None:
            try:
                ota.poll()
            except OSError:
                logging.exception("OTA state persistence failed")
        return True

    def bluez_owner(name, old, new):
        if name == BLUEZ and old and old != new:
            failure.append("BlueZ restarted")
            loop.quit()

    bus.add_signal_receiver(bluez_owner, signal_name="NameOwnerChanged", dbus_interface="org.freedesktop.DBus", arg0=BLUEZ)
    bus.add_signal_receiver(disconnected, signal_name="PropertiesChanged",
                            dbus_interface=PROPS, bus_name=BLUEZ, path_keyword="path")
    GLib.timeout_add(50, watchdog)
    if app.lan:
        GLib.timeout_add(500,app.media_tick)
    if binding:
        GLib.timeout_add(500,pairing_tick)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, loop.quit)
    gatt.RegisterApplication(dbus.ObjectPath(BASE), {}, reply_handler=app_ready, error_handler=failed)
    try:
        loop.run()
    finally:
        if app.lan:
            app.live_test.close()
            app.lan.close()
        if software:
            software.close()
        if binding:
            try:
                adapter_props.Set("org.bluez.Adapter1","Pairable",dbus.Boolean(False))
                manager.UnregisterAgent(dbus.ObjectPath(AGENT_PATH))
            except dbus.DBusException:
                pass
            binding.db.close()
        if ota is not None:
            ota.close()
        if registered["adv"]:
            try:
                advertising.UnregisterAdvertisement(dbus.ObjectPath(adv.path))
            except dbus.DBusException:
                pass
        if registered["gatt"]:
            try:
                gatt.UnregisterApplication(dbus.ObjectPath(BASE))
            except dbus.DBusException:
                pass
    return 1 if failure else 0


if __name__ == "__main__":
    raise SystemExit(main())
