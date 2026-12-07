"""Bounded TLS transport for signed SciencePack content.

Discovery is deliberately untrusted.  A discovered peer can only expose a
manifest and byte ranges for content already advertised by ``Mesh``.  The
client pins the advertised certificate fingerprint, verifies the archive
digest while downloading, and hands the completed file to the existing
SciencePack signature/sequence gates.  No world state, hardware metadata,
arbitrary URL, path or proxy operation is exposed.
"""

from __future__ import annotations

import hashlib
import http.client
import http.server
import ipaddress
import json
import os
import secrets
import select
import shlex
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Mapping

from .mesh import Mesh
from .neonpack import canonical, strict_json

SERVICE = "_neonscience._tcp"
SCHEMA_VERSION = 1
MAX_REQUEST = 16 * 1024
MAX_REPLY = 96 * 1024
MAX_CHUNK = 64 * 1024
MAX_PACK = 512 * 1024
MAX_MANIFEST = 64
MAX_PEERS = 16
RATE_WINDOW = 60.0
RATE_LIMIT = 120


class ScienceTransportError(ValueError):
    pass


def _hex(value: Any, label: str, length: int = 64) -> str:
    if not isinstance(value, str) or len(value) != length or any(ch not in "0123456789abcdef" for ch in value.lower()):
        raise ScienceTransportError(label)
    return value.lower()


def _private_ipv4(value: Any, *, allow_loopback: bool = False) -> str:
    try:
        ip = ipaddress.IPv4Address(value)
    except (ValueError, TypeError) as exc:
        raise ScienceTransportError("science transport address") from exc
    if ip.is_loopback and allow_loopback:
        return str(ip)
    private = any(ip in ipaddress.IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    if not private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        raise ScienceTransportError("science transport non-lan")
    return str(ip)


def _port(value: Any) -> int:
    if type(value) is not int or not 1 <= value <= 65535:
        raise ScienceTransportError("science transport port")
    return value


def _token(value: Any) -> str:
    return _hex(value, "science transport token", 64)


def _cert_digest(path: Path) -> str:
    try:
        der = ssl.PEM_cert_to_DER_cert(path.read_text(encoding="ascii"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise ScienceTransportError("science transport certificate") from exc
    der_bytes = bytes.fromhex(der) if isinstance(der, str) else bytes(der)
    return hashlib.sha256(der_bytes).hexdigest()


def _read_body(handler: http.server.BaseHTTPRequestHandler) -> dict[str, Any]:
    length = handler.headers.get("Content-Length")
    if length is None or handler.headers.get("Transfer-Encoding"):
        raise ScienceTransportError("science transport length")
    try:
        size = int(length)
    except (TypeError, ValueError) as exc:
        raise ScienceTransportError("science transport length") from exc
    if not 0 <= size <= MAX_REQUEST:
        raise ScienceTransportError("science transport request size")
    raw = handler.rfile.read(size)
    if len(raw) != size:
        raise ScienceTransportError("science transport short request")
    try:
        value = strict_json(raw) if raw else {}
        json.dumps(value, allow_nan=False)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise ScienceTransportError("science transport json") from exc
    if not isinstance(value, dict):
        raise ScienceTransportError("science transport envelope")
    return value


class _BoundedHTTP(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.slots = threading.BoundedSemaphore(4)
        super().__init__(*args, **kwargs)

    def process_request(self, request: Any, address: Any) -> None:
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, address: Any) -> None:
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def get_request(self) -> tuple[Any, Any]:
        sock, address = super().get_request()
        sock.settimeout(5)
        return sock, address

    def handle_error(self, request: Any, client_address: Any) -> None:
        # A client that rejects a pinned certificate can close immediately
        # after the TLS handshake.  Treat that expected teardown as a bounded
        # transport failure instead of logging a traceback from the worker.
        error = sys.exc_info()[1]
        if isinstance(error, (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError)):
            return
        super().handle_error(request, client_address)


class ScienceTransportServer:
    """Serve only signed science content from the local Mesh cache."""

    def __init__(self, root: str | Path, *, bind_host: str = "0.0.0.0", port: int = 0, advertise: bool = True, allow_loopback: bool = False):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.mesh = Mesh(self.root)
        self.allow_loopback = allow_loopback
        self.token = secrets.token_hex(32)
        self._rate_lock = threading.Lock()
        self._rate: dict[str, list[float]] = {}
        self._publisher: subprocess.Popen[bytes] | None = None
        self._publisher_lock = threading.Lock()
        self._advertised_mode: str | None = None
        self._advertise_requested = bool(advertise)
        self._closed = False
        self.cert_dir = self.root / "science-transport"
        self.cert_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.cert_path = self.cert_dir / "cert.pem"
        self.key_path = self.cert_dir / "key.pem"
        self._ensure_certificate()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.cert_path, self.key_path)
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args: Any) -> None:
                return

            def _authorized(self) -> None:
                remote = _private_ipv4(self.client_address[0], allow_loopback=owner.allow_loopback)
                authorization = self.headers.get("Authorization", "")
                if authorization != "Bearer " + owner.token:
                    raise PermissionError("science transport authorization")
                if not owner._rate_ok(remote):
                    raise ScienceTransportError("science transport rate")

            def _json(self, status: int, value: Mapping[str, Any]) -> None:
                body = canonical(dict(value))
                if len(body) > MAX_REPLY:
                    raise ScienceTransportError("science transport reply size")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def _error(self, status: int, code: str) -> None:
                try:
                    self._json(status, {"version": SCHEMA_VERSION, "error": code, "ecologyWrites": False})
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def do_POST(self) -> None:  # noqa: N802 - stdlib callback name
                try:
                    if self.path not in ("/v1/science/manifest", "/v1/science/chunk"):
                        self._error(404, "science_transport_endpoint")
                        return
                    if not owner.serving_enabled():
                        self._error(503, "science_transport_offline")
                        return
                    self._authorized()
                    body = _read_body(self)
                    if self.path.endswith("/manifest"):
                        if set(body) not in (set(), {"hashes"}):
                            raise ScienceTransportError("science transport manifest fields")
                        hashes = body.get("hashes", [])
                        if not isinstance(hashes, list) or len(hashes) > MAX_MANIFEST:
                            raise ScienceTransportError("science transport manifest hashes")
                        self._json(200, owner.manifest(hashes))
                        return
                    if set(body) != {"hash", "offset", "length"}:
                        raise ScienceTransportError("science transport chunk fields")
                    content_hash = _hex(body["hash"], "science transport content hash")
                    if type(body["offset"]) is not int or type(body["length"]) is not int:
                        raise ScienceTransportError("science transport chunk range")
                    payload, total = owner.chunk(content_hash, body["offset"], body["length"])
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("X-NeonOcean-Content-Hash", content_hash)
                    self.send_header("X-NeonOcean-Content-Bytes", str(total))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(payload)
                except PermissionError:
                    self._error(403, "science_transport_authorization")
                except ScienceTransportError as exc:
                    code = str(exc)[:96] or "science_transport_request"
                    self._error(429 if "rate" in code else 400, code)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
                except Exception:
                    self._error(503, "science_transport_unavailable")

        server = _BoundedHTTP((bind_host, _port(port) if port else 0), Handler)
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        self.server = server
        self.port = int(server.server_port)
        self.certificateDigest = _cert_digest(self.cert_path)
        self.thread = threading.Thread(target=server.serve_forever, name="neonocean-science-transport", daemon=True)
        self.thread.start()
        if advertise:
            self._publish()

    def _ensure_certificate(self) -> None:
        if self.cert_path.is_file() and self.key_path.is_file() and not self.cert_path.is_symlink() and not self.key_path.is_symlink():
            self.key_path.chmod(0o600)
            return
        if shutil.which("openssl") is None:
            raise ScienceTransportError("science transport openssl unavailable")
        result = subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-keyout", str(self.key_path), "-out", str(self.cert_path), "-days", "2", "-subj", "/CN=NeonOcean-Science"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
        if result.returncode != 0 or not self.cert_path.is_file() or not self.key_path.is_file():
            raise ScienceTransportError("science transport certificate generation")
        self.key_path.chmod(0o600)

    def _mesh_mode(self) -> str | None:
        try:
            if not self.mesh.enabled:
                return None
            mode = self.mesh.read().get("mode")
            return mode if mode != "offline" else None
        except (OSError, ValueError, TypeError):
            return None

    def _retire_publisher(self) -> None:
        with self._publisher_lock:
            publisher = self._publisher
            self._publisher = None
            self._advertised_mode = None
            if publisher is None:
                return
            try:
                publisher.terminate()
                publisher.wait(timeout=1)
            except (OSError, subprocess.SubprocessError):
                try:
                    publisher.kill()
                except OSError:
                    pass

    def _publish(self) -> None:
        mode = self._mesh_mode()
        if mode is None or shutil.which("avahi-publish-service") is None:
            self._retire_publisher()
            return
        with self._publisher_lock:
            if self._publisher is not None and self._publisher.poll() is None and self._advertised_mode == mode:
                return
            old = self._publisher
            self._publisher = None
            self._advertised_mode = None
            if old is not None:
                try:
                    old.terminate()
                    old.wait(timeout=1)
                except (OSError, subprocess.SubprocessError):
                    try:
                        old.kill()
                    except OSError:
                        pass
            try:
                node = self.mesh.read()["nodeId"]
                self._publisher = subprocess.Popen(
                    ["avahi-publish-service", "NeonScience-" + node[:12], SERVICE, str(self.port), "v=1", "node=" + node, "fp=" + self.certificateDigest, "token=" + self.token],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self._advertised_mode = mode
            except (OSError, ValueError, subprocess.SubprocessError):
                self._publisher = None
                self._advertised_mode = None

    def serving_enabled(self) -> bool:
        """Reflect the live MESH mode on every request, not just startup.

        Switching the aquarium to offline mode therefore retires content
        service immediately even when the transport thread is still draining
        an existing socket.  The ecology store remains entirely local.
        """
        mode = self._mesh_mode()
        if mode is None:
            # Retire mDNS as well as the HTTP content gate. Otherwise an
            # offline node remains discoverable until the process exits.
            self._retire_publisher()
            return False
        if not self._closed and self._advertise_requested:
            self._publish()
        return True

    def _rate_ok(self, address: str) -> bool:
        now = time.monotonic()
        with self._rate_lock:
            values = [stamp for stamp in self._rate.get(address, []) if now - stamp <= RATE_WINDOW]
            if len(values) >= RATE_LIMIT:
                self._rate[address] = values
                return False
            values.append(now)
            self._rate[address] = values
            if len(self._rate) > MAX_PEERS:
                self._rate.pop(next(iter(self._rate)))
            return True

    def _entry(self, content_hash: str) -> dict[str, Any] | None:
        try:
            self.mesh._ensure_cache_root(create=False)
            state = self.mesh.read()
            row = state["content"].get(content_hash)
            if not isinstance(row, dict) or row.get("packType") != "science" or row.get("signed") is not True:
                return None
            if not self.mesh._cache_matches(content_hash):  # bounded local digest verification
                return None
            # Serving a manifest/chunk is a real cache access.  Failure to
            # update the best-effort timestamp must not turn valid signed
            # content into an unavailable response.
            self.mesh.touch_cached(content_hash)
            path = self.mesh.cache_root / content_hash
            size = path.stat().st_size
            if not 0 < size <= MAX_PACK:
                return None
            return {"hash": content_hash, "bytes": size, "version": row["version"], "packType": "science", "signed": True}
        except (OSError, ValueError):
            return None

    def _sequence(self, content_hash: str) -> int:
        path = self.root / "science-auto.sqlite3"
        if not path.is_file() or path.is_symlink():
            return 0
        try:
            db = sqlite3.connect(path, timeout=1.0)
            try:
                row = db.execute("SELECT sequence FROM science_auto_sync WHERE content_digest=? ORDER BY sequence DESC LIMIT 1", (content_hash,)).fetchone()
                return int(row[0]) if row else 0
            finally:
                db.close()
        except (OSError, sqlite3.Error, ValueError, TypeError):
            return 0

    def manifest(self, hashes: list[Any]) -> dict[str, Any]:
        if not self.serving_enabled():
            raise ScienceTransportError("science transport offline")
        if not isinstance(hashes, list) or len(hashes) > MAX_MANIFEST:
            raise ScienceTransportError("science transport manifest hashes")
        requested = [_hex(value, "science transport content hash") for value in hashes]
        state = self.mesh.read()
        available = list(requested) if requested else sorted(state["content"])
        entries = []
        for content_hash in available[:MAX_MANIFEST]:
            entry = self._entry(content_hash)
            if entry is not None:
                entry["sequence"] = self._sequence(content_hash)
                entries.append(entry)
        entries.sort(key=lambda item: (int(item["sequence"]), item["hash"]), reverse=True)
        return {"version": SCHEMA_VERSION, "nodeId": state["nodeId"], "entries": entries, "maxChunk": MAX_CHUNK, "ecologyWrites": False}

    def chunk(self, content_hash: str, offset: int, length: int) -> tuple[bytes, int]:
        if not self.serving_enabled():
            raise ScienceTransportError("science transport offline")
        if type(offset) is not int or type(length) is not int or offset < 0 or not 0 < length <= MAX_CHUNK:
            raise ScienceTransportError("science transport chunk range")
        entry = self._entry(content_hash)
        if entry is None:
            raise ScienceTransportError("science transport content unavailable")
        total = int(entry["bytes"])
        if offset >= total or offset + length > total:
            raise ScienceTransportError("science transport chunk range")
        path = self.mesh.cache_root / content_hash
        with path.open("rb") as stream:
            stream.seek(offset)
            payload = stream.read(length)
        if len(payload) != length:
            raise ScienceTransportError("science transport short content")
        return payload, total

    def peer(self) -> dict[str, Any]:
        node_id = None
        try:
            node_id = self.mesh.read().get("nodeId")
        except (OSError, ValueError, TypeError):
            pass
        return {"version": SCHEMA_VERSION, "service": SERVICE, "address": self.server.server_address[0], "port": self.port, "nodeId": node_id, "certificateDigest": self.certificateDigest, "token": self.token, "ecologyWrites": False}

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._retire_publisher()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def _parse_txt(value: str) -> dict[str, str]:
    try:
        items = shlex.split(value)
    except ValueError as exc:
        raise ScienceTransportError("science transport discovery txt") from exc
    result = {}
    for item in items:
        if "=" not in item:
            continue
        key, val = item.split("=", 1)
        if key in ("v", "node", "fp", "token") and len(val) <= 256:
            result[key] = val
    if result.get("v") != "1":
        raise ScienceTransportError("science transport discovery version")
    _hex(result.get("fp"), "science transport discovery fingerprint")
    _token(result.get("token"))
    return result


def discover(timeout: float = 3.0) -> list[dict[str, Any]]:
    """Discover candidates only; discovery never marks a peer trusted."""
    if shutil.which("avahi-browse") is None:
        return []
    if not 0.1 <= float(timeout) <= 10.0:
        raise ScienceTransportError("science transport discovery timeout")
    process = subprocess.Popen(["avahi-browse", "-rpt", SERVICE], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    output = bytearray()
    try:
        deadline = time.monotonic() + float(timeout)
        while time.monotonic() < deadline:
            if process.stdout is None:
                break
            ready, _, _ = select.select([process.stdout], [], [], max(0.0, deadline - time.monotonic()))
            if not ready:
                break
            chunk = os.read(process.stdout.fileno(), 4096)
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > 128 * 1024:
                break
    finally:
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        if process.stdout is not None:
            process.stdout.close()
    rows: dict[tuple[str, int], dict[str, Any]] = {}
    for line in bytes(output).decode("utf-8", "replace").splitlines():
        fields = line.split(";", 9)
        if len(fields) != 10 or fields[0] != "=" or fields[2] != "IPv4" or fields[4] != SERVICE or fields[5] != "local":
            continue
        try:
            address = _private_ipv4(fields[7])
            port = _port(int(fields[8]))
            txt = _parse_txt(fields[9])
        except (ScienceTransportError, ValueError):
            continue
        row = {"address": address, "port": port, "nodeId": txt.get("node"), "certificateDigest": txt["fp"], "token": txt["token"], "service": SERVICE}
        rows[(address, port)] = row
        if len(rows) >= MAX_PEERS:
            break
    return [rows[key] for key in sorted(rows)]


class ScienceTransportClient:
    def __init__(self, peer: Mapping[str, Any], *, timeout: float = 5.0, allow_loopback: bool = False):
        if not isinstance(peer, Mapping):
            raise ScienceTransportError("science transport peer")
        self.address = _private_ipv4(peer.get("address"), allow_loopback=allow_loopback)
        self.port = _port(peer.get("port"))
        self.token = _token(peer.get("token"))
        self.certificateDigest = _hex(peer.get("certificateDigest"), "science transport fingerprint")
        self.timeout = max(1.0, min(float(timeout), 15.0))

    def _connection(self) -> http.client.HTTPSConnection:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        connection = http.client.HTTPSConnection(self.address, self.port, context=context, timeout=self.timeout)
        connection.connect()
        certificate = connection.sock.getpeercert(binary_form=True) if connection.sock is not None else b""
        if hashlib.sha256(certificate).hexdigest() != self.certificateDigest:
            connection.close()
            raise ScienceTransportError("science transport certificate mismatch")
        return connection

    def _post_json(self, path: str, value: Mapping[str, Any]) -> dict[str, Any]:
        connection = self._connection()
        try:
            body = canonical(dict(value))
            connection.request("POST", path, body=body, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json", "Content-Length": str(len(body))})
            response = connection.getresponse()
            raw = response.read(MAX_REPLY + 1)
            if response.status != 200 or len(raw) > MAX_REPLY:
                raise ScienceTransportError("science transport response")
            parsed = strict_json(raw)
            if not isinstance(parsed, dict) or parsed.get("ecologyWrites") is not False:
                raise ScienceTransportError("science transport response schema")
            return parsed
        finally:
            connection.close()

    def manifest(self, hashes: list[str] | None = None) -> dict[str, Any]:
        values = list(hashes or [])
        if len(values) > MAX_MANIFEST:
            raise ScienceTransportError("science transport manifest hashes")
        return self._post_json("/v1/science/manifest", {"hashes": values})

    def download(self, content_hash: str, destination: str | Path) -> dict[str, Any]:
        content_hash = _hex(content_hash, "science transport content hash")
        manifest = self.manifest([content_hash])
        entry = next((row for row in manifest.get("entries", []) if isinstance(row, dict) and row.get("hash") == content_hash), None)
        if entry is None or type(entry.get("bytes")) is not int or not 0 < entry["bytes"] <= MAX_PACK:
            raise ScienceTransportError("science transport content unavailable")
        total = int(entry["bytes"])
        destination = Path(destination)
        if destination.is_symlink() or destination.exists() and not destination.is_file():
            raise ScienceTransportError("science transport destination")
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        pending = destination.with_name(destination.name + ".pending")
        if pending.is_symlink() or pending.exists() and not pending.is_file():
            raise ScienceTransportError("science transport pending destination")
        offset = pending.stat().st_size if pending.exists() else 0
        if offset > total:
            pending.unlink()
            offset = 0
        with pending.open("ab") as output:
            while offset < total:
                length = min(MAX_CHUNK, total - offset)
                connection = self._connection()
                try:
                    payload = canonical({"hash": content_hash, "offset": offset, "length": length})
                    connection.request("POST", "/v1/science/chunk", body=payload, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json", "Content-Length": str(len(payload))})
                    response = connection.getresponse()
                    chunk = response.read(MAX_CHUNK + 1)
                    if response.status != 200 or len(chunk) != length or len(chunk) > MAX_CHUNK or response.getheader("X-NeonOcean-Content-Hash") != content_hash or response.getheader("X-NeonOcean-Content-Bytes") != str(total):
                        raise ScienceTransportError("science transport chunk response")
                finally:
                    connection.close()
                output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
                offset += len(chunk)
        digest = hashlib.sha256()
        with pending.open("rb") as source:
            while block := source.read(1024 * 1024):
                digest.update(block)
        if digest.hexdigest() != content_hash:
            # A damaged prefix cannot be repaired by appending another range;
            # discard it so the next bounded retry starts from offset zero.
            try:
                pending.unlink()
            except OSError:
                pass
            raise ScienceTransportError("science transport content digest")
        os.replace(pending, destination)
        return {"version": SCHEMA_VERSION, "path": str(destination), "hash": content_hash, "bytes": total, "sequence": int(entry.get("sequence", 0)), "ecologyWrites": False}

