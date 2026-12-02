"""Transport-independent proof gate. Only the eventual TLS owner may use
a successful result; this module cannot establish a network session."""
from . import shared_contract as wire
from . import shared_identity as crypto

def authenticate(admission,*,enabled,pins,peer,public_key,local_id,local_nonce,peer_nonce,peer_offer,signature,initiator,local_offer=None):
    if type(initiator) is not bool or not wire.guest_allowed(enabled,peer,public_key,pins):
        return None
    # Rate-limit cryptographic work as well as challenge issuance.
    if not admission.allow(peer):
        return None
    try:
        agreed=wire.negotiate(wire.offer() if local_offer is None else local_offer,peer_offer)
        a,b=(local_id,peer) if initiator else (peer,local_id)
        na,nb=(local_nonce,peer_nonce) if initiator else (peer_nonce,local_nonce)
        payload=wire.transcript(a,b,na,nb,peer,agreed)
        # A challenge is single-use, even if verification fails.
        if not admission.consume(peer,local_nonce):
            return None
        if not crypto.verify(public_key,payload,signature):
            return None
        return {"peer":peer,"role":"guest_observe","agreed":agreed}
    except (TypeError,ValueError,OSError):
        return None
