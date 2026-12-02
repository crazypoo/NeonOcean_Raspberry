"""Deterministic offspring identity proposal, never a birth authorization."""
import hashlib
import json
import re
import uuid

HEX64 = re.compile(r"[0-9a-f]{64}\Z")
UID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
NAMESPACE = uuid.UUID("4d904f06-0cd5-4d98-b32b-cab1b4a71888")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def parent(value):
    if not isinstance(value, dict) or set(value) != {"owner", "epoch", "revision", "headDigest", "uuid"}:
        raise ValueError("shared birth parent fields")
    if any(not isinstance(value[k], str) or not HEX64.fullmatch(value[k]) for k in ("owner", "epoch", "headDigest")):
        raise ValueError("shared birth parent authority")
    if type(value["revision"]) is not int or not 1 <= value["revision"] < 2**53:
        raise ValueError("shared birth revision")
    if not isinstance(value["uuid"], str) or not UID.fullmatch(value["uuid"]):
        raise ValueError("shared birth parent identity")
    return dict(value)


def proposal(request_id, mother, father):
    """Single-calf humpback pilot; maternal device is the proposed owner.

    Head changes alter the proposal digest but never mint another child for
    the same request and parent identities. Durable request reservation and
    native funding are still mandatory before any actual birth.
    """
    if not isinstance(request_id, str) or not HEX64.fullmatch(request_id):
        raise ValueError("shared birth request")
    mother, father = parent(mother), parent(father)
    if mother["owner"] == father["owner"] or mother["uuid"] == father["uuid"]:
        raise ValueError("shared birth distinct parents")
    seed = {"kind": "shared-humpback-single-calf-v1", "requestId": request_id,
            "mother": [mother["owner"], mother["uuid"]], "father": [father["owner"], father["uuid"]]}
    child = str(uuid.uuid5(NAMESPACE, canonical(seed).decode("ascii")))
    body = {"version": 1, "kind": "shared_birth_proposal", "species": "humpback_whale",
            "requestId": request_id, "mother": mother, "father": father,
            "childUUID": child, "childOwner": mother["owner"]}
    digest = hashlib.sha256(b"NeonOcean-SHARED-BIRTH-PROPOSAL-V1\n" + canonical(body)).hexdigest()
    return {"body": body, "digest": digest, "birthAllowed": False, "ecologyWrites": False}
