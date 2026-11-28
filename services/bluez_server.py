"""Linux BlueZ GATT peripheral. Run as module, with system D-Bus access."""
import argparse
import logging
import os
import re
import signal

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from .feeding import Feeding, ack, VERSION, BEGIN, STREAM, END
from .ipc import EngineClient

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
    def __init__(self, bus):
        super().__init__(bus, BASE + "/service0", GATT)

    def properties(self):
        return {"UUID": SERVICE, "Primary": dbus.Boolean(True),
                "Includes": dbus.Array([], signature="o")}


class Characteristic(Object):
    def __init__(self, app, index, uuid, flags, role):
        self.app, self.uuid, self.flags, self.role = app, uuid, flags, role
        self.notifying = False
        self.value = ack() if role == "status" else bytes([VERSION, 1])
        super().__init__(app.bus, app.service.path + "/char" + str(index), CHAR)

    def properties(self):
        props = {"UUID": self.uuid, "Service": dbus.ObjectPath(self.app.service.path),
                 "Flags": dbus.Array(self.flags, signature="s")}
        if self.role in ("status", "info"):
            props["Value"] = byte_array(self.value)
        if self.role == "status":
            props["Notifying"] = dbus.Boolean(self.notifying)
        return props

    @dbus.service.method(CHAR, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        self.app.authorize(options)
        if self.role not in ("status", "info"):
            raise NotPermitted("not readable")
        offset = int(options.get("offset", 0))
        if offset > len(self.value):
            raise InvalidArgs("invalid offset")
        return byte_array(self.value[offset:])

    @dbus.service.method(CHAR, in_signature="aya{sv}", out_signature="")
    def WriteValue(self, value, options):
        owner = self.app.authorize(options)
        raw = bytes(value)
        if int(options.get("offset", 0)) or options.get("prepare-authorize"):
            raise NotPermitted("prepared/offset writes unsupported")
        if len(raw) < 2 or len(raw) > 20:
            raise InvalidArgs("invalid compact frame")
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
        if self.role != "status":
            raise NotPermitted("not notifiable")
        self.notifying = True
        self.PropertiesChanged(CHAR, {"Notifying": dbus.Boolean(True)}, [])

    @dbus.service.method(CHAR, in_signature="", out_signature="")
    def StopNotify(self):
        self.notifying = False
        self.PropertiesChanged(CHAR, {"Notifying": dbus.Boolean(False)}, [])

    def publish(self, value):
        self.value = value
        if self.notifying:
            self.PropertiesChanged(CHAR, {"Value": byte_array(value)}, [])


class Application(dbus.service.Object):
    def __init__(self, bus, allowed, feeding):
        super().__init__(bus, BASE)
        self.bus, self.allowed, self.feeding = bus, allowed, feeding
        self.service = Service(bus)
        self.chars = [
            Characteristic(self, 0, CONTROL, ["write", "encrypt-write"], "control"),
            Characteristic(self, 1, STREAM_UUID, ["write-without-response", "encrypt-write"], "stream"),
            Characteristic(self, 2, STATUS, ["read", "notify", "encrypt-read"], "status"),
            Characteristic(self, 3, INFO, ["read", "encrypt-read"], "info"),
        ]
        self.status = self.chars[2]

    @dbus.service.method(OM, out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        return {dbus.ObjectPath(o.path): {o.iface: o.properties()}
                for o in [self.service] + self.chars}

    def authorize(self, options):
        path = str(options.get("device", ""))
        if not path.startswith("/org/bluez/"):
            raise NotPermitted("missing BlueZ device")
        try:
            props = dbus.Interface(self.bus.get_object(BLUEZ, path), PROPS)
            info = props.GetAll("org.bluez.Device1")
        except dbus.DBusException as exc:
            raise NotPermitted("unknown device") from exc
        if (str(info.get("Address", "")).upper() != self.allowed
                or not info.get("Paired") or not info.get("Trusted")
                or not info.get("Connected")):
            raise NotPermitted("device not authorized")
        return path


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
    args = parser.parse_args()
    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", args.allow_address):
        parser.error("set an explicitly paired and trusted phone identity address")
    logging.basicConfig(level=logging.INFO)
    client = EngineClient(os.getenv("NEONOCEAN_IPC_TOKEN", ""), args.port)
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    loop = GLib.MainLoop()
    app = Application(bus, args.allow_address.upper(), Feeding(client.drop))
    adv = Advertisement(bus, "NeonOcean")
    adapter = bus.get_object(BLUEZ, "/org/bluez/" + args.adapter)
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

    def app_ready():
        registered["gatt"] = True
        advertising.RegisterAdvertisement(dbus.ObjectPath(adv.path), {},
                                             reply_handler=advertised, error_handler=failed)

    def disconnected(interface, changed, invalidated, path=None):
        if interface == "org.bluez.Device1" and "Connected" in changed and not changed["Connected"]:
            app.feeding.disconnect(str(path))

    def watchdog():
        app.feeding.expire()
        return True

    bus.add_signal_receiver(disconnected, signal_name="PropertiesChanged",
                            dbus_interface=PROPS, bus_name=BLUEZ, path_keyword="path")
    GLib.timeout_add(50, watchdog)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, loop.quit)
    gatt.RegisterApplication(dbus.ObjectPath(BASE), {}, reply_handler=app_ready, error_handler=failed)
    try:
        loop.run()
    finally:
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
