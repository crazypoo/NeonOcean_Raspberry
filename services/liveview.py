"""Opt-in test-pattern peer. All public methods run on the existing GLib owner.
No Godot capture, remote ICE service, audio, or persistent credentials.
"""
import os
import time
import logging
import re
from .liveview_wire import candidate, offer_payload, private_ipv4, LiveWireError
from .liveview_capture import LatestFrame, profile, pipeline_description

class LiveTestService:
    def __init__(self, authorize, clock=time.monotonic):
        self.authorize=authorize
        self.clock=clock
        self.peer=None
        self.used_sessions={}
        self.terminal={}
        self.Gst=self.SDP=self.WebRTC=self.GLib=None
        self.reason="media_backend_unavailable"
        self.runtime=os.getenv("NEONOCEAN_RUNTIME_DIR","")
        self.capture_enabled=os.getenv("NEONOCEAN_LIVE_CAPTURE")=="1" and bool(self.runtime)
        self.v4l2_available=False
        if os.getenv("NEONOCEAN_LIVE_TEST")!="1":
            logging.info("LIVEVIEW test backend disabled")
            return
        try:
            import gi
            for name in ("Gst","GstSdp","GstWebRTC"):
                gi.require_version(name,"1.0")
            from gi.repository import Gst,GstSdp,GstWebRTC,GLib
            Gst.init(None)
            for element in ("videotestsrc","x264enc","h264parse","rtph264pay","webrtcbin","nicesrc","dtlssrtpenc"):
                if Gst.ElementFactory.find(element) is None:
                    raise ValueError("plugin missing")
            self.Gst,self.SDP,self.WebRTC,self.GLib=Gst,GstSdp,GstWebRTC,GLib
            self.reason=None
            self.capture_enabled=self.capture_enabled and Gst.ElementFactory.find("appsrc") is not None and Gst.version()[:2]>=(1,20)
            self.v4l2_available=self.capture_enabled and Gst.ElementFactory.find("v4l2h264enc") is not None
            logging.info("LIVEVIEW test backend ready capture=%s v4l2_factory=%s",self.capture_enabled,self.v4l2_available)
        except Exception as exc:
            self.reason="test_dependencies_unavailable"
            logging.warning("LIVEVIEW backend unavailable type=%s",type(exc).__name__)

    def capabilities(self):
        return {"protocolVersion":1,"supported":self.reason is None,"transport":"webrtc","scope":"lan",
                "codecs":["h264"],"audioSupported":False,"remoteAccess":False,
                "testSource":True,"hardwareEncoding":False,"reason":self.reason,
                "aquariumSource":self.reason is None and self.capture_enabled,
                "v4l2Available":self.v4l2_available,"captureProfiles":["low","standard"] if self.v4l2_available else ["low"]}

    def close(self,reason="stopped"):
        peer,self.peer=self.peer,None
        if peer is not None:
            logging.info("LIVEVIEW peer closed reason=%s",reason)
            now=self.clock()
            self.terminal={sid:v for sid,v in self.terminal.items() if v[-1]>now}
            if len(self.terminal)>=64:
                self.terminal.pop(next(iter(self.terminal)))
            self.terminal[peer["sid"]]=(peer["token"],peer["identity"],peer["remote"],peer["local"],reason,now+60)
            if peer.get("capture") is not None:
                try:
                    peer["capture"].close()
                except OSError:
                    logging.warning("LIVEVIEW capture lease cleanup failed; lease will expire")
            if peer.get("pumpSource") is not None:
                self.GLib.source_remove(peer["pumpSource"])
                peer["pumpSource"]=None
            peer["pipeline"].set_state(self.Gst.State.NULL)

    def diagnostics(self,p):
        out={}
        for prop,key in (("ice-gathering-state","iceGathering"),("ice-connection-state","iceConnection"),
                         ("connection-state","peerConnection"),("signaling-state","signaling")):
            try:
                out[key]=p["rtc"].get_property(prop).value_nick
            except Exception:
                out[key]="unknown"
        out["localCandidates"]=len(p["candidates"])
        out["remoteCandidates"]=p["remoteCount"]
        out["source"]=p.get("source","test")
        out["encoder"]=p.get("encoder","software")
        out["width"]=p.get("width",320)
        out["height"]=p.get("height",180)
        out["fps"]=p.get("fps",10)
        out["bitrateKbps"]=p.get("kbps",300)
        if p.get("capture") is not None:
            c=p["capture"]
            out.update(captureFrames=c.pushed,captureDropped=c.dropped,captureFps=c.fps,
                       captureReadbackUs=c.readback_us,captureFrameAgeMs=c.frame_age_ms)
            out["encoderOutputFrames"]=p.get("encodedFrames",0)
        # Do not infer DTLS state from ICE; read the negotiated transport.
        try:
            transceiver=p["rtc"].emit("get-transceiver",0)
            sender=transceiver.get_property("sender")
            transport=sender.get_property("transport")
            out["dtls"]=transport.get_property("state").value_nick if transport else "new"
        except Exception:
            out["dtls"]="unknown"
        return out

    def tick(self):
        p=self.peer
        if p is not None:
            try:
                if self.clock()>=p["deadline"] or not self.authorize(p["token"],p["identity"]):
                    self.close("lease_or_authorization")
                else:
                    msg=p["pipeline"].get_bus().pop_filtered(self.Gst.MessageType.ERROR|self.Gst.MessageType.EOS)
                    if msg:
                        if msg.type==self.Gst.MessageType.ERROR:
                            err,_=msg.parse_error()
                            logging.error("LIVEVIEW pipeline error domain=%s code=%s",err.domain,err.code)
                        self.close("pipeline_error_or_eos")
                    else:
                        diag=self.diagnostics(p)
                        if diag!=p.get("lastDiagnostics"):
                            logging.info("LIVEVIEW state %s",diag)
                            p["lastDiagnostics"]=diag
            except Exception as exc:
                logging.warning("LIVEVIEW tick failed type=%s",type(exc).__name__)
                self.close("tick_failed")
        return True

    def command(self,token,identity,cmd):
        self.tick()
        op=cmd["op"]
        if op=="capabilities":
            return self.capabilities()
        if self.reason is not None:
            raise ValueError("test peer disabled")
        # Addresses are taken from the TLS socket, not from JSON supplied by the client.
        remote=private_ipv4(cmd["_remote"])
        local=private_ipv4(cmd["_local"])
        sid=cmd["sessionId"]
        if op=="offer":
            now=self.clock()
            self.used_sessions={key:expiry for key,expiry in self.used_sessions.items() if expiry>now}
            if self.peer is not None or len(self.used_sessions)>=64 or sid in self.used_sessions:
                raise ValueError("peer capacity or replay")
            self.used_sessions[sid]=now+600
            try:
                self.start(token,identity,sid,remote,local,cmd["sdp"],cmd.get("source","test"),
                           cmd.get("encoder","auto"),cmd.get("profile","low"))
            except LiveWireError:
                raise
            except Exception as exc:
                logging.error("LIVEVIEW pipeline start failed type=%s",type(exc).__name__)
                self.close("start_failed")
                raise LiveWireError("pipeline_start_failed") from None
            return {"sessionId":sid,"state":"negotiating","answer":None,"candidates":[]}
        p=self.peer
        if p is None or (p["token"],p["identity"],p["sid"],p["remote"],p["local"])!=(token,identity,sid,remote,local):
            ended=self.terminal.get(sid)
            if ended and ended[:4]==(token,identity,remote,local) and self.clock()<ended[-1]:
                raise LiveWireError("live_ended_"+ended[4])
            raise PermissionError("peer unavailable")
        if op=="check_ice":
            return {"authorized":True}
        if op=="stop":
            self.close()
            return {"sessionId":sid,"state":"closed","answer":None,"candidates":[]}
        if op=="quality":
            c=p.get("capture")
            if c is None:
                raise LiveWireError("live_capture_required")
            fps,kbps=cmd["fps"],cmd["bitrateKbps"]
            if fps not in ((3,5) if c.width==320 else (5,10)) or fps>p["fps"]:
                raise LiveWireError("live_quality_fps")
            if p["encoder"]=="v4l2" and kbps!=p["kbps"]:
                raise LiveWireError("live_v4l2_bitrate_restart_required")
            if p["encoder"]=="software":
                if kbps>300:
                    raise LiveWireError("live_software_bitrate_limit")
                enc=p["pipeline"].get_by_name("videoencoder")
                enc.set_property("bitrate",kbps)
                p["kbps"]=int(enc.get_property("bitrate"))
            c.fps=fps
            c.last_renew=0
            c.renew()
        if op=="ice":
            if cmd["sequence"]!=p["sequence"]+1 or p["remoteEnded"]:
                raise ValueError("ICE sequence")
            value=cmd["candidate"]
            if value is None:
                p["remoteEnded"]=True
                logging.info("LIVEVIEW remote ICE gathering complete count=%d",p["remoteCount"])
            else:
                value=candidate(value,remote)
                p["remoteCount"]+=1
                logging.info("LIVEVIEW remote ICE accepted count=%d",p["remoteCount"])
                if p["remoteSet"]:
                    p["rtc"].emit("add-ice-candidate",0,value)
                else:
                    p["pending"].append(value)
            p["sequence"]=cmd["sequence"]
        p["deadline"]=self.clock()+15
        return {"sessionId":sid,"state":"answer" if p["answer"] else "negotiating",
                "answer":p["answer"],"candidates":list(p["candidates"]),"diagnostics":self.diagnostics(p)}

    def start(self,token,identity,sid,remote,local,sdp,source="test",requested="auto",quality="low"):
        Gst,SDP,WebRTC,GLib=self.Gst,self.SDP,self.WebRTC,self.GLib
        pt=offer_payload(sdp)
        logging.info("LIVEVIEW offer accepted H264 payload=%d; creating pipeline",pt)
        capture=None
        encoder="software"
        width,height,fps,kbps=320,180,10,300
        if source=="aquarium":
            if not self.capture_enabled:
                raise LiveWireError("live_capture_disabled")
            if requested=="v4l2" and not self.v4l2_available:
                raise LiveWireError("live_v4l2_unavailable")
            encoder="v4l2" if requested!="software" and self.v4l2_available else "software"
            width,height,fps,kbps=profile(quality,encoder)
            try:
                pipe=Gst.parse_launch(pipeline_description(encoder,width,height,fps,kbps,pt))
            except Exception:
                if requested!="auto" or encoder!="v4l2":
                    raise
                encoder="software"
                width,height,fps,kbps=profile("low",encoder)
                pipe=Gst.parse_launch(pipeline_description(encoder,width,height,fps,kbps,pt))
            logging.info("LIVEVIEW aquarium source encoder=%s %dx%d/%dfps",encoder,width,height,fps)
        else:
            # Keep the physically verified test pipeline unchanged.
            pipe=Gst.parse_launch("webrtcbin name=rtc bundle-policy=max-bundle "
            "videotestsrc is-live=true pattern=smpte ! video/x-raw,width=320,height=180,framerate=10/1 "
            "! videoconvert ! video/x-raw,format=I420 ! queue max-size-buffers=2 leaky=downstream "
            "! x264enc tune=zerolatency speed-preset=ultrafast bitrate=300 key-int-max=10 "
            "! video/x-h264,profile=constrained-baseline ! h264parse "
            f"! rtph264pay pt={pt} config-interval=-1 ! application/x-rtp,media=video,encoding-name=H264,payload={pt},clock-rate=90000 ! rtc.")
        rtc=pipe.get_by_name("rtc")
        if rtc is None:
            pipe.set_state(Gst.State.NULL)
            raise LiveWireError("pipeline_webrtc_missing")
        p={"token":token,"identity":identity,"sid":sid,"remote":remote,"local":local,
           "pipeline":pipe,"rtc":rtc,"deadline":self.clock()+15,"sequence":0,"remoteEnded":False,
           "remoteSet":False,"pending":[],"answer":None,"candidates":[],"remoteCount":0,
           "source":source,"encoder":encoder,"width":width,"height":height,"fps":fps,"kbps":kbps,
           "capture":None,"pumpSource":None,"encodedFrames":0}
        self.peer=p

        def on_owner(fn,*args):
            def run():
                if self.peer is p:
                    try: fn(*args)
                    except Exception as exc:
                        logging.error("LIVEVIEW negotiation callback=%s type=%s",fn.__name__,type(exc).__name__)
                        self.close("negotiation_callback_failed")
                return False
            GLib.idle_add(run)

        def ice(_rtc,index,value):
            def store():
                if index!=0: return
                try: candidate(value,local)
                except ValueError:
                    logging.info("LIVEVIEW local ICE candidate skipped (not bound LAN IPv4)")
                    return
                if value not in p["candidates"]:
                    if len(p["candidates"])>=64: raise ValueError("candidate capacity")
                    p["candidates"].append(value)
                    logging.info("LIVEVIEW local ICE accepted count=%d",len(p["candidates"]))
            on_owner(store)
        rtc.connect("on-ice-candidate",ice)

        def check(promise):
            if promise.wait()!=Gst.PromiseResult.REPLIED:
                raise ValueError("GStreamer promise failed")
            reply=promise.get_reply()
            if reply is not None and reply.has_field("error"):
                raise ValueError("GStreamer promise error")
            return reply

        def promise_for(fn):
            def done(promise,*_):
                on_owner(fn,promise)
            return Gst.Promise.new_with_change_func(done,None,None)

        def local_done(promise,answer_text):
            check(promise)
            # Trickle only: prevent accidental unvalidated embedded addresses.
            if any(line.startswith("a=candidate:") for line in answer_text.splitlines()):
                raise ValueError("embedded ICE")
            p["answer"]=answer_text
            logging.info("LIVEVIEW local SDP answer ready")

        def answer_done(promise):
            reply=check(promise)
            answer=reply.get_value("answer")
            if answer is None: raise ValueError("missing answer")
            answer_text=answer.sdp.as_text()
            rtc.emit("set-local-description",answer,promise_for(lambda pr:local_done(pr,answer_text)))

        def remote_done(promise):
            check(promise)
            p["remoteSet"]=True
            logging.info("LIVEVIEW remote SDP applied")
            for value in p["pending"]:
                rtc.emit("add-ice-candidate",0,value)
            p["pending"].clear()
            rtc.emit("create-answer",None,promise_for(answer_done))

        try:
            result,msg=SDP.SDPMessage.new()
            if result!=SDP.SDPResult.OK or SDP.sdp_message_parse_buffer(sdp.encode(),msg)!=SDP.SDPResult.OK:
                raise ValueError("SDP parse")
            offer=WebRTC.WebRTCSessionDescription.new(WebRTC.WebRTCSDPType.OFFER,msg)
            if pipe.set_state(Gst.State.PLAYING)==Gst.StateChangeReturn.FAILURE:
                raise ValueError("pipeline failed")
            logging.info("LIVEVIEW pipeline started; applying remote SDP")
            if source=="test":
                rtc.emit("set-remote-description",offer,promise_for(remote_done))
            else:
                capture=LatestFrame(self.runtime,sid,width,height,fps)
                p["capture"]=capture
                appsrc=pipe.get_by_name("frames")
                pay=pipe.get_by_name("pay")
                parser=pipe.get_by_name("parser")
                fmtp=next((line for line in sdp.splitlines() if line.startswith(f"a=fmtp:{pt} ")), "")
                match=re.search(r"profile-level-id\s*=\s*([0-9a-fA-F]{6})",fmtp,re.I)
                if not match:
                    raise LiveWireError("live_h264_level_missing")
                offered_level=int(match.group(1)[4:6],16)
                encoder_src=pipe.get_by_name("videoencoder").get_static_pad("src")
                def count_encoded(_pad,_info):
                    p["encodedFrames"]+=1
                    return Gst.PadProbeReturn.OK
                encoder_src.add_probe(Gst.PadProbeType.BUFFER,count_encoded)
                def pump():
                    if self.peer is not p:
                        return False
                    try:
                        if time.monotonic()-capture.last_frame>8:
                            raise LiveWireError("live_capture_frame_timeout")
                        raw=capture.read()
                        if raw is not None:
                            buf=Gst.Buffer.new_allocate(None,len(raw),None)
                            buf.fill(0,raw)
                            buf.duration=Gst.SECOND//capture.fps
                            if appsrc.emit("push-buffer",buf)!=Gst.FlowReturn.OK:
                                raise LiveWireError("live_appsrc_push")
                            capture.pushed+=1
                        # Wait for actual H264 payloader caps (including SPS/profile)
                        # rather than inventing negotiation parameters.
                        if not p.get("offerApplied") and p["encodedFrames"]>0 and pay.get_static_pad("src").get_current_caps() is not None:
                            caps=parser.get_static_pad("src").get_current_caps()
                            if caps is not None:
                                st=caps.get_structure(0)
                                actual_profile=st.get_string("profile")
                                actual_level=st.get_string("level")
                                if actual_profile and actual_level:
                                    if actual_profile!="constrained-baseline":
                                        raise LiveWireError("live_h264_profile_mismatch")
                                    levels={"1":10,"1b":9,"1.1":11,"1.2":12,"1.3":13,"2":20,"2.1":21,
                                            "2.2":22,"3":30,"3.1":31,"3.2":32,"4":40,"4.1":41,"4.2":42,
                                            "5":50,"5.1":51,"5.2":52}
                                    if levels.get(actual_level,999)>offered_level:
                                        raise LiveWireError("live_h264_level_mismatch")
                                    p["offerApplied"]=True
                                    logging.info("LIVEVIEW encoded H264 caps verified profile=%s level=%s",actual_profile,actual_level)
                                    rtc.emit("set-remote-description",offer,promise_for(remote_done))
                        return True
                    except Exception as exc:
                        logging.error("LIVEVIEW capture pump failed type=%s code=%s",type(exc).__name__,getattr(exc,"code","unknown"))
                        p["pumpSource"]=None
                        self.close(getattr(exc,"code","capture_failed") if isinstance(exc,LiveWireError) else "capture_failed")
                        return False
                p["pumpSource"]=GLib.timeout_add(50,pump)
        except Exception:
            self.close()
            raise
