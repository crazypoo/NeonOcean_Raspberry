"""Automatic, licence-aware science acquisition for the Raspberry Pi authority.

The module is deliberately a sidecar to the ecology store.  It owns source
policies, bounded network fetches, record-level rights proofs, cursors and
deterministic behaviour candidates.  It never writes a world snapshot.  A
SciencePack or the existing owner-reviewed Science candidate path remains the
only way knowledge can become a distributable projection.

The implementation is intentionally standard-library only.  Every network
operation is opt-in through the allow-listed source catalogue, single-flight,
bounded and cancellable at the scheduler boundary.  A missing policy proof or
unknown licence is persisted as quarantine rather than silently promoted.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import sqlite3
import ssl
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

from .neonpack import atomic_json, canonical, strict_json, version

VERSION = 1
DB_NAME = "science-auto.sqlite3"
RULE_FILE = "science-rules-v1.json"
MAX_DB_BYTES = 16 * 1024 * 1024
MAX_RESPONSE_BYTES = 512 * 1024
MAX_RECORD_BYTES = 32 * 1024
MAX_TEXT = 4096
MAX_RECORDS_PER_PAGE = 64
MAX_SOURCES = 8
MAX_CURSOR = 512
MAX_ERROR = 512
MAX_CANDIDATES = 256
MAX_EVIDENCE_PER_CANDIDATE = 16
MAX_RETRIES = 8
FETCH_TIMEOUT = 15.0
DEFAULT_INTERVAL = 24 * 60 * 60.0
POLICY_INTERVAL = 7 * 24 * 60 * 60.0
MIN_BACKOFF = 30.0
MAX_BACKOFF = 6 * 60 * 60.0
JITTER = 0.10

LICENSES = frozenset(("CC0-1.0", "CC-BY-4.0", "Public-Domain"))
REJECTED_LICENSES = frozenset(("CC-BY-NC-4.0", "CC-BY-ND-4.0", "CC-BY-SA-4.0", "All-Rights-Reserved"))
SOURCE_STATES = frozenset(("enabled", "configured", "review_required", "paused", "blocked", "withdrawn"))
RECORD_STATES = frozenset(("accepted", "quarantine", "withdrawn"))
RULE_TYPES = frozenset((
    "cooperative_hunt", "predator_defense", "group_travel", "seasonal_migration",
    "parental_care", "dive_profile", "courtship_display", "habitat_preference",
))
_BEHAVIOR_CHOICES = (
    (("cooperat", "coordinat", "group hunt", "pack"), "cooperative_hunt", {"strength": 0.25, "range": 0.65}),
    (("predat", "defen", "anti-pred", "escape"), "predator_defense", {"strength": 0.20, "range": 0.55}),
    (("migrat", "seasonal movement", "route"), "seasonal_migration", {"strength": 0.20, "range": 0.80}),
    (("parent", "calf", "juvenile", "育幼"), "parental_care", {"strength": 0.20, "range": 0.50}),
    (("dive", "diving", "depth", "潜水"), "dive_profile", {"strength": 0.15, "range": 0.75}),
    (("social", "school", "pod", "群居"), "group_travel", {"strength": 0.18, "range": 0.60}),
    (("courtship", "mating", "breed", "求偶"), "courtship_display", {"strength": 0.15, "range": 0.45}),
)
_NEGATION_RE = re.compile(r"(?:\bno\b|\bnot\b|\bnever\b|\bwithout\b|\black(?:s|ed)?\b|\babsence\b|\bdoesn't\b|\bdidn't\b|\b未见\b|\b没有\b|\b无\b|\b并非\b)", re.IGNORECASE)
EVIDENCE_KINDS = frozenset(("taxonomy", "distribution", "environment", "life_history", "physiology", "diet", "behavior", "education"))
SPECIES_RE = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")
ID_RE = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
HEX64_RE = re.compile(r"[0-9a-f]{64}\Z")


# These are policy records, not claims that every endpoint is currently
# healthy.  The state is intentionally visible in the device status.  NOAA
# requires a concrete dataset rights proof before it is enabled; WoRMS and
# OpenAlex remain conditional and therefore disabled by default.
SOURCE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "sourceId": "itis", "name": "ITIS", "domains": ["itis.gov"],
        "endpoint": "https://itis.gov/ITISWebService/jsonservice/searchForAnyMatch",
        "policyUrl": "https://itis.gov/web_service.html", "policyVersion": "2026-12-06",
        "policyState": "enabled", "defaultLicense": "CC0-1.0", "accessMode": "query_only",
        "categories": ["taxonomy"], "interval": DEFAULT_INTERVAL,
    },
    {
        "sourceId": "noaa", "name": "NOAA Fisheries/NOS", "domains": ["fisheries.noaa.gov", "oceanservice.noaa.gov"],
        "endpoint": "https://www.fisheries.noaa.gov/", "policyUrl": "https://www.fisheries.noaa.gov/inport/about",
        "policyVersion": "2026-12-06", "policyState": "review_required", "defaultLicense": None,
        "accessMode": "cache_redistribute", "categories": ["distribution", "environment", "life_history"],
        "interval": DEFAULT_INTERVAL,
    },
    {
        "sourceId": "obis", "name": "OBIS", "domains": ["api.obis.org"],
        "endpoint": "https://api.obis.org/v3/occurrence", "policyUrl": "https://manual.obis.org/policy.html",
        "policyVersion": "2026-12-06", "policyState": "enabled", "defaultLicense": None,
        "accessMode": "cache_redistribute", "categories": ["distribution", "environment"],
        "interval": DEFAULT_INTERVAL,
    },
    {
        "sourceId": "gbif", "name": "GBIF", "domains": ["api.gbif.org"],
        "endpoint": "https://api.gbif.org/v1/species/match", "policyUrl": "https://www.gbif.org/terms",
        "policyVersion": "2026-12-06", "policyState": "enabled", "defaultLicense": None,
        "accessMode": "query_only", "categories": ["taxonomy", "distribution"], "interval": DEFAULT_INTERVAL,
    },
    {
        "sourceId": "europe_pmc", "name": "Europe PMC", "domains": ["www.ebi.ac.uk"],
        "endpoint": "https://www.ebi.ac.uk/europepmc/webservices/rest/search", "policyUrl": "https://dev.europepmc.org/downloads/openaccess",
        "policyVersion": "2026-12-06", "policyState": "enabled", "defaultLicense": None,
        "accessMode": "query_only", "categories": ["behavior", "physiology", "life_history", "education"],
        "interval": DEFAULT_INTERVAL,
    },
    {
        "sourceId": "worms", "name": "WoRMS", "domains": ["marinespecies.org"],
        "endpoint": "https://www.marinespecies.org/aphia.php", "policyUrl": "https://www.marinespecies.org/usersrequest.php",
        "policyVersion": "2026-12-06", "policyState": "blocked", "defaultLicense": None,
        "accessMode": "query_only", "categories": ["taxonomy"], "interval": DEFAULT_INTERVAL,
    },
    {
        "sourceId": "openalex", "name": "OpenAlex", "domains": ["api.openalex.org"],
        "endpoint": "https://api.openalex.org/works", "policyUrl": "https://help.openalex.org/api/authentication/",
        "policyVersion": "2026-12-06", "policyState": "blocked", "defaultLicense": None,
        "accessMode": "query_only", "categories": ["behavior", "education"], "interval": DEFAULT_INTERVAL,
    },
)


def _text(value: Any, label: str, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or any(ord(ch) < 32 and ch not in "\n\t" for ch in value):
        raise ValueError("science auto " + label)
    return value.strip()


def _optional_text(value: Any, label: str, limit: int = MAX_TEXT) -> str | None:
    if value is None or value == "":
        return None
    return _text(value, label, limit)


def _id(value: Any, label: str = "id", limit: int = 64) -> str:
    if not isinstance(value, str) or len(value) > limit or not ID_RE.fullmatch(value):
        raise ValueError("science auto " + label)
    return value


def _species(value: Any) -> str:
    if not isinstance(value, str) or not SPECIES_RE.fullmatch(value):
        raise ValueError("science auto species")
    return value


def _uuid(value: Any, label: str = "request id") -> str:
    try:
        result = str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("science auto " + label) from exc
    if result != value.lower():
        raise ValueError("science auto " + label)
    return result


def _json(value: Any, label: str, limit: int = MAX_RECORD_BYTES) -> str:
    try:
        raw = canonical(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("science auto " + label) from exc
    if len(raw) > limit:
        raise ValueError("science auto " + label)
    return raw.decode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _decode_page_cursor(value: Any, label: str) -> tuple[float, str] | None:
    value = _optional_text(value, label, MAX_CURSOR)
    if not value:
        return None
    stamp, separator, identity = value.partition(":")
    try:
        parsed = float(stamp)
    except (TypeError, ValueError):
        raise ValueError("science auto " + label) from None
    if not math.isfinite(parsed) or not separator or not identity or len(identity) > 256:
        raise ValueError("science auto " + label)
    return parsed, identity


def _encode_page_cursor(stamp: Any, identity: Any) -> str:
    value = f"{float(stamp):.17g}:{str(identity)[:256]}"
    if len(value) > MAX_CURSOR:
        raise ValueError("science auto page cursor")
    return value


def normalise_license(value: Any) -> str | None:
    """Return only the exact allow-list spelling; everything else is unknown."""
    if not isinstance(value, str):
        return None
    raw = value.strip().lower().replace("_", "-")
    if raw in {"cc0", "cc0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/", "http://creativecommons.org/publicdomain/zero/1.0/"}:
        return "CC0-1.0"
    if raw in {"cc-by-4.0", "cc by 4.0", "https://creativecommons.org/licenses/by/4.0/", "http://creativecommons.org/licenses/by/4.0/"}:
        return "CC-BY-4.0"
    if raw in {"public domain", "public-domain", "pd", "https://creativecommons.org/publicdomain/"}:
        return "Public-Domain"
    if raw in {x.lower() for x in REJECTED_LICENSES} or "noncommercial" in raw or "no derivatives" in raw or "sharealike" in raw:
        return None
    return None


def _license_uri(license_name: str | None) -> str | None:
    return {
        "CC0-1.0": "https://creativecommons.org/publicdomain/zero/1.0/",
        "CC-BY-4.0": "https://creativecommons.org/licenses/by/4.0/",
        "Public-Domain": "https://creativecommons.org/publicdomain/",
    }.get(license_name)


def _safe_number(value: Any, lo: float = -1e12, hi: float = 1e12) -> float | None:
    if type(value) not in (int, float) or not math.isfinite(float(value)) or not lo <= float(value) <= hi:
        return None
    return float(value)


def _canonical_taxon_name(value: Any) -> str:
    """Return a bounded comparison key, never a display or identity value."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _taxon_identity(value: Any, species_id: str) -> str:
    """Collapse a known catalogue alias while retaining unknown names."""
    name = _canonical_taxon_name(value)
    if not name:
        return ""
    # Do not pass a one-item fallback here: an unknown external name must not
    # be silently treated as the requested species during conflict checks.
    mapped = _species_id(value, ())
    return species_id if mapped == species_id else name


def _unit(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip().lower().replace("μ", "u").replace("°", "")


def _marker(value: Any) -> bool:
    return value is True or (isinstance(value, str) and value.strip().lower() in {"1", "true", "yes", "y"}) or (type(value) is int and value == 1)


def _convert_measurement(value: Any, unit: Any, factors: Mapping[str, float], default: str) -> tuple[float | None, str]:
    number = _safe_number(value)
    if number is None:
        return None, ""
    source_unit = _unit(unit) or default
    factor = factors.get(source_unit)
    if factor is None:
        return None, source_unit
    result = number * factor
    return (result if math.isfinite(result) and abs(result) <= 1e12 else None), source_unit


def _standardise_metadata(row: Mapping[str, Any], *, kind: str, independent_group: str) -> dict[str, Any]:
    """Canonicalise source measurements and quality markers without lossy text copying."""
    metadata: dict[str, Any] = {
        "independentGroup": independent_group,
        "studyType": str(row.get("studyType") or ("observation" if kind == "distribution" else "index"))[:64],
    }
    for key in ("depth", "decimalLatitude", "decimalLongitude", "eventDate", "temperature", "salinity", "oxygen", "lifeStage", "sampleSize", "isOpenAccess"):
        if key not in row:
            continue
        value = row[key]
        if key in ("decimalLatitude", "decimalLongitude") and type(value) in (int, float):
            value = round(float(value), 1)
        if isinstance(value, (str, int, float, bool)) and not (type(value) is float and not math.isfinite(value)):
            metadata[key] = value

    depth_raw = row.get("depthMeters", row.get("depthFt", row.get("depth")))
    depth_default = "m" if "depthMeters" in row or "depthFt" not in row else "ft"
    depth, depth_unit = _convert_measurement(depth_raw, row.get("depthUnit") or row.get("depthUnits"), {"m": 1.0, "meter": 1.0, "meters": 1.0, "metre": 1.0, "metres": 1.0, "cm": 0.01, "ft": 0.3048, "feet": 0.3048, "km": 1000.0}, depth_default)
    if depth is not None:
        metadata["depthMeters"] = round(depth, 6)
        metadata["depthOriginalUnit"] = depth_unit
    temperature_raw = row.get("temperatureC", row.get("temperatureF", row.get("temperature")))
    temperature_unit = row.get("temperatureUnit") or row.get("temperatureUnits") or ("c" if "temperatureC" in row else "f" if "temperatureF" in row else "c")
    temperature, temperature_source = _convert_measurement(temperature_raw, temperature_unit, {"c": 1.0, "celsius": 1.0, "f": 5.0 / 9.0, "fahrenheit": 5.0 / 9.0, "k": 1.0}, "c")
    # Kelvin requires an offset, unlike the multiplicative units above.
    if temperature is not None and _unit(temperature_source) in ("k",):
        temperature -= 273.15
    elif temperature is not None and _unit(temperature_source) in ("f", "fahrenheit"):
        temperature = (float(temperature_raw) - 32.0) * 5.0 / 9.0
    if temperature is not None and -273.15 <= temperature <= 1000.0:
        metadata["temperatureC"] = round(temperature, 6)
        metadata["temperatureOriginalUnit"] = temperature_source
    salinity_raw = row.get("salinityPSU", row.get("salinity"))
    salinity, salinity_source = _convert_measurement(salinity_raw, row.get("salinityUnit") or row.get("salinityUnits"), {"psu": 1.0, "ppt": 1.0, "g/kg": 1.0, "gkg": 1.0}, "psu")
    if salinity is not None and 0.0 <= salinity <= 100.0:
        metadata["salinityPSU"] = round(salinity, 6)
        metadata["salinityOriginalUnit"] = salinity_source
    oxygen_raw = row.get("oxygenMgL", row.get("oxygen"))
    oxygen, oxygen_source = _convert_measurement(oxygen_raw, row.get("oxygenUnit") or row.get("oxygenUnits"), {"mg/l": 1.0, "mg/liter": 1.0, "mg per l": 1.0, "mmol/l": 32.0, "umol/l": 0.032}, "mg/l")
    if oxygen is not None and 0.0 <= oxygen <= 1000.0:
        metadata["oxygenMgL"] = round(oxygen, 6)
        metadata["oxygenOriginalUnit"] = oxygen_source

    polarity = str(row.get("evidencePolarity") or row.get("polarity") or "support").strip().lower()
    if _marker(row.get("contradicts")) or polarity in {"contradict", "contradiction", "opposes", "opposition", "negative"}:
        polarity = "contradict"
    elif row.get("supports") is False or (isinstance(row.get("supports"), str) and row.get("supports").strip().lower() in {"0", "false", "no", "n"}):
        polarity = "contradict"
    else:
        polarity = "support"
    metadata["evidencePolarity"] = polarity
    retracted = bool(_marker(row.get("isRetracted")) or _marker(row.get("retracted")) or _marker(row.get("isWithdrawn")) or _marker(row.get("withdrawn")) or row.get("retraction") or row.get("retractionDate"))
    if retracted:
        metadata["retracted"] = True
        metadata["researchQuality"] = "withdrawn"
    elif _marker(row.get("peerReviewed")) or str(row.get("publicationType") or "").lower() in {"journal article", "research article", "review"}:
        metadata["researchQuality"] = "peer_reviewed"
    elif metadata["studyType"] == "observation":
        metadata["researchQuality"] = "observation"
    else:
        metadata["researchQuality"] = "unreviewed"
    metadata["childSafe"] = not (row.get("childSafe") is False or (isinstance(row.get("childSafe"), str) and row.get("childSafe").strip().lower() in {"0", "false", "no", "n"}))
    metadata["childSafetyNote"] = "structured educational fact; no procedural instruction"
    return metadata


@lru_cache(maxsize=1)
def _species_catalog() -> dict[str, dict[str, str]]:
    """Load the bundled species identity map without changing it."""
    data_root = Path(__file__).resolve().parents[1] / "godot" / "data"
    result: dict[str, dict[str, str]] = {}
    try:
        raw = strict_json((data_root / "species.json").read_bytes())
        rows = raw if isinstance(raw, list) else []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                continue
            sid = row["id"]
            if not SPECIES_RE.fullmatch(sid):
                continue
            names = [sid, row.get("name"), row.get("scientificName"), row.get("commonName")]
            result[sid] = {str(n).strip().lower(): sid for n in names if isinstance(n, str) and n.strip()}
    except (OSError, ValueError, TypeError):
        pass
    # The catalog has more complete scientific names than species.json in
    # some releases.  Merge it only as an identity lookup.
    try:
        from . import ocean_catalog
        for sid, row in ocean_catalog._load().get("species", {}).items():  # type: ignore[attr-defined]
            if isinstance(row, dict):
                result.setdefault(sid, {})
                for name in (sid, row.get("scientificName")):
                    if isinstance(name, str) and name.strip():
                        result[sid][name.strip().lower()] = sid
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return result


def _species_id(value: Any, requested: Iterable[str] = ()) -> str | None:
    if isinstance(value, str) and SPECIES_RE.fullmatch(value):
        catalog = _species_catalog()
        if value in catalog:
            return value
    if isinstance(value, str):
        needle = value.strip().lower()
        for sid, names in _species_catalog().items():
            if needle in names:
                return sid
    requested = list(requested)
    return requested[0] if len(requested) == 1 else None


def _safe_url(url: Any, domains: Iterable[str], resolver: Callable[..., Any] = socket.getaddrinfo) -> str:
    if not isinstance(url, str) or len(url) > 2048:
        raise ValueError("science auto url")
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme != "https" or not host or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ValueError("science auto url policy")
    allowed = tuple(str(d).lower().rstrip(".") for d in domains)
    if not any(host == domain or host.endswith("." + domain) for domain in allowed):
        raise ValueError("science auto domain policy")
    # Resolve every hop and reject local/reserved addresses.  A resolver is
    # injectable for deterministic offline tests and does not make a request.
    try:
        answers = resolver(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except (OSError, socket.gaierror) as exc:
        raise ValueError("science auto dns unavailable") from exc
    if not answers:
        raise ValueError("science auto dns unavailable")
    for answer in answers:
        address = answer[4][0] if isinstance(answer, tuple) and len(answer) > 4 else None
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("science auto dns address") from exc
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            raise ValueError("science auto private address")
    return urllib.parse.urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # pragma: no cover - urllib callback
        return None


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str]
    body: bytes
    url: str


class SafeFetcher:
    """HTTPS fetcher with domain, DNS, redirect and byte/time boundaries."""

    def __init__(self, policy: Mapping[str, Any], *, opener: Any = None, resolver: Callable[..., Any] = socket.getaddrinfo, timeout: float = FETCH_TIMEOUT):
        self.policy = policy
        self.opener = opener or urllib.request.build_opener(_NoRedirect())
        self.resolver = resolver
        self.timeout = max(1.0, min(float(timeout), 30.0))

    def fetch(self, url: str, *, headers: Mapping[str, str] | None = None, etag: str | None = None, last_modified: str | None = None) -> Response:
        current = _safe_url(url, self.policy["domains"], self.resolver)
        request_headers = {"Accept": "application/json", "Accept-Encoding": "identity", "User-Agent": "NeonOcean-Science/1"}
        if headers:
            request_headers.update({str(k): str(v) for k, v in headers.items() if len(str(k)) <= 64 and len(str(v)) <= 512})
        if etag:
            request_headers["If-None-Match"] = etag
        if last_modified:
            request_headers["If-Modified-Since"] = last_modified
        for _ in range(4):
            request = urllib.request.Request(current, headers=request_headers, method="GET")
            try:
                response = self.opener.open(request, timeout=self.timeout)
                status = int(getattr(response, "status", getattr(response, "code", 200)))
                response_headers = {str(k).lower(): str(v) for k, v in getattr(response, "headers", {}).items()}
                body = b"" if status == 304 else self._read(response)
                return Response(status, response_headers, body, current)
            except urllib.error.HTTPError as exc:
                status = int(exc.code)
                response_headers = {str(k).lower(): str(v) for k, v in exc.headers.items()} if exc.headers else {}
                if status in (301, 302, 303, 307, 308):
                    location = response_headers.get("location")
                    if not location:
                        raise ValueError("science auto redirect")
                    current = _safe_url(urllib.parse.urljoin(current, location), self.policy["domains"], self.resolver)
                    continue
                body = self._read(exc) if status not in (429, 500, 502, 503, 504) else b""
                return Response(status, response_headers, body, current)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise ConnectionError("science auto network") from exc
        raise ValueError("science auto redirect limit")

    @staticmethod
    def _read(response: Any) -> bytes:
        raw = bytearray()
        while len(raw) <= MAX_RESPONSE_BYTES:
            chunk = response.read(min(64 * 1024, MAX_RESPONSE_BYTES + 1 - len(raw)))
            if not chunk:
                break
            raw.extend(chunk)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("science auto response size")
        return bytes(raw)


def _query_url(policy: Mapping[str, Any], species_id: str, cursor: str | None, limit: int) -> str:
    scientific = None
    catalog = _species_catalog().get(species_id, {})
    for name in catalog:
        if name != species_id and " " in name:
            scientific = name
            break
    scientific = scientific or species_id.replace("_", " ")
    sid = policy["sourceId"]
    base = policy["endpoint"]
    if sid == "itis":
        params = {"srchKey": scientific}
    elif sid == "gbif":
        params = {"name": scientific}
    elif sid == "obis":
        params = {"scientificname": scientific, "limit": str(min(limit, 50))}
        if cursor:
            params["offset"] = cursor
    elif sid == "europe_pmc":
        params = {"query": '"' + scientific + '" AND (behavior OR ecology OR cognition OR reproduction)', "format": "json", "pageSize": str(min(limit, 25)), "resultType": "core"}
        if cursor:
            params["cursorMark"] = cursor
    else:
        params = {"q": scientific, "limit": str(min(limit, 25))}
        if cursor:
            params["cursor"] = cursor
    return base + ("&" if "?" in base else "?") + urllib.parse.urlencode(params)


def _record_text(*values: Any) -> str:
    pieces = []
    for value in values:
        if isinstance(value, str) and value.strip():
            pieces.append(value.strip())
    return " ".join(pieces)[:MAX_TEXT]


def _license_from_row(row: Mapping[str, Any], default: str | None = None) -> str | None:
    for key in ("license", "rights", "licenseURI", "licenseUrl", "rightsUri"):
        value = normalise_license(row.get(key))
        if value:
            return value
    return normalise_license(default)


def _source_url(policy: Mapping[str, Any], value: Any) -> str:
    """Keep citations inside the source's declared HTTPS origin."""
    candidate = value if isinstance(value, str) else ""
    try:
        parsed = urllib.parse.urlsplit(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
        domains = tuple(str(item).lower().rstrip(".") for item in policy.get("domains", ()))
        allowed = parsed.scheme == "https" and host and not parsed.username and not parsed.password and parsed.port in (None, 443)
        allowed = bool(allowed and any(host == domain or host.endswith("." + domain) for domain in domains))
        if allowed:
            return urllib.parse.urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))[:512]
    except ValueError:
        pass
    return str(policy["endpoint"])[:512]


def _rows_from_body(source_id: str, body: Any) -> list[Mapping[str, Any]]:
    if isinstance(body, list):
        return [row for row in body if isinstance(row, Mapping)][:MAX_RECORDS_PER_PAGE]
    if not isinstance(body, Mapping):
        return []
    keys = ("records", "results", "data", "items", "occurrences")
    for key in keys:
        value = body.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, Mapping)][:MAX_RECORDS_PER_PAGE]
    if source_id == "itis":
        value = body.get("itisSearchResults") or body.get("searchResults") or body.get("results")
        if isinstance(value, Mapping):
            value = value.get("searchResult") or value.get("results") or []
        if isinstance(value, list):
            return [row for row in value if isinstance(row, Mapping)][:MAX_RECORDS_PER_PAGE]
        return [body]
    if source_id == "gbif":
        return [body]
    if source_id == "europe_pmc":
        values = body.get("resultList", {}).get("result", []) if isinstance(body.get("resultList"), Mapping) else []
        return [row for row in values if isinstance(row, Mapping)][:MAX_RECORDS_PER_PAGE]
    return []


def _normalise_record(policy: Mapping[str, Any], row: Mapping[str, Any], requested_species: list[str]) -> dict[str, Any] | None:
    sid = policy["sourceId"]
    external_id = row.get("recordId") or row.get("id") or row.get("key") or row.get("usageKey") or row.get("tsn") or row.get("pmcid") or row.get("doi")
    external_id = str(external_id) if external_id is not None else _digest(dict(row))[:32]
    species_name = row.get("species") or row.get("scientificName") or row.get("sciName") or row.get("acceptedScientificName") or row.get("canonicalName") or row.get("organismScientificName") or row.get("taxonName")
    if not species_name:
        searchable = _record_text(row.get("title"), row.get("abstractText"), row.get("abstract"), row.get("description")).lower()
        for candidate in requested_species:
            aliases = _species_catalog().get(candidate, {})
            if any(alias and alias in searchable for alias in aliases):
                species_name = candidate
                break
    species_id = _species_id(row.get("speciesId") or species_name, requested_species)
    if species_id is None:
        return None
    if sid == "itis":
        kind = "taxonomy"
        statement = _record_text(row.get("scientificName"), row.get("commonName"), "Taxonomic match recorded by ITIS.")
    elif sid == "gbif":
        kind = "taxonomy" if row.get("rank") or row.get("status") else "distribution"
        statement = _record_text(row.get("scientificName"), row.get("canonicalName"), row.get("rank"), "GBIF record retained for taxonomic cross-check.")
    elif sid == "obis":
        kind = "distribution"
        depth = _safe_number(row.get("depth"), -11000, 11000)
        statement = _record_text(row.get("scientificName"), "Marine occurrence record.", ("Depth " + str(depth) + " m.") if depth is not None else None)
    elif sid == "europe_pmc":
        text = _record_text(row.get("title"), row.get("abstractText"), row.get("abstract"))
        low = text.lower()
        kind = "behavior" if any(word in low for word in ("behavior", "behaviour", "cooperative", "predat", "migrat", "social", "cognit", "learn")) else "education"
        statement = text or "Open-access publication metadata retained for review."
    else:
        kind = str(row.get("kind") or "education") if row.get("kind") in EVIDENCE_KINDS else "education"
        statement = _record_text(row.get("statement"), row.get("title"), row.get("description"))
    license_name = _license_from_row(row, policy.get("defaultLicense"))
    rights_holder = row.get("rightsHolder") or row.get("publisher") or row.get("authorString")
    dataset_id = str(row.get("datasetKey") or row.get("datasetId") or row.get("collectionCode") or sid)
    citation = _record_text(row.get("citation"), row.get("title"), row.get("doi"), row.get("sourceUrl"), policy.get("policyUrl"))
    source_url = _source_url(policy, row.get("sourceUrl") or row.get("url") or policy["endpoint"])
    independent_group = str(row.get("doi") or row.get("datasetKey") or row.get("datasetId") or dataset_id)[:256]
    metadata: dict[str, Any] = {
        "externalId": external_id, "datasetId": dataset_id, "scientificName": str(species_name)[:256] if species_name else None,
        **_standardise_metadata(row, kind=kind, independent_group=independent_group),
    }
    if kind == "behavior":
        semantics = _behaviour_semantics({"statement": statement, "speciesId": species_id, "metadata": metadata})
        if semantics is not None:
            metadata["behaviourSemantics"] = semantics
    confidence = 0.70 if kind in ("taxonomy", "distribution") else (0.62 if kind == "education" else 0.55)
    if sid == "europe_pmc" and row.get("isOpenAccess") in ("Y", "true", True):
        # OA status allows bounded structured extraction; the independent
        # evidence gate still requires more than one study before approval.
        confidence = 0.74
    payload = {"statement": statement[:MAX_TEXT], "metadata": metadata, "citation": citation[:MAX_TEXT], "license": license_name, "rightsHolder": str(rights_holder)[:256] if rights_holder else None}
    raw_digest = _digest({"sourceId": sid, "externalId": external_id, "payload": payload})
    return {
        "recordId": sid + ":" + external_id[:128], "sourceId": sid, "datasetId": dataset_id[:128], "speciesId": species_id,
        "kind": kind, "statement": statement[:MAX_TEXT], "confidence": confidence, "metadata": metadata,
        "license": license_name, "licenseUri": _license_uri(license_name), "rightsHolder": str(rights_holder)[:256] if rights_holder else None,
        "sourceUrl": source_url[:512], "citation": citation[:MAX_TEXT], "rawDigest": raw_digest,
        "distributionAllowed": bool(license_name in LICENSES and policy.get("accessMode") == "cache_redistribute"),
        "independentGroup": metadata["independentGroup"],
    }


def _record_value(record: Mapping[str, Any], key: str, default: Any = None) -> Any:
    """Read a mapping or sqlite Row without widening the record contract."""
    try:
        value = record[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


def _behaviour_semantics(record: Mapping[str, Any]) -> dict[str, Any] | None:
    """Extract a bounded, auditable behaviour context from one evidence row.

    This is intentionally not a generative NLP layer.  It only recognises the
    allow-listed rule terms, checks a short negation window and carries the
    structured source context.  Ambiguous or explicitly contradictory text is
    returned as non-supporting evidence and can never activate a rule.
    """
    statement = str(_record_value(record, "statement", ""))[:MAX_TEXT]
    text = statement.lower()
    metadata = _record_value(record, "metadata", {})
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except (TypeError, ValueError, json.JSONDecodeError):
            metadata = {}
    metadata = metadata if isinstance(metadata, Mapping) else {}
    subject = str(metadata.get("scientificName") or _record_value(record, "species_id", _record_value(record, "speciesId", "")))[:256]
    life_stage = metadata.get("lifeStage")
    life_stage = str(life_stage)[:64] if isinstance(life_stage, (str, int, float)) else None
    context = {key: metadata[key] for key in ("depthMeters", "temperatureC", "salinityPSU", "oxygenMgL") if key in metadata and type(metadata[key]) in (int, float)}
    polarity = "contradict" if metadata.get("evidencePolarity") == "contradict" else "support"
    for words, rule, _parameters in _BEHAVIOR_CHOICES:
        match = next((word for word in words if word in text), None)
        if match is None:
            continue
        position = text.find(match)
        window = text[max(0, position - 64):position]
        negated = bool(_NEGATION_RE.search(window))
        if negated:
            polarity = "contradict"
        return {
            "ruleType": rule,
            "subject": subject,
            "lifeStage": life_stage,
            "context": context,
            "polarity": polarity,
            "negated": negated,
            "evidenceSpanDigest": _digest({"ruleType": rule, "span": text[max(0, position - 24):position + len(match) + 48]}),
        }
    return None


def _behaviour_rule(record: Mapping[str, Any]) -> tuple[str, dict[str, float]] | None:
    semantics = _behaviour_semantics(record)
    if not semantics or semantics["negated"] or semantics["polarity"] != "support":
        return None
    rule = semantics["ruleType"]
    parameters = next(parameters for _words, candidate, parameters in _BEHAVIOR_CHOICES if candidate == rule)
    # Structured life stage can refine the explanatory strength, but remains
    # within the same deterministic [0, 1] parameter envelope.
    if rule == "parental_care" and str(semantics.get("lifeStage") or "").lower() in {"juvenile", "calf", "young"}:
        parameters = {**parameters, "strength": min(1.0, parameters["strength"] + 0.02)}
    return rule, parameters


def _validate_rule(rule_type: str, parameters: Mapping[str, Any], evidence: list[Mapping[str, Any]]) -> dict[str, Any]:
    reasons: list[str] = []
    if rule_type not in RULE_TYPES:
        reasons.append("ruleTypeOutsideAllowlist")
    if not isinstance(parameters, Mapping) or any(type(value) not in (int, float) or not 0.0 <= float(value) <= 1.0 for value in parameters.values()):
        reasons.append("parameterOutOfBounds")
    groups = {str(row.get("independentGroup")) for row in evidence if row.get("independentGroup")}
    confidence = sum(float(row.get("confidence", 0.0)) for row in evidence) / max(1, len(evidence))
    for row in evidence:
        metadata = row.get("metadata") if isinstance(row.get("metadata"), Mapping) else {}
        if metadata.get("evidencePolarity") == "contradict" or row.get("supports") is False:
            reasons.append("evidenceConflict")
        if metadata.get("retracted") is True or metadata.get("researchQuality") == "withdrawn":
            reasons.append("evidenceWithdrawn")
        if metadata.get("childSafe") is not True:
            reasons.append("childSafetyReview")
    if len(groups) < 2:
        reasons.append("evidenceInsufficient")
    if confidence < 0.72:
        reasons.append("confidenceBelowGate")
    simulation = _simulate_rule(rule_type, parameters)
    if simulation["bounded"] is not True:
        reasons.append("simulationOutOfBounds")
    return {"passed": not reasons, "reasons": reasons, "evidenceCount": len(evidence), "independentGroups": len(groups), "confidenceTier": "high" if confidence >= 0.85 else "medium" if confidence >= 0.72 else "low", "simulation": simulation}


def _simulate_rule(rule_type: str, parameters: Mapping[str, Any], *, seed: int = 0, ticks: int = 64) -> dict[str, Any]:
    """Run a tiny deterministic safety simulation without touching ecology state."""
    strength = float(parameters.get("strength", 0.0)) if isinstance(parameters, Mapping) else 0.0
    reach = float(parameters.get("range", 0.0)) if isinstance(parameters, Mapping) else 0.0
    gain = max(0.0, min(1.0, strength)) * (0.5 + 0.5 * max(0.0, min(1.0, reach)))
    x = y = 0.0
    peak = 0.0
    total = 0.0
    for tick in range(max(1, min(int(ticks), 256))):
        phase = (int(seed) + tick) * 0.125
        dx = math.sin(phase) * gain * 0.08
        dy = math.cos(phase * 0.7) * gain * 0.08
        if rule_type in ("seasonal_migration", "dive_profile"):
            dy += gain * 0.04
        x += dx
        y += dy
        distance = math.hypot(x, y)
        peak = max(peak, distance)
        total += math.hypot(dx, dy)
    bounded = math.isfinite(peak) and math.isfinite(total) and peak <= 16.0 and total <= 32.0
    return {"seed": int(seed), "ticks": max(1, min(int(ticks), 256)), "worldWrites": False, "bounded": bounded, "peakDisplacement": round(peak, 6), "totalSteering": round(total, 6), "digest": _digest({"ruleType": rule_type, "strength": strength, "range": reach, "seed": int(seed), "ticks": max(1, min(int(ticks), 256))})}


class ScienceAuto:
    """Persistent scheduler and deterministic science-learning projection."""

    def __init__(self, root: str | Path, clock: Callable[[], float] = time.time, *, opener: Any = None, resolver: Callable[..., Any] = socket.getaddrinfo):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / DB_NAME
        self.lock_path = self.root / "science-auto.lock"
        self.clock = clock
        self.opener = opener
        self.resolver = resolver
        self._ensure()

    def _db(self) -> sqlite3.Connection:
        if self.path.is_symlink() or (self.path.exists() and self.path.stat().st_size > MAX_DB_BYTES):
            raise ValueError("science auto database")
        db = sqlite3.connect(self.path, timeout=2.0)
        from .sqlite_budget import configure
        configure(db)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=2000")
        return db

    def _ensure(self) -> None:
        db = self._db()
        try:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS science_auto_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS science_auto_sources(
                    source_id TEXT PRIMARY KEY,name TEXT NOT NULL,domains TEXT NOT NULL,endpoint TEXT NOT NULL,
                    policy_url TEXT NOT NULL,policy_version TEXT NOT NULL,policy_state TEXT NOT NULL,
                    access_mode TEXT NOT NULL,default_license TEXT,categories TEXT NOT NULL,enabled INTEGER NOT NULL,
                    interval REAL NOT NULL,policy_checked REAL NOT NULL,last_success REAL,last_attempt REAL,
                    next_attempt REAL NOT NULL,accepted INTEGER NOT NULL DEFAULT 0,rejected INTEGER NOT NULL DEFAULT 0,
                    last_error_code TEXT,last_error TEXT,updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS science_auto_cursors(
                    source_id TEXT PRIMARY KEY,query_hash TEXT NOT NULL,cursor TEXT,etag TEXT,last_modified TEXT,
                    last_success REAL,next_attempt REAL NOT NULL,attempts INTEGER NOT NULL,breaker_until REAL NOT NULL,
                    failure_type TEXT,submitted_batch INTEGER NOT NULL,updated_at REAL NOT NULL,
                    FOREIGN KEY(source_id) REFERENCES science_auto_sources(source_id)
                );
                CREATE TABLE IF NOT EXISTS science_auto_rights(
                    rights_id TEXT PRIMARY KEY,record_id TEXT NOT NULL,dataset_id TEXT NOT NULL,rights_holder TEXT,
                    license_uri TEXT,license_version TEXT,scope TEXT NOT NULL,source_url TEXT NOT NULL,
                    evidence_summary TEXT NOT NULL,checked_at REAL NOT NULL,citation TEXT NOT NULL,modification TEXT NOT NULL,
                    distribution_allowed INTEGER NOT NULL,status TEXT NOT NULL,content_digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS science_auto_records(
                    record_id TEXT PRIMARY KEY,source_id TEXT NOT NULL,dataset_id TEXT NOT NULL,species_id TEXT NOT NULL,
                    kind TEXT NOT NULL,statement TEXT NOT NULL,confidence REAL NOT NULL,metadata TEXT NOT NULL,
                    citation TEXT NOT NULL,license TEXT,raw_digest TEXT NOT NULL,rights_id TEXT,record_state TEXT NOT NULL,
                    quarantine_reason TEXT,science_evidence_id TEXT,created_at REAL NOT NULL,updated_at REAL NOT NULL,
                    FOREIGN KEY(source_id) REFERENCES science_auto_sources(source_id),FOREIGN KEY(rights_id) REFERENCES science_auto_rights(rights_id)
                );
                CREATE TABLE IF NOT EXISTS science_auto_taxon(
                    species_id TEXT NOT NULL,source_id TEXT NOT NULL,external_id TEXT NOT NULL,accepted_name TEXT NOT NULL,
                    taxonomy_version TEXT NOT NULL,match_method TEXT NOT NULL,confidence REAL NOT NULL,conflict TEXT,
                    updated_at REAL NOT NULL,PRIMARY KEY(species_id,source_id,external_id)
                );
                CREATE TABLE IF NOT EXISTS science_auto_knowledge(
                    revision_id INTEGER PRIMARY KEY AUTOINCREMENT,content_digest TEXT UNIQUE NOT NULL,source_ids TEXT NOT NULL,
                    evidence_ids TEXT NOT NULL,facts TEXT NOT NULL,state TEXT NOT NULL,created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS science_auto_candidates(
                    candidate_id TEXT PRIMARY KEY,species_id TEXT NOT NULL,rule_type TEXT NOT NULL,parameters TEXT NOT NULL,
                    conditions TEXT NOT NULL,evidence_ids TEXT NOT NULL,baseline_version TEXT NOT NULL,
                    evidence_digest TEXT NOT NULL,validation TEXT NOT NULL,state TEXT NOT NULL,activation_state TEXT NOT NULL,
                    last_good_version TEXT,science_candidate_id TEXT,created_at REAL NOT NULL,updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS science_auto_sync(
                    content_digest TEXT PRIMARY KEY,sequence INTEGER NOT NULL,pack_version TEXT NOT NULL,rights_digest TEXT NOT NULL,
                    state TEXT NOT NULL,source TEXT NOT NULL,last_seen REAL NOT NULL,error_code TEXT
                );
                CREATE INDEX IF NOT EXISTS science_auto_records_species ON science_auto_records(species_id,kind,record_state);
                CREATE INDEX IF NOT EXISTS science_auto_candidates_species ON science_auto_candidates(species_id,state);
                """
            )
            db.execute("INSERT OR IGNORE INTO science_auto_meta(key,value) VALUES('schemaVersion',?)", (str(VERSION),))
            db.execute("INSERT OR IGNORE INTO science_auto_meta(key,value) VALUES('paused','0')")
            db.execute("INSERT OR IGNORE INTO science_auto_meta(key,value) VALUES('lastReason','initial')")
            now = float(self.clock())
            for policy in SOURCE_CATALOG:
                db.execute(
                    """INSERT OR IGNORE INTO science_auto_sources
                    (source_id,name,domains,endpoint,policy_url,policy_version,policy_state,access_mode,default_license,categories,enabled,interval,policy_checked,next_attempt,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        policy["sourceId"], policy["name"], _json(policy["domains"], "domains", 2048), policy["endpoint"], policy["policyUrl"],
                        policy["policyVersion"], policy["policyState"], policy["accessMode"], policy.get("defaultLicense"),
                        _json(policy["categories"], "categories", 2048), 1 if policy["policyState"] == "enabled" else 0,
                        float(policy.get("interval", DEFAULT_INTERVAL)), now, now, now,
                    ),
                )
            db.commit()
        finally:
            db.close()

    @contextmanager
    def locked(self):
        import fcntl
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    @staticmethod
    def _row_policy(row: sqlite3.Row) -> dict[str, Any]:
        value = dict(row)
        value["sourceId"] = value.pop("source_id")
        value["policyUrl"] = value.pop("policy_url")
        value["policyVersion"] = value.pop("policy_version")
        value["policyState"] = value.pop("policy_state")
        value["accessMode"] = value.pop("access_mode")
        value["defaultLicense"] = value.pop("default_license")
        value["lastSuccess"] = value.pop("last_success")
        value["lastAttempt"] = value.pop("last_attempt")
        value["nextAttempt"] = value.pop("next_attempt")
        value["lastErrorCode"] = value.pop("last_error_code")
        value["lastError"] = value.pop("last_error")
        value["policyChecked"] = value.pop("policy_checked")
        value["sourceAccepted"] = value.pop("accepted")
        value["sourceRejected"] = value.pop("rejected")
        value["domains"] = json.loads(value.pop("domains"))
        value["categories"] = json.loads(value.pop("categories"))
        value["enabled"] = bool(value["enabled"])
        return value

    def sources(self) -> dict[str, Any]:
        db = self._db()
        try:
            rows = db.execute("SELECT * FROM science_auto_sources ORDER BY source_id").fetchall()
            cursors = {
                row["source_id"]: row
                for row in db.execute(
                    "SELECT source_id,cursor,etag,last_modified,last_success,next_attempt,attempts,breaker_until,failure_type,submitted_batch FROM science_auto_cursors"
                ).fetchall()
            }
            result = []
            for row in rows:
                value = self._row_policy(row)
                cursor = cursors.get(row["source_id"])
                value["latestCursor"] = cursor["cursor"] if cursor else None
                value["etag"] = cursor["etag"] if cursor else None
                value["lastModified"] = cursor["last_modified"] if cursor else None
                value["cursorLastSuccess"] = cursor["last_success"] if cursor else None
                value["cursorRetryAt"] = cursor["next_attempt"] if cursor else value["nextAttempt"]
                value["attempts"] = int(cursor["attempts"]) if cursor else 0
                value["breakerUntil"] = cursor["breaker_until"] if cursor else 0
                value["failureType"] = cursor["failure_type"] if cursor else None
                value["submittedBatch"] = int(cursor["submitted_batch"]) if cursor else 0
                value["health"] = (
                    "blocked" if value["policyState"] in ("blocked", "withdrawn")
                    else "review_required" if value["policyState"] == "review_required"
                    else "healthy" if value["lastSuccess"] is not None and not value["lastErrorCode"]
                    else "error" if value["lastErrorCode"]
                    else "pending"
                )
                value["licenseAllowlist"] = sorted(LICENSES)
                value["sourceCitation"] = {"name": value["name"], "policyUrl": value["policyUrl"], "policyVersion": value["policyVersion"]}
                result.append(value)
            return {"version": VERSION, "sources": result, "ecologyWrites": False}
        finally:
            db.close()

    def status(self, resource: Mapping[str, Any] | None = None) -> dict[str, Any]:
        db = self._db()
        try:
            now = float(self.clock())
            source_rows = db.execute("SELECT * FROM science_auto_sources").fetchall()
            healthy = sum(1 for row in source_rows if row["last_success"] is not None and row["policy_state"] == "enabled")
            accepted = int(db.execute("SELECT COUNT(*) FROM science_auto_records WHERE record_state='accepted'").fetchone()[0])
            quarantine = int(db.execute("SELECT COUNT(*) FROM science_auto_records WHERE record_state='quarantine'").fetchone()[0])
            knowledge = int(db.execute("SELECT COUNT(*) FROM science_auto_knowledge WHERE state='valid'").fetchone()[0])
            candidates = int(db.execute("SELECT COUNT(*) FROM science_auto_candidates").fetchone()[0])
            approved = int(db.execute("SELECT COUNT(*) FROM science_auto_candidates WHERE state IN ('approved','active')").fetchone()[0])
            active = int(db.execute("SELECT COUNT(*) FROM science_auto_candidates WHERE activation_state='active' AND state='active'").fetchone()[0])
            knowledge_revision = db.execute("SELECT content_digest FROM science_auto_knowledge WHERE state='valid' ORDER BY revision_id DESC LIMIT 1").fetchone()
            pack_sequence = db.execute("SELECT MAX(sequence) FROM science_auto_sync").fetchone()[0]
            row = db.execute("SELECT value FROM science_auto_meta WHERE key='paused'").fetchone()
            paused = bool(row and row[0] == "1")
            reason = db.execute("SELECT value FROM science_auto_meta WHERE key='lastReason'").fetchone()
            due = sum(1 for row in source_rows if row["enabled"] and row["policy_state"] == "enabled" and row["next_attempt"] <= now)
            latest_error = max(source_rows, key=lambda row: row["last_attempt"] or 0) if source_rows else None
            sync_state = "local_only"
            mesh_path = self.root / "mesh-v1.json"
            if mesh_path.exists() and not mesh_path.is_symlink():
                try:
                    from .mesh import Mesh
                    projection = Mesh(self.root).projection()
                    sync_state = projection.get("transport") or projection.get("state") or sync_state
                except (OSError, ValueError):
                    sync_state = "sync_unavailable"
            response = {
                "version": VERSION, "available": True, "defaultOn": True, "paused": paused,
                "configuredSources": len(source_rows), "registeredSources": sum(1 for row in source_rows if row["policy_state"] != "blocked"),
                "healthySources": healthy, "dueSources": due, "lastFetchSuccess": max((row["last_success"] or 0 for row in source_rows), default=0) or None,
                "nextAttempt": min((row["next_attempt"] for row in source_rows if row["enabled"]), default=None),
                "eligibleRecords": accepted, "quarantinedRecords": quarantine, "knowledgeRevisions": knowledge,
                "candidateCount": candidates, "approvedCandidates": approved, "activeCandidates": active,
                "knowledgeRevision": knowledge_revision[0] if knowledge_revision else None,
                "packSequence": int(pack_sequence or 0),
                "syncState": sync_state, "deferReason": None if not paused else "paused", "lastErrorCode": latest_error["last_error_code"] if latest_error else None,
                "lastReason": reason[0] if reason else "initial", "networkFetch": any(row["enabled"] for row in source_rows),
                "ecologyWrites": False,
            }
            if resource:
                level = resource.get("level")
                if type(level) is int and level >= 2:
                    response["deferReason"] = "resourceDeferred"
                elif resource.get("stale") is True:
                    response["deferReason"] = "resourceDeferred"
            return response
        finally:
            db.close()

    def _set_meta(self, db: sqlite3.Connection, key: str, value: str) -> None:
        db.execute("INSERT INTO science_auto_meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def set_paused(self, paused: bool, *, reason: str = "operator") -> dict[str, Any]:
        db = self._db()
        try:
            self._set_meta(db, "paused", "1" if paused else "0")
            self._set_meta(db, "lastReason", "paused" if paused else reason)
            db.commit()
        finally:
            db.close()
        return self.status()

    def set_source_state(self, source_id: str, *, enabled: bool, owner: Any = None) -> dict[str, Any]:
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science auto owner required")
        _id(source_id, "source id")
        db = self._db()
        try:
            row = db.execute("SELECT policy_state FROM science_auto_sources WHERE source_id=?", (source_id,)).fetchone()
            if row is None:
                raise ValueError("science auto source unavailable")
            if row[0] in ("blocked", "withdrawn") and enabled:
                raise ValueError("science auto source policy blocked")
            if row[0] == "review_required" and enabled:
                raise ValueError("science auto source policy review required")
            db.execute("UPDATE science_auto_sources SET enabled=?,policy_state=?,next_attempt=?,last_error_code=NULL,last_error=NULL,updated_at=? WHERE source_id=?", (int(enabled), "enabled" if enabled else "paused", float(self.clock()) if enabled else float(self.clock()) + DEFAULT_INTERVAL, float(self.clock()), source_id))
            self._set_meta(db, "lastReason", "sourceResumed" if enabled else "sourcePaused")
            db.commit()
        finally:
            db.close()
        return self.sources()

    def refresh_source_policy(self, source_id: str, policy_version: str, *, owner: Any = None) -> dict[str, Any]:
        """Refresh a bundled policy proof after its seven-day review window.

        The caller cannot submit an arbitrary URL or license assertion.  The
        version must match the signed-in-code catalogue, keeping expiry
        fail-closed while still making an operator-approved refresh possible.
        """
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science auto owner required")
        _id(source_id, "source id")
        if not isinstance(policy_version, str) or len(policy_version) > 64:
            raise ValueError("science auto policy version")
        policy = next((row for row in SOURCE_CATALOG if row["sourceId"] == source_id), None)
        if policy is None or policy.get("policyState") in ("blocked", "withdrawn"):
            raise ValueError("science auto source policy blocked")
        if policy_version != policy.get("policyVersion"):
            raise ValueError("science auto policy version mismatch")
        now = float(self.clock())
        db = self._db()
        try:
            db.execute(
                "UPDATE science_auto_sources SET policy_version=?,policy_checked=?,policy_state=?,enabled=?,next_attempt=?,last_error_code=NULL,last_error=NULL,updated_at=? WHERE source_id=?",
                (policy_version, now, policy["policyState"], int(policy["policyState"] == "enabled"), now, now, source_id),
            )
            self._set_meta(db, "lastReason", "sourcePolicyRefreshed")
            db.commit()
        finally:
            db.close()
        return next(row for row in self.sources()["sources"] if row["sourceId"] == source_id)

    def withdraw_record(self, record_id: str, reason: str, *, owner: Any = None) -> dict[str, Any]:
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science auto owner required")
        _text(record_id, "record id", 256)
        _text(reason, "withdrawal reason", 512)
        db = self._db()
        try:
            now = float(self.clock())
            row = db.execute("SELECT rights_id FROM science_auto_records WHERE record_id=?", (record_id,)).fetchone()
            if row is None:
                raise ValueError("science auto record unavailable")
            affected: list[str] = []
            for candidate in db.execute("SELECT candidate_id,evidence_ids FROM science_auto_candidates WHERE state IN ('approved','active','pending')").fetchall():
                try:
                    evidence_ids = json.loads(candidate[1])
                except (TypeError, ValueError, json.JSONDecodeError):
                    evidence_ids = []
                if record_id in evidence_ids:
                    affected.append(candidate[0])
            db.execute("UPDATE science_auto_records SET record_state='withdrawn',quarantine_reason=?,updated_at=? WHERE record_id=?", (reason, now, record_id))
            if row[0]:
                db.execute("UPDATE science_auto_rights SET status='withdrawn',distribution_allowed=0 WHERE rights_id=?", (row[0],))
            if affected:
                db.execute("UPDATE science_auto_candidates SET state='withdrawn',activation_state='withdrawn',updated_at=? WHERE candidate_id IN (" + ",".join("?" for _ in affected) + ")", [now, *affected])
                current = self._read_rules()
                active = [item for item in current["active"] if item.get("candidateId") not in set(affected)]
                if len(active) != len(current["active"]):
                    next_rules = {
                        "schemaVersion": 1, "revision": current["revision"] + 1, "active": active,
                        "history": [*current["history"][-3:], {"revision": current["revision"], "active": current["active"]}],
                        "ecologyWrites": False,
                    }
                    atomic_json(self.root / RULE_FILE, next_rules)
            self._knowledge_revision(db, now)
            self._set_meta(db, "lastReason", "recordWithdrawn")
            db.commit()
            return {"version": VERSION, "recordId": record_id, "withdrawn": True, "reason": reason, "ecologyWrites": False}
        finally:
            db.close()

    def _policy(self, db: sqlite3.Connection, source_id: str) -> dict[str, Any]:
        row = db.execute("SELECT * FROM science_auto_sources WHERE source_id=?", (source_id,)).fetchone()
        if row is None:
            raise ValueError("science auto source unavailable")
        return self._row_policy(row)

    def _source_update(self, db: sqlite3.Connection, source_id: str, **values: Any) -> None:
        allowed = {"last_success", "last_attempt", "next_attempt", "accepted", "rejected", "last_error_code", "last_error", "policy_checked", "policy_state", "enabled"}
        if any(key not in allowed for key in values):
            raise ValueError("science auto source update")
        values["updated_at"] = float(self.clock())
        clause = ",".join(key + "=?" for key in values)
        db.execute("UPDATE science_auto_sources SET " + clause + " WHERE source_id=?", [*values.values(), source_id])

    def _backoff(self, attempts: int, retry_after: float | None = None) -> float:
        if retry_after is not None:
            return max(MIN_BACKOFF, min(MAX_BACKOFF, retry_after))
        return min(MAX_BACKOFF, MIN_BACKOFF * (2 ** max(0, min(attempts, 8))))

    def _next_time(self, source_id: str, interval: float, now: float) -> float:
        # Stable per-source jitter prevents a fleet from synchronising while
        # keeping tests and restarts deterministic.
        seed = int(hashlib.sha256((source_id + ":" + str(int(now // 86400))).encode()).hexdigest()[:8], 16)
        jitter = ((seed % 2001) / 1000.0 - 1.0) * JITTER
        return now + max(60.0, interval * (1.0 + jitter))

    def _requested_species(self, species_ids: Iterable[str] | None) -> list[str]:
        if species_ids is None:
            configured = os.getenv("NEONOCEAN_SCIENCE_SPECIES", "orca,blue_whale,green_turtle,phytoplankton")
            species_ids = [item.strip() for item in configured.split(",") if item.strip()]
        result = []
        for value in list(species_ids)[:8]:
            if isinstance(value, str) and SPECIES_RE.fullmatch(value) and value in _species_catalog():
                result.append(value)
        return result or ["orca"] if "orca" in _species_catalog() else list(_species_catalog())[:1]

    def _parse(self, policy: Mapping[str, Any], body: bytes, requested: list[str]) -> list[dict[str, Any]]:
        if len(body) > MAX_RESPONSE_BYTES:
            raise ValueError("science auto response size")
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("science auto response json") from exc
        rows = _rows_from_body(policy["sourceId"], payload)
        records = []
        for row in rows:
            record = _normalise_record(policy, row, requested)
            if record is not None:
                records.append(record)
        return records[:MAX_RECORDS_PER_PAGE]

    @staticmethod
    def _next_cursor(source_id: str, body: bytes, current: str | None, count: int) -> str | None:
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        if source_id == "europe_pmc" and isinstance(payload, Mapping):
            value = payload.get("nextCursorMark")
            return str(value)[:MAX_CURSOR] if value not in (None, "") and str(value) != str(current) else None
        if source_id == "obis" and isinstance(payload, Mapping):
            total = payload.get("total")
            offset = payload.get("offset", int(current or 0) if str(current or "0").isdigit() else 0)
            if type(total) is int and type(offset) is int and offset + count < total:
                return str(offset + count)
        return None

    def _rights(self, record: Mapping[str, Any], now: float) -> tuple[str, dict[str, Any]]:
        license_name = record.get("license") if record.get("license") in LICENSES else None
        reason = None if license_name else "licenseUnknown"
        distribution = bool(record.get("distributionAllowed") and license_name in LICENSES)
        status = "accepted" if license_name else "quarantine"
        if record.get("sourceId") == "noaa" and not license_name:
            reason = "policyBlocked"
            status = "quarantine"
        metadata = record.get("metadata") if isinstance(record.get("metadata"), Mapping) else {}
        if metadata.get("retracted") is True or metadata.get("researchQuality") == "withdrawn":
            reason = "retractionDetected"
            distribution = False
            status = "quarantine"
        proof = {
            "recordId": record["recordId"], "datasetId": record["datasetId"], "rightsHolder": record.get("rightsHolder"),
            "licenseURI": record.get("licenseUri"), "licenseVersion": license_name, "scope": "record",
            "sourceUrl": record["sourceUrl"], "evidenceSummary": "record-level policy and licence value parsed from the official response",
            "checkedAt": now, "citation": record.get("citation", ""), "modification": "bounded structured fact; no source text copied beyond the statement field",
            "distributionAllowed": distribution, "status": status, "contentDigest": record["rawDigest"],
        }
        return reason or "", proof

    def _taxonomy_conflict(self, db: sqlite3.Connection, record: Mapping[str, Any]) -> str | None:
        """Reject an unverified name collision instead of merging taxa."""
        metadata = record.get("metadata") if isinstance(record.get("metadata"), Mapping) else {}
        incoming = _taxon_identity(metadata.get("scientificName"), str(record.get("speciesId", "")))
        if not incoming:
            return None
        external = str(record.get("recordId", ""))[len(str(record.get("sourceId", ""))) + 1:]
        rows = db.execute(
            "SELECT source_id,external_id,accepted_name,conflict FROM science_auto_taxon WHERE species_id=? ORDER BY updated_at DESC LIMIT 128",
            (record["speciesId"],),
        ).fetchall()
        for row in rows:
            if row["source_id"] == record["sourceId"] and row["external_id"] == external:
                continue
            existing = _taxon_identity(row["accepted_name"], str(record["speciesId"]))
            if existing and existing != incoming:
                return ("taxonomyConflict:" + existing + "|" + incoming)[:MAX_ERROR]
        return None

    def _record(self, db: sqlite3.Connection, record: Mapping[str, Any], now: float) -> tuple[bool, str]:
        reason, proof = self._rights(record, now)
        conflict = self._taxonomy_conflict(db, record)
        if conflict and not reason:
            reason = conflict
            proof["status"] = "quarantine"
            proof["distributionAllowed"] = False
        rights_id = _digest(proof)
        db.execute(
            "INSERT OR IGNORE INTO science_auto_rights(rights_id,record_id,dataset_id,rights_holder,license_uri,license_version,scope,source_url,evidence_summary,checked_at,citation,modification,distribution_allowed,status,content_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rights_id, record["recordId"], record["datasetId"], proof["rightsHolder"], proof["licenseURI"], proof["licenseVersion"], proof["scope"], proof["sourceUrl"], proof["evidenceSummary"], proof["checkedAt"], proof["citation"], proof["modification"], int(proof["distributionAllowed"]), proof["status"], proof["contentDigest"]),
        )
        state = "accepted" if not reason else "quarantine"
        db.execute(
            "INSERT INTO science_auto_records(record_id,source_id,dataset_id,species_id,kind,statement,confidence,metadata,citation,license,raw_digest,rights_id,record_state,quarantine_reason,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(record_id) DO UPDATE SET statement=excluded.statement,confidence=excluded.confidence,metadata=excluded.metadata,citation=excluded.citation,license=excluded.license,rights_id=excluded.rights_id,record_state=excluded.record_state,quarantine_reason=excluded.quarantine_reason,updated_at=excluded.updated_at",
            (record["recordId"], record["sourceId"], record["datasetId"], record["speciesId"], record["kind"], record["statement"], float(record["confidence"]), _json(record["metadata"], "metadata"), record["citation"], record.get("license"), record["rawDigest"], rights_id, state, reason or None, now, now),
        )
        external = str(record["recordId"])[len(record["sourceId"]) + 1 :]
        db.execute(
            "INSERT INTO science_auto_taxon(species_id,source_id,external_id,accepted_name,taxonomy_version,match_method,confidence,conflict,updated_at) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(species_id,source_id,external_id) DO UPDATE SET accepted_name=excluded.accepted_name,confidence=excluded.confidence,conflict=excluded.conflict,updated_at=excluded.updated_at",
            (record["speciesId"], record["sourceId"], external[:128], record["metadata"].get("scientificName") or record["speciesId"], "source-response", "bounded-name-match", float(record["confidence"]), conflict, now),
        )
        return state == "accepted", reason

    def _knowledge_revision(self, db: sqlite3.Connection, now: float) -> str | None:
        cursor_row = db.execute("SELECT value FROM science_auto_meta WHERE key='knowledgeCursor'").fetchone()
        cursor = str(cursor_row[0]) if cursor_row and cursor_row[0] else None
        query = "SELECT record_id,source_id,species_id,kind,statement,confidence,metadata,citation,license,raw_digest FROM science_auto_records WHERE record_state='accepted'"
        args: list[Any] = []
        if cursor:
            query += " AND record_id>?"
            args.append(cursor)
        query += " ORDER BY record_id LIMIT 2048"
        rows = db.execute(query, args).fetchall()
        if not rows and cursor:
            # A complete pass starts a new bounded window.  This gives old
            # evidence a chance to be re-evaluated without pinning the first
            # 2048 records forever.
            self._set_meta(db, "knowledgeCursor", "")
            rows = db.execute(query.split(" AND record_id>?", 1)[0] + " ORDER BY record_id LIMIT 2048").fetchall()
        if not rows:
            return None
        facts = [dict(row) for row in rows]
        digest = _digest(facts)
        sources = sorted({row["source_id"] for row in rows})
        evidence_ids = sorted({row["record_id"] for row in rows})
        db.execute("INSERT OR IGNORE INTO science_auto_knowledge(content_digest,source_ids,evidence_ids,facts,state,created_at) VALUES(?,?,?,?,?,?)", (digest, _json(sources, "source ids"), _json(evidence_ids, "evidence ids"), _json(facts, "facts"), "valid", now))
        self._set_meta(db, "knowledgeCursor", str(rows[-1]["record_id"])[:MAX_CURSOR])
        return digest

    def _candidate_rows(self, db: sqlite3.Connection) -> list[sqlite3.Row]:
        cursor_row = db.execute("SELECT value FROM science_auto_meta WHERE key='candidateCursor'").fetchone()
        cursor = str(cursor_row[0]) if cursor_row and cursor_row[0] else None
        query = "SELECT * FROM science_auto_records WHERE record_state='accepted' AND kind='behavior'"
        args: list[Any] = []
        if cursor:
            query += " AND record_id>?"
            args.append(cursor)
        query += " ORDER BY record_id LIMIT 512"
        rows = db.execute(query, args).fetchall()
        if not rows and cursor:
            self._set_meta(db, "candidateCursor", "")
            rows = db.execute("SELECT * FROM science_auto_records WHERE record_state='accepted' AND kind='behavior' ORDER BY record_id LIMIT 512").fetchall()
        if rows:
            self._set_meta(db, "candidateCursor", str(rows[-1]["record_id"])[:MAX_CURSOR])
        return rows

    def _generate_candidates(self, db: sqlite3.Connection, now: float) -> list[str]:
        grouped: dict[tuple[str, str], list[sqlite3.Row]] = {}
        for row in self._candidate_rows(db):
            inferred = _behaviour_rule(row)
            if inferred:
                grouped.setdefault((row["species_id"], inferred[0]), []).append(row)
        generated: list[str] = []
        for (species_id, rule_type), rows in grouped.items():
            if len(rows) > MAX_EVIDENCE_PER_CANDIDATE:
                rows = rows[:MAX_EVIDENCE_PER_CANDIDATE]
            evidence = []
            for row in rows:
                value = dict(row)
                value["metadata"] = json.loads(row["metadata"])
                value["independentGroup"] = value["metadata"].get("independentGroup")
                evidence.append(value)
            evidence_ids = [row["record_id"] for row in rows]
            parameters = _behaviour_rule(rows[0])[1]  # type: ignore[index]
            validation = _validate_rule(rule_type, parameters, evidence)
            digest = _digest({"speciesId": species_id, "ruleType": rule_type, "evidenceIds": evidence_ids, "parameters": parameters})
            existing = db.execute("SELECT candidate_id,state FROM science_auto_candidates WHERE evidence_digest=?", (digest,)).fetchone()
            if existing is not None:
                generated.append(existing[0])
                continue
            if db.execute("SELECT COUNT(*) FROM science_auto_candidates").fetchone()[0] >= MAX_CANDIDATES:
                break
            candidate_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "neonocean:science:auto:" + digest))
            state = "approved" if validation["passed"] else "pending"
            activation = "ready" if validation["passed"] else "not_ready"
            db.execute(
                "INSERT INTO science_auto_candidates(candidate_id,species_id,rule_type,parameters,conditions,evidence_ids,baseline_version,evidence_digest,validation,state,activation_state,last_good_version,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (candidate_id, species_id, rule_type, _json(parameters, "parameters"), _json({}, "conditions"), _json(evidence_ids, "evidence ids"), "2.0.0", digest, _json(validation, "validation"), state, activation, None, now, now),
            )
            generated.append(candidate_id)
        return generated

    def _project_to_science(self, limit: int = 8) -> dict[str, int]:
        """Project accepted records into the existing Science sidecar.

        This is a retryable bridge, not a second ecology owner.  The cursor
        and rights tables remain authoritative for acquisition; Science keeps
        its existing evidence/candidate API for clients and review tooling.
        """
        from .science import Science
        science = Science(self.root)
        db = self._db()
        projected = 0
        candidates = 0
        try:
            rows = db.execute("SELECT * FROM science_auto_records WHERE record_state='accepted' AND science_evidence_id IS NULL ORDER BY created_at LIMIT ?", (max(1, min(limit, 32)),)).fetchall()
            for row in rows:
                metadata = json.loads(row["metadata"])
                metadata.update({"recordId": row["record_id"], "datasetId": row["dataset_id"], "citation": row["citation"], "license": row["license"]})
                source_key = row["source_id"] + "_" + hashlib.sha256((row["source_id"] + ":" + str(row["license"])).encode()).hexdigest()[:8]
                license_name = row["license"] if row["license"] in LICENSES else None
                if license_name is None:
                    continue
                try:
                    status = science.status()
                    source_command = {"op": "science_source_register", "sourceId": source_key[:64], "url": "https://" + next(p["domains"][0] for p in SOURCE_CATALOG if p["sourceId"] == row["source_id"]), "license": license_name, "accessMode": "cache_redistribute" if row["source_id"] in ("obis", "noaa") else "query_only", "version": "science-auto-v1", "requestId": str(uuid.uuid4()), "revision": status["revision"]}
                    science.command(source_command, owner="science-auto")
                    status = science.status()
                    evidence = science.command({"op": "science_evidence_stage", "sourceId": source_key[:64], "speciesId": row["species_id"], "kind": row["kind"], "statement": row["statement"], "confidence": float(row["confidence"]), "metadata": metadata, "requestId": str(uuid.uuid4()), "revision": status["revision"]}, owner="science-auto")
                except (OSError, ValueError, sqlite3.Error, StopIteration):
                    continue
                db.execute("UPDATE science_auto_records SET science_evidence_id=?,updated_at=? WHERE record_id=?", (evidence["evidenceId"], float(self.clock()), row["record_id"]))
                # Science.status() exposes the same auto sidecar.  Commit this
                # tiny projection before the next source/evidence command so a
                # second connection used by status cannot be blocked by our
                # open SQLite write transaction.
                db.commit()
                projected += 1
            db.commit()
            # Stage only bounded, validated candidates.  Automatic approval is
            # still a science-sidecar decision and never a world write.
            candidate_rows = db.execute("SELECT * FROM science_auto_candidates WHERE science_candidate_id IS NULL AND state IN ('pending','approved') ORDER BY created_at LIMIT ?", (max(1, min(limit, 16)),)).fetchall()
            for row in candidate_rows:
                evidence_ids = json.loads(row["evidence_ids"])
                mapped = []
                for evidence_id in evidence_ids:
                    value = db.execute("SELECT science_evidence_id FROM science_auto_records WHERE record_id=?", (evidence_id,)).fetchone()
                    if value and value[0]:
                        mapped.append(value[0])
                if not mapped:
                    continue
                try:
                    status = science.status()
                    staged = science.command({"op": "science_candidate_stage", "candidateId": row["candidate_id"], "speciesId": row["species_id"], "evidenceIds": mapped, "payload": {"ruleType": row["rule_type"], "parameters": json.loads(row["parameters"]), "conditions": json.loads(row["conditions"]), "baselineEngineVersion": row["baseline_version"], "validation": json.loads(row["validation"]), "ecologyWrites": False}, "requestId": str(uuid.uuid4()), "revision": status["revision"]}, owner="science-auto")
                    db.execute("UPDATE science_auto_candidates SET science_candidate_id=?,updated_at=? WHERE candidate_id=?", (staged["candidateId"], float(self.clock()), row["candidate_id"]))
                    db.commit()
                    candidates += 1
                    if row["state"] == "approved":
                        status = science.status()
                        science.command({"op": "science_candidate_review", "candidateId": row["candidate_id"], "decision": "approved", "reason": "automatic bounded gate: independent evidence, fixed-seed validation and allow-listed rule", "requestId": str(uuid.uuid4()), "revision": status["revision"]}, owner="science-auto")
                        # Activation is a versioned science-rule projection,
                        # never a world snapshot write.  The ecology engine
                        # may consume it at its existing safe tick boundary.
                        self._activate_candidate(row["candidate_id"], automatic=True)
                except (OSError, ValueError, sqlite3.Error):
                    continue
            db.commit()
            return {"evidence": projected, "candidates": candidates}
        finally:
            db.close()

    def run_once(self, *, resource: Mapping[str, Any] | None = None, species_ids: Iterable[str] | None = None, max_sources: int = 1, transport: Callable[[Mapping[str, Any], str, Mapping[str, str], str | None, str | None], Response] | None = None) -> dict[str, Any]:
        """Process at most ``max_sources`` due sources and then bridge data.

        The default transport is a real HTTPS fetcher.  Tests can inject a
        deterministic response function; no fake success is recorded unless
        the injected response itself carries a successful payload.
        """
        if os.getenv("NEONOCEAN_SCIENCE_AUTO", "1") == "0":
            return {"version": VERSION, "state": "disabled", "processed": 0, "ecologyWrites": False}
        if resource and (resource.get("stale") is True or (type(resource.get("level")) is int and resource.get("level") >= 2)):
            return {"version": VERSION, "state": "deferred", "processed": 0, "reason": "resourceDeferred", "ecologyWrites": False}
        requested = self._requested_species(species_ids)
        processed = []
        with self.locked():
            db = self._db()
            try:
                paused = db.execute("SELECT value FROM science_auto_meta WHERE key='paused'").fetchone()
                if paused and paused[0] == "1":
                    return {"version": VERSION, "state": "paused", "processed": 0, "ecologyWrites": False}
                now = float(self.clock())
                # Policy evidence has a shorter lifetime than the data cache.
                # Expiry is fail-closed: the source is isolated until a
                # trusted software/configuration update refreshes the record.
                for stale in db.execute("SELECT source_id FROM science_auto_sources WHERE enabled=1 AND policy_checked<?", (now - POLICY_INTERVAL,)).fetchall():
                    self._source_update(db, stale[0], enabled=0, policy_state="review_required", last_error_code="policyReviewDue", last_error="policy evidence review required", next_attempt=now + POLICY_INTERVAL)
                db.commit()
                rows = db.execute("SELECT * FROM science_auto_sources WHERE enabled=1 AND policy_state='enabled' AND next_attempt<=? ORDER BY next_attempt,source_id LIMIT ?", (now, max(1, min(int(max_sources), 2)))).fetchall()
                for source_row in rows:
                    policy = self._row_policy(source_row)
                    source_id = policy["sourceId"]
                    cursor = db.execute("SELECT * FROM science_auto_cursors WHERE source_id=?", (source_id,)).fetchone()
                    cursor_value = cursor["cursor"] if cursor else None
                    query_species = requested[0] if requested else "orca"
                    url = _query_url(policy, query_species, cursor_value, MAX_RECORDS_PER_PAGE)
                    headers: dict[str, str] = {}
                    if cursor and cursor["etag"]:
                        headers["If-None-Match"] = cursor["etag"]
                    if cursor and cursor["last_modified"]:
                        headers["If-Modified-Since"] = cursor["last_modified"]
                    try:
                        if transport is not None:
                            response = transport(policy, url, headers, cursor["etag"] if cursor else None, cursor["last_modified"] if cursor else None)
                        else:
                            response = SafeFetcher(policy, opener=self.opener, resolver=self.resolver).fetch(url, headers=headers, etag=cursor["etag"] if cursor else None, last_modified=cursor["last_modified"] if cursor else None)
                        if not isinstance(response, Response):
                            raise ValueError("science auto transport response")
                        if response.status == 304:
                            next_attempt = self._next_time(source_id, policy["interval"], now)
                            self._source_update(db, source_id, last_attempt=now, next_attempt=next_attempt, last_error_code=None, last_error=None)
                            processed.append({"sourceId": source_id, "status": "not_modified"})
                            continue
                        if response.status in (401, 403):
                            self._source_update(db, source_id, last_attempt=now, next_attempt=now + POLICY_INTERVAL, last_error_code="policyBlocked", last_error="source rejected anonymous access")
                            processed.append({"sourceId": source_id, "status": "blocked", "reason": "policyBlocked"})
                            continue
                        if response.status in (429, 500, 502, 503, 504):
                            retry = None
                            if response.headers:
                                raw_retry = response.headers.get("retry-after")
                                try:
                                    retry = float(raw_retry) if raw_retry is not None else None
                                except (TypeError, ValueError):
                                    retry = None
                                if retry is not None and not 0 <= retry <= MAX_BACKOFF:
                                    retry = None
                            attempts = int(cursor["attempts"] if cursor else 0) + 1
                            delay = self._backoff(attempts, retry)
                            self._source_update(db, source_id, last_attempt=now, next_attempt=now + delay, last_error_code="rateLimited" if response.status == 429 else "sourceUnavailable", last_error="bounded retry")
                            db.execute("INSERT INTO science_auto_cursors(source_id,query_hash,next_attempt,attempts,breaker_until,submitted_batch,updated_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET next_attempt=excluded.next_attempt,attempts=excluded.attempts,breaker_until=excluded.breaker_until,updated_at=excluded.updated_at", (source_id, _digest({"source": source_id, "species": query_species}), now + delay, attempts, now + delay if attempts >= MAX_RETRIES else 0, int(cursor["submitted_batch"] if cursor else 0), now))
                            db.commit()
                            processed.append({"sourceId": source_id, "status": "deferred", "reason": "rateLimited" if response.status == 429 else "sourceUnavailable"})
                            continue
                        if response.status != 200:
                            raise ValueError("source status " + str(response.status))
                        # The request is for one species at a time.  Passing
                        # that one-item scope prevents a paper that omits a
                        # structured taxon field from being silently dropped.
                        records = self._parse(policy, response.body, [query_species])
                        accepted = rejected = 0
                        for record in records:
                            ok, _reason = self._record(db, record, now)
                            accepted += int(ok)
                            rejected += int(not ok)
                        next_cursor = self._next_cursor(source_id, response.body, cursor_value, len(records))
                        digest = _digest({"source": source_id, "species": requested, "cursor": next_cursor or ""})
                        db.execute("INSERT INTO science_auto_cursors(source_id,query_hash,cursor,etag,last_modified,last_success,next_attempt,attempts,breaker_until,failure_type,submitted_batch,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET query_hash=excluded.query_hash,cursor=excluded.cursor,etag=excluded.etag,last_modified=excluded.last_modified,last_success=excluded.last_success,next_attempt=excluded.next_attempt,attempts=0,breaker_until=0,failure_type=NULL,submitted_batch=excluded.submitted_batch,updated_at=excluded.updated_at", (source_id, digest, next_cursor, response.headers.get("etag"), response.headers.get("last-modified"), now, self._next_time(source_id, policy["interval"], now), 0, 0, None, len(records), now))
                        self._source_update(db, source_id, last_success=now, last_attempt=now, next_attempt=self._next_time(source_id, policy["interval"], now), accepted=policy.get("sourceAccepted", 0) + accepted, rejected=policy.get("sourceRejected", 0) + rejected, last_error_code=None, last_error=None)
                        self._knowledge_revision(db, now)
                        self._generate_candidates(db, now)
                        self._set_meta(db, "lastReason", "fetchSuccess")
                        db.commit()
                        processed.append({"sourceId": source_id, "status": "success", "records": len(records), "accepted": accepted, "rejected": rejected})
                    except (ConnectionError, ValueError, OSError, urllib.error.URLError) as exc:
                        attempts = int(cursor["attempts"] if cursor else 0) + 1
                        delay = self._backoff(attempts)
                        next_attempt = now + delay
                        self._source_update(db, source_id, last_attempt=now, next_attempt=next_attempt, last_error_code="sourceUnavailable" if isinstance(exc, (ConnectionError, urllib.error.URLError)) else "parseError", last_error=str(exc)[:MAX_ERROR])
                        db.execute(
                            "INSERT INTO science_auto_cursors(source_id,query_hash,cursor,etag,last_modified,last_success,next_attempt,attempts,breaker_until,failure_type,submitted_batch,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET query_hash=excluded.query_hash,cursor=excluded.cursor,etag=excluded.etag,last_modified=excluded.last_modified,next_attempt=excluded.next_attempt,attempts=excluded.attempts,breaker_until=excluded.breaker_until,failure_type=excluded.failure_type,updated_at=excluded.updated_at",
                            (source_id, _digest({"source": source_id, "species": query_species}), cursor_value, cursor["etag"] if cursor else None, cursor["last_modified"] if cursor else None, cursor["last_success"] if cursor else None, next_attempt, attempts, next_attempt if attempts >= MAX_RETRIES else 0, "network" if isinstance(exc, (ConnectionError, urllib.error.URLError)) else "parse", int(cursor["submitted_batch"] if cursor else 0), now),
                        )
                        db.commit()
                        processed.append({"sourceId": source_id, "status": "error", "reason": "sourceUnavailable" if isinstance(exc, (ConnectionError, urllib.error.URLError)) else "parseError"})
                db.commit()
            finally:
                db.close()
        projection = self._project_to_science()
        sync = self.sync_discovered(limit=1)
        return {"version": VERSION, "state": "complete", "processed": processed, "projection": projection, "sync": sync, "status": self.status(resource), "ecologyWrites": False}

    def knowledge(self, *, species_id: str | None = None, kind: str | None = None, limit: int = 128, cursor: str | None = None) -> dict[str, Any]:
        if species_id is not None:
            _species(species_id)
        if kind is not None and kind not in EVIDENCE_KINDS:
            raise ValueError("science auto knowledge kind")
        if type(limit) is not int or not 1 <= limit <= 256:
            raise ValueError("science auto knowledge limit")
        page_cursor = _decode_page_cursor(cursor, "knowledge cursor")
        db = self._db()
        try:
            clauses = ["record_state='accepted'"]
            args: list[Any] = []
            if species_id:
                clauses.append("species_id=?"); args.append(species_id)
            if kind:
                clauses.append("kind=?"); args.append(kind)
            if page_cursor:
                stamp, identity = page_cursor
                clauses.append("(r.created_at<? OR (r.created_at=? AND r.record_id<?))")
                args.extend((stamp, stamp, identity))
            rows = db.execute(
                "SELECT r.record_id,r.source_id,r.dataset_id,r.species_id,r.kind,r.statement,r.confidence,r.metadata,r.citation,r.license,r.rights_id,r.created_at,p.source_url,p.license_uri,p.checked_at "
                "FROM science_auto_records r LEFT JOIN science_auto_rights p ON p.rights_id=r.rights_id WHERE "
                + " AND ".join(clause if clause.startswith("(") else "r." + clause for clause in clauses)
                + " ORDER BY r.created_at DESC,r.record_id DESC LIMIT ?",
                [*args, limit + 1],
            ).fetchall()
            has_more = len(rows) > limit
            rows = rows[:limit]
            result = []
            for row in rows:
                value = dict(row)
                value["metadata"] = json.loads(value["metadata"])
                value["sourceCitation"] = value.get("source_url")
                value["licenseURI"] = value.get("license_uri")
                value["rightsCheckedAt"] = value.get("checked_at")
                value["updatedAt"] = value.get("created_at")
                result.append(value)
            next_cursor = _encode_page_cursor(rows[-1]["created_at"], rows[-1]["record_id"]) if has_more and rows else None
            return {"version": VERSION, "entries": result, "total": len(result), "nextCursor": next_cursor, "ecologyWrites": False}
        finally:
            db.close()

    def candidates(self, *, species_id: str | None = None, state: str | None = None, limit: int = 128, cursor: str | None = None) -> dict[str, Any]:
        if species_id is not None:
            _species(species_id)
        if state is not None and state not in ("pending", "approved", "active", "rejected", "withdrawn"):
            raise ValueError("science auto candidate state")
        if type(limit) is not int or not 1 <= limit <= 256:
            raise ValueError("science auto candidate limit")
        page_cursor = _decode_page_cursor(cursor, "candidate cursor")
        db = self._db()
        try:
            clauses, args = [], []
            if species_id:
                clauses.append("species_id=?"); args.append(species_id)
            if state:
                clauses.append("state=?"); args.append(state)
            if page_cursor:
                stamp, identity = page_cursor
                clauses.append("(updated_at<? OR (updated_at=? AND candidate_id<?))")
                args.extend((stamp, stamp, identity))
            where = " WHERE " + " AND ".join(clauses) if clauses else ""
            rows = db.execute("SELECT * FROM science_auto_candidates" + where + " ORDER BY updated_at DESC,candidate_id DESC LIMIT ?", [*args, limit + 1]).fetchall()
            has_more = len(rows) > limit
            rows = rows[:limit]
            result = []
            for row in rows:
                value = dict(row)
                value["parameters"] = json.loads(value["parameters"])
                value["conditions"] = json.loads(value["conditions"])
                value["evidenceIds"] = json.loads(value["evidence_ids"])
                value["validation"] = json.loads(value["validation"])
                value["candidateId"] = value["candidate_id"]
                value["speciesId"] = value["species_id"]
                value["ruleType"] = value["rule_type"]
                value["baselineVersion"] = value["baseline_version"]
                value["evidenceDigest"] = value["evidence_digest"]
                value["activationState"] = value["activation_state"]
                value["lastGoodVersion"] = value["last_good_version"]
                value["updatedAt"] = value["updated_at"]
                result.append(value)
            next_cursor = _encode_page_cursor(rows[-1]["updated_at"], rows[-1]["candidate_id"]) if has_more and rows else None
            return {"version": VERSION, "candidates": result, "total": len(result), "nextCursor": next_cursor, "ecologyWrites": False}
        finally:
            db.close()

    def sync_status(self) -> dict[str, Any]:
        """Expose the safe, local half of the MESH science contract."""
        from .mesh import Mesh
        mesh = Mesh(self.root)
        projection = mesh.projection()
        db = self._db()
        try:
            rows = db.execute("SELECT content_digest,sequence,pack_version,rights_digest,state,source,last_seen,error_code FROM science_auto_sync ORDER BY sequence DESC LIMIT 32").fetchall()
            sequence = max((int(row["sequence"]) for row in rows), default=0)
            return {
                "version": VERSION,
                "state": projection.get("state"),
                "transport": projection.get("transport"),
                "relay": projection.get("relay", {"enabled": False, "maxHops": 0, "requiresPinnedTLS": True}),
                "content": [dict(row) for row in rows],
                "packSequence": sequence,
                "publicShare": projection.get("publicShare", False),
                "hardwareDataUpload": False,
                "arbitraryProxy": False,
                "ecologyWrites": False,
            }
        finally:
            db.close()

    def _read_rules(self) -> dict[str, Any]:
        path = self.root / RULE_FILE
        if not path.exists():
            return {"schemaVersion": 1, "revision": 0, "active": [], "history": [], "ecologyWrites": False}
        if path.is_symlink() or path.stat().st_size > MAX_RECORD_BYTES:
            raise ValueError("science auto rules")
        value = strict_json(path.read_bytes())
        if not isinstance(value, dict) or set(value) != {"schemaVersion", "revision", "active", "history", "ecologyWrites"} or value["schemaVersion"] != 1 or value["ecologyWrites"] is not False:
            raise ValueError("science auto rules")
        if type(value["revision"]) is not int or value["revision"] < 0 or not isinstance(value["active"], list) or not isinstance(value["history"], list):
            raise ValueError("science auto rules")
        return value

    def rules(self) -> dict[str, Any]:
        value = self._read_rules()
        return {"version": VERSION, "revision": value["revision"], "active": value["active"], "history": value["history"], "ecologyWrites": False}

    def _activate_candidate(self, candidate_id: str, *, automatic: bool = False, owner: Any = None) -> dict[str, Any]:
        if not automatic and (not isinstance(owner, str) or not owner or len(owner) > 128):
            raise ValueError("science auto owner required")
        _uuid(candidate_id, "candidate id")
        db = self._db()
        try:
            row = db.execute("SELECT * FROM science_auto_candidates WHERE candidate_id=?", (candidate_id,)).fetchone()
            if row is None:
                raise ValueError("science auto candidate unavailable")
            validation = json.loads(row["validation"])
            if row["state"] not in ("approved", "active") or validation.get("passed") is not True:
                raise ValueError("science auto candidate not approved")
            current = self._read_rules()
            if any(item.get("candidateId") == candidate_id for item in current["active"]):
                return {"version": VERSION, "candidateId": candidate_id, "state": "active", "idempotent": True, "ecologyWrites": False}
            history = list(current["history"])[-3:]
            if current["active"]:
                history.append({"revision": current["revision"], "active": current["active"]})
            active = [item for item in current["active"] if item.get("candidateId") != candidate_id]
            active.append({
                "candidateId": row["candidate_id"], "speciesId": row["species_id"], "ruleType": row["rule_type"],
                "parameters": json.loads(row["parameters"]), "conditions": json.loads(row["conditions"]),
                "baselineVersion": row["baseline_version"], "evidenceDigest": row["evidence_digest"],
                "activatedAt": float(self.clock()), "automatic": bool(automatic),
            })
            next_rules = {"schemaVersion": 1, "revision": current["revision"] + 1, "active": active, "history": history, "ecologyWrites": False}
            atomic_json(self.root / RULE_FILE, next_rules)
            db.execute("UPDATE science_auto_candidates SET state='active',activation_state='active',last_good_version=?,updated_at=? WHERE candidate_id=?", (row["evidence_digest"], float(self.clock()), candidate_id))
            db.commit()
            return {"version": VERSION, "candidateId": candidate_id, "state": "active", "ruleRevision": next_rules["revision"], "ecologyWrites": False}
        finally:
            db.close()

    def _rollback_candidate(self, candidate_id: str, *, owner: Any = None) -> dict[str, Any]:
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science auto owner required")
        _uuid(candidate_id, "candidate id")
        db = self._db()
        try:
            current = self._read_rules()
            if not any(item.get("candidateId") == candidate_id for item in current["active"]):
                raise ValueError("science auto candidate not active")
            # Activation stores the preceding active projection in history.
            # Restore that exact projection when it is the immediate parent;
            # otherwise remove only the requested rule and keep unrelated
            # active rules intact.  This makes rollback deterministic even
            # when several species have active rules.
            parent = None
            for item in reversed(current["history"]):
                if isinstance(item, dict) and item.get("revision") == current["revision"] - 1 and isinstance(item.get("active"), list):
                    parent = item["active"]
                    break
            active = parent if parent is not None else [item for item in current["active"] if item.get("candidateId") != candidate_id]
            next_rules = {"schemaVersion": 1, "revision": current["revision"] + 1, "active": active, "history": [*current["history"][-3:], {"revision": current["revision"], "active": current["active"]}], "ecologyWrites": False}
            atomic_json(self.root / RULE_FILE, next_rules)
            db.execute("UPDATE science_auto_candidates SET state='approved',activation_state='ready',updated_at=? WHERE candidate_id=?", (float(self.clock()), candidate_id))
            db.commit()
            return {"version": VERSION, "candidateId": candidate_id, "state": "rolled_back", "ruleRevision": next_rules["revision"], "ecologyWrites": False}
        finally:
            db.close()

    def build_pack(self, destination: str | Path, private_key: str | Path, package_version: str, *, key_id: str = "science-root-v1", base_digest: str | None = None) -> dict[str, Any]:
        """Build a deterministic, rights-audited SciencePack on the trusted Pi.

        The private key is never copied into the aquarium root and ordinary
        peers cannot invoke this method through LAN/BLE commands.  Only records
        with a complete allow-listed rights proof and explicit redistribution
        permission enter the package.
        """
        from .science_pack import create_pack
        destination = Path(destination)
        key = Path(private_key)
        if destination.is_symlink() or not key.is_file() or key.is_symlink():
            raise ValueError("science auto pack path")
        root = self.root.resolve()
        try:
            destination.resolve().relative_to(root)
        except ValueError as exc:
            raise ValueError("science auto pack destination") from exc
        version(package_version)
        if not isinstance(key_id, str) or not 0 < len(key_id) <= 128 or key_id != key_id.strip():
            raise ValueError("science auto pack key id")
        db = self._db()
        try:
            rows = db.execute(
                """SELECT r.*,p.license_uri,p.distribution_allowed,p.rights_id,p.citation,p.source_url
                   FROM science_auto_records r JOIN science_auto_rights p ON p.rights_id=r.rights_id
                   WHERE r.record_state='accepted' AND p.status='accepted' AND p.distribution_allowed=1
                   ORDER BY r.record_id LIMIT 512"""
            ).fetchall()
            entries = []
            rights_rows = []
            for row in rows:
                metadata = json.loads(row["metadata"])
                entries.append({
                    "id": row["record_id"], "speciesId": row["species_id"], "kind": row["kind"],
                    "summary": row["statement"], "sources": [row["source_url"]], "license": row["license"],
                    "approximation": True, "citation": row["citation"], "evidenceIds": [row["record_id"]],
                    "rightsProofId": row["rights_id"], "licenseUri": row["license_uri"], "modified": True,
                    "confidence": float(row["confidence"]), "conditions": metadata,
                })
                rights_rows.append({"rightsId": row["rights_id"], "license": row["license"], "source": row["source_url"], "citation": row["citation"]})
            content_digest = _digest(entries)
            rights_digest = _digest(rights_rows)
            previous = db.execute("SELECT MAX(sequence) FROM science_auto_sync").fetchone()[0]
            sequence = int(previous or 0) + 1
            audit = {
                "sequence": sequence, "baseDigest": base_digest or ("0" * 64), "contentDigest": content_digest,
                "rightsDigest": rights_digest, "keyId": key_id, "revocations": [],
                "compatibility": {"engine": "2.x", "scienceSchema": VERSION},
            }
            result = create_pack(destination, {"schemaVersion": 1, "entries": entries}, package_version, "2.0.0", key, audit=audit)
            digest = result["sha256"]
            now = float(self.clock())
            db.execute("INSERT OR REPLACE INTO science_auto_sync(content_digest,sequence,pack_version,rights_digest,state,source,last_seen,error_code) VALUES(?,?,?,?,?,?,?,NULL)", (digest, sequence, package_version, rights_digest, "published", "trusted-node", now))
            db.commit()
            mesh_stage = self._stage_local_pack(destination, digest, package_version, key)
            return {**result, "sequence": sequence, "contentDigest": content_digest, "rightsDigest": rights_digest, "meshStage": mesh_stage, "ecologyWrites": False}
        finally:
            db.close()

    def _stage_local_pack(self, source: Path, content_hash: str, package_version: str, private_key: Path) -> dict[str, Any]:
        """Advertise a freshly signed pack only after local signature verification."""
        if os.getenv("NEONOCEAN_MESH", "1") == "0":
            return {"state": "disabled", "cached": False, "ecologyWrites": False}
        from .mesh import Mesh
        public = self.root / "science-public.pem"
        temporary: Path | None = None
        try:
            if not public.is_file() or public.is_symlink():
                handle = tempfile.NamedTemporaryFile(prefix="science-public-", suffix=".pem", delete=False)
                handle.close()
                temporary = Path(handle.name)
                generated = subprocess.run(["openssl", "pkey", "-in", str(private_key), "-pubout", "-out", str(temporary)], capture_output=True, timeout=10, check=False)
                if generated.returncode != 0 or not temporary.is_file():
                    return {"state": "not_staged", "reason": "publicKeyUnavailable", "cached": False, "ecologyWrites": False}
                public = temporary
            mesh = Mesh(self.root)
            state = mesh.read()
            staged = mesh.stage_content(source, content_hash, "science", package_version, owner="science-root", expected_revision=state["revision"], request_id=str(uuid.uuid4()), public_key=public)
            return {"state": "cached", "cached": bool(staged.get("cached")), "cachePath": staged.get("cachePath"), "revision": staged.get("revision"), "ecologyWrites": False}
        except (OSError, ValueError, subprocess.SubprocessError):
            return {"state": "not_staged", "reason": "meshUnavailable", "cached": False, "ecologyWrites": False}
        finally:
            if temporary is not None:
                try:
                    temporary.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    pass

    def stage_peer_pack(self, source: str | Path, public_key: str | Path, *, owner: Any, mesh_revision: int, registry_revision: int, request_id: str) -> dict[str, Any]:
        """Verify/cache/install one signed pack received through a trusted path."""
        from .mesh import Mesh
        from .science_pack import SciencePackRegistry, verify_pack
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science auto owner required")
        _uuid(request_id)
        source = Path(source)
        public_key = Path(public_key)
        verified = verify_pack(source, public_key)
        mesh = Mesh(self.root)
        cached = mesh.stage_content(source, verified["sha256"], "science", verified["packageVersion"], owner=owner, expected_revision=mesh_revision, request_id=request_id, public_key=public_key)
        registry = SciencePackRegistry(self.root)
        installed = registry.install(source, public_key, owner=owner, expected_revision=registry_revision)
        db = self._db()
        try:
            audit = verified.get("audit", {})
            db.execute("INSERT OR REPLACE INTO science_auto_sync(content_digest,sequence,pack_version,rights_digest,state,source,last_seen,error_code) VALUES(?,?,?,?,?,?,?,NULL)", (verified["sha256"], int(audit.get("sequence", 0)), verified["packageVersion"], str(audit.get("rightsDigest", "")), "installed", "peer", float(self.clock())))
            db.commit()
        finally:
            db.close()
        return {"version": VERSION, "verified": verified, "cached": cached, "installed": installed, "ecologyWrites": False}

    def _trusted_public_key(self, public_key: str | Path | None = None) -> Path:
        configured = public_key or os.getenv("NEONOCEAN_SCIENCE_PUBLIC_KEY")
        if configured is not None and not isinstance(configured, (str, Path)):
            raise ValueError("science auto public key path")
        path = Path(configured) if configured else self.root / "science-public.pem"
        if path.is_symlink() or not path.is_file():
            raise ValueError("science auto public key unavailable")
        root = self.root.resolve()
        try:
            path.resolve().relative_to(root)
        except ValueError as exc:
            raise ValueError("science auto public key boundary") from exc
        return path

    def sync_peer(self, peer: Mapping[str, Any], *, owner: Any, public_key: str | Path | None = None, content_hash: str | None = None) -> dict[str, Any]:
        """Fetch one discovered signed pack and pass it through local gates."""
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("science auto owner required")
        trusted_key = self._trusted_public_key(public_key)
        from .mesh import Mesh
        from .science_pack import SciencePackRegistry
        from .science_transport import ScienceTransportClient
        client = ScienceTransportClient(peer)
        manifest = client.manifest([content_hash] if content_hash else None)
        entries = [row for row in manifest.get("entries", []) if isinstance(row, Mapping)]
        # Keep discovery state observable without treating a certificate pin
        # learned from multicast discovery as application trust.  The Mesh
        # record remains ``verified=false``; signed-pack and TLS checks are the
        # only gates that can admit content below.
        try:
            from .mesh import Mesh
            peer_id = str(peer.get("nodeId", ""))
            identity = str(peer.get("certificateDigest", ""))
            if peer_id and identity:
                mesh = Mesh(self.root)
                current = mesh.read()
                hashes = sorted({str(row.get("hash")) for row in entries if isinstance(row.get("hash"), str)})
                mesh.command({
                    "op": "mesh_peer_observe",
                    "requestId": str(uuid.uuid4()),
                    "revision": current["revision"],
                    "peerId": peer_id,
                    "identityDigest": identity,
                    "transport": "lan",
                    "capabilities": ["mesh-v1", "science-auto-v1", "science-content-v1", "science-tls-v1"],
                    "contentHashes": hashes[:512],
                    "leaseSeconds": 300,
                }, owner=owner)
        except (OSError, ValueError, TypeError, sqlite3.Error):
            # Observation is a status projection.  A stale revision or an
            # invalid discovery row must never block signed content sync.
            pass
        if content_hash:
            entries = [row for row in entries if row.get("hash") == content_hash]
        if not entries:
            return {"version": VERSION, "state": "noContent", "peer": {"address": peer.get("address"), "port": peer.get("port"), "nodeId": peer.get("nodeId")}, "ecologyWrites": False}
        entry = max(entries, key=lambda row: (int(row.get("sequence", 0)), str(row.get("hash", ""))))
        digest = str(entry["hash"])
        destination = self.root / (".science-peer-" + uuid.uuid4().hex + ".sciencepack")
        try:
            downloaded = client.download(digest, destination)
            mesh = Mesh(self.root)
            registry = SciencePackRegistry(self.root)
            staged = self.stage_peer_pack(destination, trusted_key, owner=owner, mesh_revision=mesh.read()["revision"], registry_revision=registry.status()["revision"], request_id=str(uuid.uuid4()))
            return {"version": VERSION, "state": "installed", "peer": {"address": peer.get("address"), "port": peer.get("port"), "nodeId": peer.get("nodeId")}, "download": downloaded, "staged": staged, "ecologyWrites": False}
        finally:
            try:
                destination.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                pass

    def sync_discovered(self, *, limit: int = 1) -> dict[str, Any]:
        """Best-effort LAN sync, rate-limited and disabled without a trusted key."""
        if os.getenv("NEONOCEAN_SCIENCE_SYNC", "1") == "0":
            return {"version": VERSION, "state": "disabled", "attempted": 0, "ecologyWrites": False}
        if type(limit) is not int or not 1 <= limit <= 4:
            raise ValueError("science auto sync limit")
        try:
            self._trusted_public_key()
        except ValueError:
            return {"version": VERSION, "state": "deferred", "reason": "publicKeyUnavailable", "attempted": 0, "ecologyWrites": False}
        now = float(self.clock())
        with self.locked():
            db = self._db()
            try:
                marker = db.execute("SELECT value FROM science_auto_meta WHERE key='lastPeerSync'").fetchone()
                if marker and now - float(marker[0]) < 300.0:
                    return {"version": VERSION, "state": "deferred", "reason": "syncInterval", "attempted": 0, "ecologyWrites": False}
                db.execute("INSERT INTO science_auto_meta(key,value) VALUES('lastPeerSync',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(now),))
                db.commit()
            finally:
                db.close()
        try:
            from .science_transport import ScienceTransportError, discover
            from .mesh import Mesh
        except ImportError:
            return {"version": VERSION, "state": "deferred", "reason": "transportUnavailable", "attempted": 0, "ecologyWrites": False}
        try:
            local_node = Mesh(self.root).read()["nodeId"]
            peers = [peer for peer in discover() if peer.get("nodeId") != local_node][:limit]
        except (OSError, ValueError, ScienceTransportError):
            peers = []
        attempted = 0
        errors = []
        for peer in peers:
            attempted += 1
            try:
                return self.sync_peer(peer, owner="science-auto")
            except (OSError, ValueError, sqlite3.Error) as exc:
                errors.append(type(exc).__name__)
        return {"version": VERSION, "state": "noPeer" if not peers else "deferred", "attempted": attempted, "errors": errors[:4], "ecologyWrites": False}

    def command(self, command: Mapping[str, Any], owner: Any = None) -> dict[str, Any]:
        if not isinstance(command, Mapping):
            raise ValueError("science auto command")
        op = command.get("op")
        if op == "science_auto_status":
            if set(command) != {"op"}:
                raise ValueError("science auto status fields")
            return self.status()
        if op == "science_auto_sources":
            if set(command) != {"op"}:
                raise ValueError("science auto source fields")
            return self.sources()
        if op == "science_auto_knowledge":
            allowed = {"op", "speciesId", "kind", "limit", "cursor"}
            if not set(command) <= allowed:
                raise ValueError("science auto knowledge fields")
            return self.knowledge(species_id=command.get("speciesId"), kind=command.get("kind"), limit=command.get("limit", 128), cursor=command.get("cursor"))
        if op == "science_auto_candidates":
            allowed = {"op", "speciesId", "state", "limit", "cursor"}
            if not set(command) <= allowed:
                raise ValueError("science auto candidate fields")
            return self.candidates(species_id=command.get("speciesId"), state=command.get("state"), limit=command.get("limit", 128), cursor=command.get("cursor"))
        if op == "science_auto_rules":
            if set(command) != {"op"}:
                raise ValueError("science auto rules fields")
            return self.rules()
        if op == "science_auto_sync":
            if set(command) != {"op"}:
                raise ValueError("science auto sync fields")
            return self.sync_status()
        if op == "science_auto_sync_peer":
            if not isinstance(owner, str) or not owner or len(owner) > 128:
                raise ValueError("science auto owner required")
            allowed = {"op", "peer", "contentHash", "publicKey"}
            if not set(command) <= allowed or not isinstance(command.get("peer"), Mapping):
                raise ValueError("science auto peer sync fields")
            return self.sync_peer(command["peer"], owner=owner, public_key=command.get("publicKey"), content_hash=command.get("contentHash"))
        if op == "science_auto_sync_discover":
            if not isinstance(owner, str) or not owner or len(owner) > 128 or set(command) != {"op"}:
                raise ValueError("science auto discovery fields")
            return self.sync_discovered(limit=4)
        if op in ("science_auto_pause", "science_auto_resume"):
            if not isinstance(owner, str) or not owner or len(owner) > 128:
                raise ValueError("science auto owner required")
            if set(command) != {"op"}:
                raise ValueError("science auto pause fields")
            return self.set_paused(op == "science_auto_pause", reason="owner")
        if op in ("science_auto_source_pause", "science_auto_source_resume"):
            if set(command) != {"op", "sourceId"}:
                raise ValueError("science auto source state fields")
            return self.set_source_state(command["sourceId"], enabled=op.endswith("resume"), owner=owner)
        if op == "science_auto_source_policy_refresh":
            if set(command) != {"op", "sourceId", "policyVersion"}:
                raise ValueError("science auto source policy fields")
            return self.refresh_source_policy(command["sourceId"], command["policyVersion"], owner=owner)
        if op == "science_auto_record_withdraw":
            if set(command) != {"op", "recordId", "reason"}:
                raise ValueError("science auto record withdrawal fields")
            return self.withdraw_record(command["recordId"], command["reason"], owner=owner)
        if op == "science_auto_candidate_activate":
            if set(command) != {"op", "candidateId"}:
                raise ValueError("science auto candidate activation fields")
            return self._activate_candidate(command["candidateId"], owner=owner)
        if op == "science_auto_candidate_rollback":
            if set(command) != {"op", "candidateId"}:
                raise ValueError("science auto candidate rollback fields")
            return self._rollback_candidate(command["candidateId"], owner=owner)
        if op == "science_auto_run":
            if not isinstance(owner, str) or not owner or len(owner) > 128:
                raise ValueError("science auto owner required")
            if set(command) - {"op", "speciesIds", "maxSources"}:
                raise ValueError("science auto run fields")
            return self.run_once(species_ids=command.get("speciesIds"), max_sources=command.get("maxSources", 1))
        raise ValueError("science auto operation")

