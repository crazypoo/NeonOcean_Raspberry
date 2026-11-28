"""BlueZ Agent1: display-only passkey entry. Reject Just Works and legacy PIN."""
import dbus
import dbus.service

AGENT="org.bluez.Agent1"
PATH="/org/neonocean_agent"

class Rejected(dbus.DBusException):
    _dbus_error_name="org.bluez.Error.Rejected"

class Agent(dbus.service.Object):
    def __init__(self,bus,binding,changed):
        super().__init__(bus,PATH)
        self.binding=binding
        self.changed=changed
    @dbus.service.method(AGENT,in_signature="",out_signature="")
    def Release(self):
        self.binding.cancel()
        self.changed()
    @dbus.service.method(AGENT,in_signature="ouq",out_signature="")
    def DisplayPasskey(self,device,passkey,entered):
        if not self.binding.display(str(device),int(passkey)):
            raise Rejected("pairing window closed")
        self.changed()
    @dbus.service.method(AGENT,in_signature="o",out_signature="s")
    def RequestPinCode(self,device):
        raise Rejected("legacy PIN unsupported")
    @dbus.service.method(AGENT,in_signature="os",out_signature="")
    def DisplayPinCode(self,device,pin):
        raise Rejected("legacy PIN unsupported")
    @dbus.service.method(AGENT,in_signature="o",out_signature="u")
    def RequestPasskey(self,device):
        raise Rejected("display only")
    @dbus.service.method(AGENT,in_signature="ou",out_signature="")
    def RequestConfirmation(self,device,passkey):
        raise Rejected("passkey entry required")
    @dbus.service.method(AGENT,in_signature="o",out_signature="")
    def RequestAuthorization(self,device):
        raise Rejected("Just Works forbidden")
    @dbus.service.method(AGENT,in_signature="os",out_signature="")
    def AuthorizeService(self,device,service):
        raise Rejected("no classic profiles")
    @dbus.service.method(AGENT,in_signature="",out_signature="")
    def Cancel(self):
        self.binding.cancel()
        self.changed()
