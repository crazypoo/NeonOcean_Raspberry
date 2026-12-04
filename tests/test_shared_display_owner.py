import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from services import shared_display_owner as owner, shared_display as display
from services.shared_identity import device
from services.shared_tls import certificate
from services.shared_independent_release import atomic_private
from services.shared_transaction import canonical

SCOPE={"worldId":"legacy","worldEpoch":1}

class DisplayOwnerTests(unittest.TestCase):
    def test_owner_calibration_cas_and_roster_fence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            local=root/"local";remote=root/"remote"
            local_id=device(local)[1];remote_id=device(remote)[1]
            policy=root/"policy.json";path=root/"layout.json"
            atomic_private(policy,canonical({"enabled":True,"address":"192.168.1.10","network":"192.168.1.0/24",
                "port":5000,"certificates":[certificate(remote)[3].read_text()]}))
            env={"NEONOCEAN_SHARED_OBSERVATION":"1","NEONOCEAN_SHARED_POLICY":str(policy),
                 "NEONOCEAN_WORLD_MASTER":str(root),"NEONOCEAN_SHARED_ROOT":str(local),"NEONOCEAN_SHARED_LAYOUT":str(path)}
            base={"op":owner.OP,**SCOPE}
            with patch.object(owner,"Worlds") as worlds:
                worlds.return_value.context.return_value=SCOPE
                worlds.return_value.transitioning.return_value=False
                before=owner.command(root,base,SCOPE,"owner",env)
                self.assertIsNone(before["revision"])
                self.assertEqual([r["local"] for r in before["screens"]],[True,False])
                self.assertNotIn(local_id,str(before));self.assertNotIn(remote_id,str(before))
                rows=[{"slot":r["slot"],"originMm":[170*i,0],"activeMm":[160,90],"bezelMm":[5,5,5,5],"pixels":[1280,720]}
                      for i,r in enumerate(before["screens"])]
                cmd={**base,"revision":None,"rosterRevision":before["rosterRevision"],"screens":rows}
                with self.assertRaises(ValueError): owner.command(root,cmd,SCOPE,"",env)
                with self.assertRaises(ValueError): owner.command(root,{**cmd,"rosterRevision":"0"*64},SCOPE,"owner",env)
                self.assertFalse(path.exists())
                saved=owner.command(root,cmd,SCOPE,"owner",env)
                self.assertEqual(saved["revision"],display.layout(display.read_config(path))["revision"])
                self.assertFalse(saved["ecologyWrites"])
                with self.assertRaises(ValueError): owner.command(root,cmd,SCOPE,"owner",env)
                self.assertEqual(owner.command(root,base,SCOPE,"owner",env),saved)
                worlds.return_value.transitioning.return_value=True
                with self.assertRaises(ValueError): owner.command(root,base,SCOPE,"owner",env)
