"""Opt-in LAN test/viewport peer; GLib owns signaling, bounded workers own frame IPC.
No remote ICE service, audio, or persistent credentials.
"""
import os
import time
import logging
import threading
from .liveview_health import EncoderQualification, MediaProgress
from deployment.probe_liveview_encoder import probe
from .liveview_wire import candidate, offer_payload, offer_codecs, answer_codec, private_ipv4, LiveWireError
from .liveview_h264 import choose_codec, minimum_level, valid_actual_level, checked_probe_id, RANK
from .liveview_diagnostics import media_error_details, media_caps_snapshot, media_transport_ready
from .liveview_capture import LatestFrame, profile, pipeline_description, shared_peer_description
from .liveview_shared import SharedPeerCapture
from .liveview_feedback import Feedback, offered_feedback
from .liveview_budget import MediaBudget, reduced_fps

class LiveTestService:
    def __init__(self, authorize, clock=time.monotonic, shared=None, qualification=None):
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
        self.shared=shared
        self.budget=shared.budget if shared is not None else MediaBudget(self.runtime,clock)
        self.qualification=qualification if qualification is not None else EncoderQualification(probe,clock)
        self.retiring=None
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
                "v4l2Available":self.v4l2_available,"encoderProbe":True,
                "mediaBusy":self.peer is not None or self.retiring is not None or self.qualification.busy(),
                "v4l2Qualification":{q:self.qualification.status(q)["state"] for q in ("low","standard")},
                "captureProfiles":["low","standard"] if self.v4l2_available else ["low"],
                "mediaBudget":self.budget.snapshot(),"playerAvailable":self.reason is None and self.capture_enabled,
                "recoveryMode":"newSessionV1","deploymentMode":"managed" if os.getenv("NEONOCEAN_MANAGED_RELEASE")=="1" else "source"}

    def close(self,reason="stopped"):
        peer,self.peer=self.peer,None
        if peer is not None:
            logging.info("LIVEVIEW peer closed reason=%s",reason)
            now=self.clock()
            self.terminal={sid:v for sid,v in self.terminal.items() if v[-1]>now}
            if len(self.terminal)>=64:
                self.terminal.pop(next(iter(self.terminal)))
            self.terminal[peer["sid"]]=(peer["token"],peer["identity"],peer["remote"],peer["local"],reason,now+60)
            if self.shared is None and peer.get("encoder")=="v4l2" and reason not in ("stopped","lease_or_authorization","live_media_budget_paused","live_transport_timeout","live_media_reset"):
                if reason!="live_capture_frame_timeout":
                    self.qualification.invalidate(peer["quality"])
            if peer.get("feederStop") is not None:
                peer["feederStop"].set()
            if peer.get("capture") is not None:
                try:
                    peer["capture"].close()
                except OSError:
                    logging.warning("LIVEVIEW capture lease cleanup failed; lease will expire")
            if peer.get("pumpSource") is not None:
                self.GLib.source_remove(peer["pumpSource"])
                peer["pumpSource"]=None
            # A wedged V4L2 ioctl may block NULL transition; don't block BLE/GLib.
            # Keep a single retiring pipeline fence. No second encoder until released.
            def retire():
                try:
                    if peer["pipeline"].set_state(self.Gst.State.NULL)==self.Gst.StateChangeReturn.FAILURE:
                        logging.error("LIVEVIEW pipeline NULL transition failed; admission remains fenced")
                        return
                    for key in ("feederThread","softwareProbeThread"):
                        worker=peer.get(key)
                        if worker is not None:
                            worker.join(timeout=6)
                            if worker.is_alive():
                                logging.error("LIVEVIEW worker still retiring stage=%s",key)
                                worker.join()
                except Exception:
                    logging.error("LIVEVIEW pipeline retirement failed")
                    # Deliberately keep admission fenced after an uncertain release.
                    return
                self.GLib.idle_add(done)
            def done():
                if self.shared is not None and peer.get("sharedReserved"):
                    self.shared.release(peer["sid"])
                self.retiring=None
                logging.info("LIVEVIEW pipeline released")
                return False
            if peer.get("source")=="aquarium":
                self.retiring=peer["sid"]
                threading.Thread(target=retire,name="neon-media-retire",daemon=True).start()
            else:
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
        if p.get("source")=="aquarium":
            out["requestedEncoder"]=p["requestedEncoder"]
            out["encoderFallback"]=p["encoderFallback"]
            out.update(h264Level=p["h264Level"],h264MinimumLevel=p["h264MinimumLevel"],
                       h264OfferedLevel=p["h264OfferedLevel"],h264AnswerLevel=p["h264AnswerLevel"],
                       h264ActualLevel=p["h264ActualLevel"],
                       h264ProbeLevel=p.get("h264ProbeLevel"),
                       h264ProbeProfileLevelId=p.get("h264ProbeProfileLevelId"))
        if p.get("capture") is not None:
            c=p["capture"]
            out.update(captureFrames=c.pushed,captureDropped=c.dropped,captureFps=c.fps,
                       captureReadbackUs=c.readback_us,captureFrameAgeMs=c.frame_age_ms)
            progress=p["progress"].snapshot()
            out.update(encoderOutputFrames=progress["encodedCount"],rtpOutputPackets=progress["rtpCount"],
                       captureProgressAgeMs=progress["captureAgeMs"],encoderProgressAgeMs=progress["encodedAgeMs"],
                       rtpProgressAgeMs=progress["rtpAgeMs"],
                       captureSequence=c.sequence,requestedEncoder=p["requestedEncoder"],
                       encoderFallback=p["encoderFallback"])
        if self.shared is not None and p.get("sharedReserved"):
            out["sharedEncoder"]=True
            out["sharedViewers"]=len(self.shared.reserved)
            out["sharedEncoderFrames"]=self.shared.progress.snapshot()["encodedCount"]
            out["sharedKeyframeRequests"]=self.shared.keyframe_requests
            out["sharedKeyframeAccepted"]=self.shared.keyframe_sent
            if p.get("capture") is not None:
                q=p["capture"].sub.snapshot()
                out.update(peerQueueDepth=q["queued"],peerQueueDrops=q["dropped"],peerWaitingForIDR=q["waitingForIDR"])
        if p.get("source")=="aquarium":
            out["mediaBudget"]=self.budget.snapshot()
        if p.get("feedback") is not None:
            out["rtcp"]=p["feedback"].snapshot()
            out["rtcpFeedbackOffered"]=p.get("feedbackOffered",[])
            out["congestionHint"]=p["feedback"].congested()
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
        if self.shared is None and self.capture_enabled:
            self.budget.sample(bool(p and p.get("source")=="aquarium"))
        if p is not None:
            try:
                if self.clock()>=p["deadline"] or not self.authorize(p["token"],p["identity"]):
                    self.close("lease_or_authorization")
                elif p.get("source")=="aquarium" and self.budget.tier==2:
                    self.close("live_media_budget_paused")
                elif self.shared is not None and p.get("sharedReserved") and self.shared.fault:
                    self.close(self.shared.fault)
                else:
                    msg=p["pipeline"].get_bus().pop_filtered(self.Gst.MessageType.ERROR|self.Gst.MessageType.EOS)
                    if msg:
                        if msg.type==self.Gst.MessageType.ERROR:
                            err,debug=msg.parse_error()
                            # Never publish raw SDP, ICE addresses or arbitrary Gst debug text.
                            # Fixed element/stage and reason tokens distinguish a caps failure
                            # from a driver, allocation or transport failure.
                            reason,element=media_error_details(msg,err,debug)
                            logging.error("LIVEVIEW pipeline error domain=%s code=%s element=%s reason=%s",err.domain,err.code,element,reason)
                            logging.info("LIVEVIEW pipeline caps %s",media_caps_snapshot(p["pipeline"]))
                            logging.info("LIVEVIEW pipeline failed state %s",self.diagnostics(p))
                        self.close("pipeline_error_or_eos")
                    else:
                        c=p.get("capture")
                        if p.get("source")=="aquarium" and not p.get("answer") and self.clock()-p["started"]>12:
                            self.close("live_answer_timeout")
                            return True
                        if p.get("source")=="aquarium" and p.get("answer") and not p["mediaStarted"]:
                            # Do not feed the first access unit into an unready DTLS transport.
                            state=self.diagnostics(p)
                            if media_transport_ready(state):
                                p["startFeeder"]()
                                c=p.get("capture")
                            elif self.clock()-p["answerAt"]>12:
                                self.close("live_transport_timeout")
                                return True
                        if c is not None:
                            if self.shared is None and self.budget.tier==1:
                                rate=reduced_fps(c.width,c.fps)
                                if rate<c.fps:
                                    c.fps=rate
                                    c.last_renew=0
                                    logging.info("LIVEVIEW media budget lowered fps=%d",rate)
                                if p["encoder"]=="software" and p["kbps"]>200:
                                    p["pipeline"].get_by_name("videoencoder").set_property("bitrate",200)
                                    p["kbps"]=200
                            c.renew()
                            if p.get("mediaStarted"):
                                fault=p["progress"].fault(self.diagnostics(p).get("iceConnection") in ("connected","completed"))
                                if fault:
                                    self.close(fault)
                                    return True
                        if p.get("answer"):
                            p["feedback"].sample(p["rtc"],self.Gst)
                        # Avoid logging every counter change; state changes or a 2s sample.
                        diag=self.diagnostics(p)
                        stable=tuple(diag.get(k) for k in ("iceConnection","dtls","signaling","peerConnection","source","encoder"))
                        if stable!=p.get("lastState") or self.clock()-p.get("lastLog",0)>=2:
                            logging.info("LIVEVIEW state %s",diag)
                            p["lastState"]=stable
                            p["lastLog"]=self.clock()
            except Exception as exc:
                logging.warning("LIVEVIEW tick failed type=%s",type(exc).__name__)
                self.close(exc.code if isinstance(exc,LiveWireError) else "tick_failed")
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
        if op=="probe":
            if self.budget.tier==2:
                return {"state":"unavailable","reason":"live_media_budget_paused"}
            if not self.v4l2_available:
                return {"state":"unavailable","reason":"v4l2_factory_unavailable"}
            if self.peer is not None or self.retiring is not None:
                return {"state":"busy","reason":"media_busy"}
            return self.qualification.request(cmd["profile"])
        sid=cmd["sessionId"]
        if op=="offer":
            now=self.clock()
            self.used_sessions={key:expiry for key,expiry in self.used_sessions.items() if expiry>now}
            if self.retiring is not None or self.qualification.busy():
                raise LiveWireError("live_encoder_busy")
            if self.peer is not None or len(self.used_sessions)>=64 or sid in self.used_sessions:
                raise LiveWireError("live_peer_busy_or_replay")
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
                if op=="stop":
                    # Cleanup can arrive after the bus already retired this peer.
                    return {"sessionId":sid,"state":"closed","answer":None,"candidates":[]}
                raise LiveWireError("live_ended_"+ended[4])
            raise PermissionError("peer unavailable")
        if op=="check_ice":
            return {"authorized":True}
        if op=="stop":
            self.close()
            return {"sessionId":sid,"state":"closed","answer":None,"candidates":[]}
        if op=="quality":
            if self.shared is not None and p.get("sharedReserved"):
                raise LiveWireError("live_shared_quality_fixed")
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
            c.fps=reduced_fps(c.width,fps) if self.budget.tier==1 else fps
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
        codec=None
        level=floor=None
        capture=None
        encoder="software"
        width,height,fps,kbps=320,180,10,300
        if source=="aquarium":
            if not self.capture_enabled:
                raise LiveWireError("live_capture_disabled")
            if self.budget.tier==2:
                raise LiveWireError("live_media_budget_paused")
            if requested=="v4l2" and not self.v4l2_available:
                raise LiveWireError("live_v4l2_unavailable")
            qualified=self.qualification.status(quality)["state"]=="verified"
            if self.shared is not None and self.shared.spec is not None and self.shared.spec[0]=="v4l2" and self.shared.evidence:
                qualified=True
            if requested=="v4l2" and not qualified:
                raise LiveWireError("live_v4l2_probe_required")
            encoder="v4l2" if requested!="software" and self.v4l2_available and qualified else "software"
            codecs=offer_codecs(sdp)
            def select(kind):
                w,h,rate,bitrate=profile(quality,kind)
                try:
                    selected,configured=choose_codec(codecs,w,h,rate,bitrate,kind)
                except ValueError:
                    raise LiveWireError("live_h264_level_unsupported") from None
                return w,h,rate,bitrate,selected,configured
            try:
                width,height,fps,kbps,codec,level=select(encoder)
            except LiveWireError:
                if requested!="auto" or encoder!="v4l2":
                    raise
                encoder="software"
                width,height,fps,kbps,codec,level=select(encoder)
            pt=codec.payload
            def create_pipeline():
                return Gst.parse_launch(shared_peer_description(pt) if self.shared is not None else pipeline_description(encoder,width,height,fps,kbps,pt,level))
            try:
                pipe=create_pipeline()
            except Exception:
                if encoder=="v4l2":
                    self.qualification.invalidate(quality)
                if requested!="auto" or encoder!="v4l2":
                    raise
                encoder="software"
                width,height,fps,kbps,codec,level=select(encoder)
                pt=codec.payload
                pipe=create_pipeline()
            floor=minimum_level(width,height,fps,kbps)
            logging.info("LIVEVIEW aquarium source encoder=%s %dx%d/%dfps payload=%d level=%s minimum=%s offered=%s",encoder,width,height,fps,pt,level,floor,codec.level)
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
           "capture":None,"pumpSource":None,"encodedFrames":0,
           "quality":quality,"requestedEncoder":requested,
           "h264Level":level,"h264MinimumLevel":floor,
           "h264OfferedLevel":codec.level if codec else None,
           "h264AnswerLevel":None,"h264ActualLevel":None,
           "encoderFallback":source=="aquarium" and requested=="auto" and encoder=="software",
           "started":self.clock(),"progress":MediaProgress(self.clock),
           "mediaStarted":False,"feederStop":None,"feederThread":None,
           "feedback":Feedback(),"feedbackOffered":sorted(offered_feedback(sdp,pt))}
        self.peer=p

        def on_owner(fn,*args):
            def run():
                if self.peer is p:
                    try: fn(*args)
                    except Exception as exc:
                        logging.error("LIVEVIEW negotiation callback=%s type=%s code=%s",fn.__name__,type(exc).__name__,exc.code if isinstance(exc,LiveWireError) else "unknown")
                        self.close(exc.code if isinstance(exc,LiveWireError) else "negotiation_callback_failed")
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
            # The encoder must not wait for WebRTC downstream to accept its first buffer
            # before creating the SDP answer. Start frame feeding only after the answer.
            if source=="aquarium":
                negotiated=answer_codec(answer_text,pt)
                # Never claim asymmetry or a max-recv extension to exceed the offer.
                if not valid_actual_level(negotiated.level,p["h264ProbeLevel"],codec.level):
                    raise LiveWireError("live_answer_level_mismatch")
                p["h264AnswerLevel"]=negotiated.level
            p["answer"]=answer_text
            p["answerAt"]=self.clock()
            logging.info("LIVEVIEW local SDP answer ready")
            if source=="aquarium":
                logging.info("LIVEVIEW waiting for authenticated ICE/DTLS before capture")

        def answer_done(promise):
            reply=check(promise)
            answer=reply.get_value("answer")
            if answer is None: raise ValueError("missing answer")
            answer_text=answer.sdp.as_text()
            if source=="aquarium":
                # Validate before setting local SDP; report explicit missing/invalid
                # fmtp reasons, never log the full answer or its credentials.
                selected=answer_codec(answer_text,pt)
                if not valid_actual_level(selected.level,p["h264ProbeLevel"],codec.level):
                    raise LiveWireError("live_answer_level_mismatch")
                logging.info("LIVEVIEW SDP codec verified payload=%d profileLevelId=%s level=%s",pt,selected.profile_level,selected.level)
            rtc.emit("set-local-description",answer,promise_for(lambda pr:local_done(pr,answer_text)))

        def remote_done(promise):
            check(promise)
            p["remoteSet"]=True
            logging.info("LIVEVIEW remote SDP applied")
            for value in p["pending"]:
                rtc.emit("add-ice-candidate",0,value)
            p["pending"].clear()
            rtc.emit("create-answer",None,promise_for(answer_done))

        def start_feeder():
            if self.shared is not None:
                sub=self.shared.attach(sid,Gst,GLib)
                capture=SharedPeerCapture(self.shared,sid,sub)
            else:
                capture=LatestFrame(self.runtime,sid,width,height,fps)
            p["capture"]=capture
            p["progress"]=MediaProgress(self.clock)
            progress=p["progress"]
            appsrc=pipe.get_by_name("frames")
            parser=pipe.get_by_name("parser")
            pay=pipe.get_by_name("pay")
            stop=threading.Event()
            p["feederStop"]=stop
            def fail(code):
                def finish():
                    if self.peer is p:
                        self.close(code)
                    return False
                GLib.idle_add(finish)
            checked=None
            def verify_encoded(pad,info):
                nonlocal checked
                # Validate the actual parser caps and any subsequent caps changes.
                caps=pad.get_current_caps()
                if caps is None or caps.is_empty():
                    fail("live_h264_caps_missing")
                    return Gst.PadProbeReturn.DROP
                st=caps.get_structure(0)
                actual_profile=st.get_string("profile")
                actual_level=st.get_string("level")
                ceiling=min((level,p["h264AnswerLevel"]),key=RANK.get)
                if actual_profile!="constrained-baseline" or not valid_actual_level(actual_level,floor,ceiling):
                    fail("live_h264_profile_or_level_mismatch")
                    return Gst.PadProbeReturn.DROP
                if checked!=(actual_profile,actual_level):
                    checked=(actual_profile,actual_level)
                    p["h264ActualLevel"]=actual_level
                    logging.info("LIVEVIEW encoded H264 caps verified profile=%s level=%s",actual_profile,actual_level)
                progress.advance("encoded")
                return Gst.PadProbeReturn.OK
            def count_rtp(_pad,_info):
                progress.advance("rtp")
                return Gst.PadProbeReturn.OK
            parser.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER,verify_encoded)
            pay.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER,count_rtp)
            def feedback_event(_pad,info):
                event=info.get_event()
                st=event.get_structure() if event is not None else None
                if st is not None and st.get_name()=="GstForceKeyUnit":
                    p["feedback"].event()
                    if self.shared is not None:
                        capture.sub.request_keyframe()
                        return Gst.PadProbeReturn.DROP
                # Single-peer path leaves native upstream feedback intact.
                return Gst.PadProbeReturn.OK
            pay.get_static_pad("src").add_probe(Gst.PadProbeType.EVENT_UPSTREAM,feedback_event)
            def feed():
                # Only this worker reads raw files and copies/pushes frames.
                # The GLib owner renews the lease and handles authentication/SDP.
                last_pts=-1
                while not stop.wait(.025):
                    try:
                        if self.shared is not None:
                            # Never drop an encoded delta inside appsrc. Slow viewers
                            # lose their own queue and resume at the next complete IDR.
                            if appsrc.get_property("current-level-buffers")>=1:
                                continue
                            au=capture.sub.take()
                            if au is None or stop.is_set():
                                continue
                            raw=au.data
                        else:
                            raw=capture.read(renew=False)
                            if raw is None or stop.is_set():
                                continue
                            if appsrc.get_property("current-level-buffers")>=1:
                                capture.dropped+=1
                                continue
                        progress.advance("capture")
                        buf=Gst.Buffer.new_allocate(None,len(raw),None)
                        buf.fill(0,raw)
                        if self.shared is not None and not au.random_access:
                            buf.set_flags(Gst.BufferFlags.DELTA_UNIT)
                        clock=pipe.get_clock()
                        base=pipe.get_base_time()
                        if clock is not None and base not in (0,Gst.CLOCK_TIME_NONE):
                            pts=max(last_pts+1,clock.get_time()-base,0)
                            buf.pts=pts
                            last_pts=pts
                        # Otherwise appsrc do-timestamp supplies time when its clock is available.
                        buf.dts=Gst.CLOCK_TIME_NONE
                        buf.duration=au.duration_ns if self.shared is not None else Gst.SECOND//capture.fps
                        if stop.is_set():
                            break
                        if appsrc.emit("push-buffer",buf)!=Gst.FlowReturn.OK:
                            if not stop.is_set():
                                fail("live_appsrc_push")
                            break
                        capture.pushed+=1
                    except Exception as exc:
                        logging.error("LIVEVIEW feeder failed type=%s",type(exc).__name__)
                        if not stop.is_set():
                            fail("live_capture_worker_failed")
                        break
            p["mediaStarted"]=True
            p["feederThread"]=threading.Thread(target=feed,name="neon-frame-feed",daemon=True)
            p["feederThread"].start()
            logging.info("LIVEVIEW capture feeder started encoder=%s",encoder)

        p["startFeeder"]=start_feeder

        def begin_negotiation(evidence=None):
            result,msg=SDP.SDPMessage.new()
            if result!=SDP.SDPResult.OK or SDP.sdp_message_parse_buffer(sdp.encode(),msg)!=SDP.SDPResult.OK:
                raise ValueError("SDP parse")
            offer=WebRTC.WebRTCSessionDescription.new(WebRTC.WebRTCSDPType.OFFER,msg)
            if source=="aquarium":
                try:
                    measured_id,measured_level=checked_probe_id(evidence or {},floor,level)
                except ValueError:
                    raise LiveWireError("live_encoder_sps_preflight_failed") from None
                p["h264ProbeLevel"]=measured_level
                p["h264ProbeProfileLevelId"]=measured_id
                if self.shared is not None:
                    self.shared.set_evidence(sid,evidence)
                transceiver=rtc.emit("get-transceiver",0)
                if transceiver is None:
                    raise LiveWireError("live_transceiver_missing")
                transceiver.set_property("direction",WebRTC.WebRTCRTPTransceiverDirection.SENDONLY)
                # Advertise the measured SPS ID for this exact encoder configuration.
                # x264 stays free to choose its actual level; V4L2 stays explicitly 3.1.
                caps_text=f"application/x-rtp,media=video,encoding-name=H264,payload={pt},clock-rate=90000,packetization-mode=(string)1,profile-level-id=(string){measured_id}"
                # Feedback is negotiated only when offered and opt-in; native
                # webrtcbin/rtpbin handles retransmission, not a custom RTP cache.
                if self.shared is not None or os.getenv("NEONOCEAN_LIVE_FEEDBACK")=="1":
                    offered=set(p["feedbackOffered"])
                    for label,field in (("nack","rtcp-fb-nack"),("nack pli","rtcp-fb-nack-pli"),("ccm fir","rtcp-fb-ccm-fir")):
                        if label in offered:
                            caps_text+=f",{field}=(boolean)true"
                    if "nack" in offered and transceiver.find_property("do-nack") is not None:
                        transceiver.set_property("do-nack",True)
                caps=Gst.Caps.from_string(caps_text)
                transceiver.set_property("codec-preferences",caps)
                logging.info("LIVEVIEW encoder SPS preflight verified encoder=%s profileLevelId=%s level=%s",encoder,measured_id,measured_level)
            if pipe.set_state(Gst.State.PLAYING)==Gst.StateChangeReturn.FAILURE:
                raise LiveWireError("live_pipeline_start_failed")
            logging.info("LIVEVIEW pipeline started; applying remote SDP")
            rtc.emit("set-remote-description",offer,promise_for(remote_done))

        try:
            existing_evidence=None
            if source=="aquarium" and self.shared is not None:
                existing_evidence=self.shared.reserve(sid,(encoder,width,height,fps,kbps,level))
                p["sharedReserved"]=True
            if existing_evidence is not None:
                begin_negotiation(existing_evidence)
            elif source=="aquarium" and encoder=="software":
                # This bounded probe encodes synthetic frames only, not aquarium
                # pixels. Run outside GLib so authorized ICE/poll/stop still work.
                def probe_software():
                    try:
                        evidence=probe("software","low",realtime=False)
                    except Exception:
                        evidence={"encoded":False}
                    on_owner(begin_negotiation,evidence)
                p["softwareProbeThread"]=threading.Thread(target=probe_software,name="neon-software-sps",daemon=True)
                p["softwareProbeThread"].start()
                logging.info("LIVEVIEW software SPS preflight started")
            elif source=="aquarium":
                evidence=self.qualification.status(quality)
                begin_negotiation(dict(evidence,encoded=evidence.get("state")=="verified"))
            else:
                begin_negotiation()
        except Exception:
            self.close("start_failed")
            raise
