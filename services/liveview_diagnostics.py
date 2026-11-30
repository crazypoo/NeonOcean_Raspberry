"""Bounded, non-secret media diagnostics and connection gates.

Never copy GStreamer error text, debug strings, SDP, candidate addresses or
parameter-set bytes into the public response or persistent service log.
"""
from .liveview_h264 import parse_profile_level

def valid_probe_id(value,level):
    try:
        return parse_profile_level(value)==level
    except ValueError:
        return False

def media_transport_ready(state):
    return (state.get("iceConnection") in ("connected","completed")
            and state.get("peerConnection")=="connected"
            and state.get("dtls") in ("connected","unknown"))

def media_error_details(message,error,debug):
    try:
        element=message.src.get_name()
    except Exception:
        element="unknown"
    if element not in ("frames","videoencoder","parser","pay","rtc"):
        # Names from known local Gst factories only, not arbitrary user input.
        element=next((name for name in ("appsrc","x264enc","v4l2h264enc","h264parse",
                         "rtph264pay","webrtcbin","capsfilter","videoconvert","queue","nicesrc","nicesink",
                         "dtlsenc","dtlsdec","dtlssrtpenc","dtlssrtpdec","rtpbin","rtpsession")
                       if element.startswith(name) and element[len(name):].isdigit()),"other")
    text=(str(getattr(error,"message",""))+" "+str(debug or "")).lower()
    if "not-negotiated" in text or "not negotiated" in text or "could not negotiate" in text:
        reason="not_negotiated"
    elif "streamon" in text:
        reason="v4l2_streamon"
    elif "failed to process frame" in text:
        reason="encoder_frame_failed"
    elif "not-linked" in text or "not linked" in text:
        reason="not_linked"
    elif "not enough memory" in text or "allocat" in text:
        reason="allocation_failed"
    elif "internal data stream error" in text:
        reason="internal_stream_error"
    else:
        reason="other"
    return reason,element

def media_caps_snapshot(pipeline):
    output={}
    for name in ("frames","videoencoder","parser","pay"):
        try:
            element=pipeline.get_by_name(name)
            if element is None:
                continue
            for direction in ("sink","src"):
                pad=element.get_static_pad(direction)
                caps=pad.get_current_caps() if pad is not None else None
                if caps is None or caps.is_empty() or caps.is_any():
                    continue
                struct=caps.get_structure(0)
                fields={}
                for key in ("format","profile","level","profile-level-id","packetization-mode",
                            "stream-format","alignment","width","height","payload","clock-rate"):
                    v=struct.get_value(key) if struct.has_field(key) else None
                    if type(v) is int and 0<=v<=1000000:
                        fields[key]=v
                    elif isinstance(v,str) and len(v)<=32 and all(c.isascii() and (c.isalnum() or c in "-._") for c in v):
                        fields[key]=v
                output[name+"."+direction]=fields
        except Exception:
            output[name]="unavailable"
    return output
