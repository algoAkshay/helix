"""Thin sync relay (Phase 7): a hardened HTTP object store for encrypted `.dna` strands.

The server side of `sync.HttpBackend`. Run it locally or on a private box your team can reach;
members `helix push`/`pull` encrypted `.dna` archives through it. It only ever stores
ciphertext (the `.dna` is encrypted before upload), so the relay never sees plaintext.

Stdlib-only; `ThreadingHTTPServer` with per-strand locking, atomic temp-file writes, bounded
request size validation, strict strand naming/anti-traversal, optional strict `.dna` zip checks,
and constant-time bearer authentication (mandatory on any non-loopback bind).
"""

from __future__ import annotations

import hmac
import json
import os
import re
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.dna$")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_FORBIDDEN_QUERY_KEYS = {"token", "auth", "bearer", "access_token", "secret"}
_REQUIRED_DNA_MEMBERS = {"manifest.json", "manifest.sig", "strand.db.enc"}
DEFAULT_MAX_BYTES = 64 * 1024 * 1024  # 64 MiB
_MAX_MANIFEST_BYTES = 1024 * 1024  # 1 MiB
_CHUNK_BYTES = 64 * 1024
_DRAIN_CAP_BYTES = 64 * 1024


class _RelayServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _atomic_replace(src: Path, dst: Path) -> None:
    """Atomically swap `src` onto `dst`, retrying transient Windows NTFS/AV sharing locks."""
    for attempt in range(15):
        try:
            src.replace(dst)
            return
        except PermissionError:
            if attempt == 14:
                raise
            time.sleep(0.005 * (attempt + 1))


def _validate_dna_archive(path: Path, *, max_uncompressed: int = DEFAULT_MAX_BYTES * 2) -> None:
    """Validate `.dna` archive container + manifest JSON before atomic swap."""
    with zipfile.ZipFile(path, "r") as zf:
        infos = zf.infolist()
        names = [info.filename for info in infos]
        if not _REQUIRED_DNA_MEMBERS.issubset(names):
            raise ValueError("missing required .dna members")
        total_uncompressed = 0
        for info in infos:
            member = info.filename
            if member.startswith(("/", "\\")) or ".." in Path(member).parts:
                raise ValueError("invalid archive member path")
            total_uncompressed += max(0, info.file_size)
        if total_uncompressed > max_uncompressed:
            raise ValueError("uncompressed archive exceeds allowed limit")
        manifest_info = zf.getinfo("manifest.json")
        if manifest_info.file_size > _MAX_MANIFEST_BYTES:
            raise ValueError("manifest.json exceeds size limit")
        with zf.open(manifest_info, "r") as mf:
            manifest_bytes = mf.read(_MAX_MANIFEST_BYTES + 1)
        if len(manifest_bytes) > _MAX_MANIFEST_BYTES:
            raise ValueError("manifest.json exceeds size limit")
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError("manifest.json must be a JSON object")
        if zf.getinfo("strand.db.enc").file_size <= 0:
            raise ValueError("empty strand payload")


def _drain_capped(rfile, n_bytes: int) -> None:
    """Drain up to _DRAIN_CAP_BYTES of a rejected small body so clients read clean HTTP errors."""
    remaining = min(max(0, n_bytes), _DRAIN_CAP_BYTES)
    while remaining > 0:
        chunk = rfile.read(min(remaining, _CHUNK_BYTES))
        if not chunk:
            break
        remaining -= len(chunk)


def _make_handler(
    root: Path,
    token: str | None,
    *,
    max_bytes: int,
    validate_dna: bool,
):
    root_resolved = root.resolve()
    locks_guard = threading.Lock()
    strand_locks: dict[str, threading.Lock] = {}

    def _lock_for(name: str) -> threading.Lock:
        with locks_guard:
            lock = strand_locks.get(name)
            if lock is None:
                lock = threading.Lock()
                strand_locks[name] = lock
            return lock

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _json(self, code: int, obj: dict, *, close_conn: bool = False) -> None:
            body = json.dumps(obj).encode("utf-8")
            self._bytes(code, body, "application/json", close_conn=close_conn)

        def _bytes(
            self,
            code: int,
            body: bytes = b"",
            ctype: str = "application/octet-stream",
            *,
            close_conn: bool = False,
        ) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            if close_conn:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _has_forbidden_query_auth(self, query: str) -> bool:
            if not query:
                return False
            params = parse_qs(query, keep_blank_values=True)
            return any(k.lower() in _FORBIDDEN_QUERY_KEYS for k in params)

        def _auth_ok(self) -> bool:
            if token is None:
                return True
            header = self.headers.get("Authorization") or ""
            scheme, _, presented = header.partition(" ")
            if scheme.lower() != "bearer" or not presented:
                return False
            return hmac.compare_digest(presented.encode("utf-8"), token.encode("utf-8"))

        def _safe_name(self, raw_path: str) -> str | None:
            decoded = unquote(raw_path).lstrip("/")
            if not _NAME.fullmatch(decoded):
                return None
            if "/" in decoded or "\\" in decoded or ".." in decoded:
                return None
            candidate = (root_resolved / decoded).resolve()
            if candidate.parent != root_resolved:
                return None
            return decoded

        def do_PUT(self) -> None:
            parsed = urlparse(self.path)
            cl_headers = self.headers.get_all("Content-Length") or []
            if len(cl_headers) > 1:
                self._json(400, {"error": "duplicate content-length"}, close_conn=True)
                return
            raw_cl = cl_headers[0] if cl_headers else None
            parsed_cl: int | None = None
            if raw_cl is not None:
                try:
                    parsed_cl = int(raw_cl)
                except ValueError:
                    parsed_cl = -1

            try:
                if self._has_forbidden_query_auth(parsed.query):
                    if parsed_cl and parsed_cl > 0:
                        _drain_capped(self.rfile, parsed_cl)
                    self._json(
                        400,
                        {"error": "bearer tokens must use Authorization header"},
                        close_conn=True,
                    )
                    return

                if not self._auth_ok():
                    if parsed_cl and parsed_cl > 0:
                        _drain_capped(self.rfile, parsed_cl)
                    self._json(401, {"error": "unauthorized"}, close_conn=True)
                    return

                name = self._safe_name(parsed.path)
                if name is None:
                    if parsed_cl and parsed_cl > 0:
                        _drain_capped(self.rfile, parsed_cl)
                    self._json(400, {"error": "invalid strand name"}, close_conn=True)
                    return

                if raw_cl is None:
                    self._json(411, {"error": "content-length required"}, close_conn=True)
                    return
                if parsed_cl is None or parsed_cl <= 0:
                    self._json(400, {"error": "invalid content-length"}, close_conn=True)
                    return
                if parsed_cl > max_bytes:
                    _drain_capped(self.rfile, parsed_cl)
                    self._json(413, {"error": "payload too large"}, close_conn=True)
                    return

                self._handle_put_upload(name, parsed_cl)
            except Exception:
                self._json(500, {"error": "internal server error"}, close_conn=True)

        def _handle_put_upload(self, name: str, content_length: int) -> None:
            tmp_path: Path | None = None
            head_magic = b""
            received = 0
            try:
                with tempfile.NamedTemporaryFile(
                    dir=root_resolved,
                    prefix=".upload_",
                    suffix=".tmp",
                    delete=False,
                ) as tmp:
                    tmp_path = Path(tmp.name)
                    while received < content_length:
                        chunk = self.rfile.read(min(_CHUNK_BYTES, content_length - received))
                        if not chunk:
                            break
                        if not head_magic:
                            head_magic = chunk[:4]
                        received += len(chunk)
                        if received > max_bytes:
                            self._json(413, {"error": "payload too large"}, close_conn=True)
                            return
                        tmp.write(chunk)
                    tmp.flush()
                    os.fsync(tmp.fileno())

                if received != content_length or received <= 0:
                    self._json(400, {"error": "incomplete upload"}, close_conn=True)
                    return

                if validate_dna or head_magic.startswith(b"PK"):
                    try:
                        _validate_dna_archive(
                            tmp_path,
                            max_uncompressed=max(max_bytes * 4, _MAX_MANIFEST_BYTES * 2),
                        )
                    except (
                        ValueError,
                        UnicodeDecodeError,
                        json.JSONDecodeError,
                        zipfile.BadZipFile,
                    ):
                        self._json(400, {"error": "invalid .dna archive"}, close_conn=True)
                        return

                dest = root_resolved / name
                with _lock_for(name):
                    _atomic_replace(tmp_path, dest)
                    tmp_path = None
                self._json(200, {"ok": True, "strand": name})
            finally:
                if tmp_path is not None:
                    try:
                        tmp_path.unlink(missing_ok=True)
                    except OSError:
                        pass

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            try:
                if self._has_forbidden_query_auth(parsed.query):
                    self._json(400, {"error": "bearer tokens must use Authorization header"})
                    return
                if parsed.path == "/health":
                    self._json(200, {"ok": True})
                    return
                if not self._auth_ok():
                    self._json(401, {"error": "unauthorized"})
                    return
                if parsed.path in ("/", "/index"):
                    names = sorted(
                        p.name
                        for p in root_resolved.glob("*.dna")
                        if p.is_file() and _NAME.fullmatch(p.name)
                    )
                    self._json(200, {"strands": names})
                    return
                name = self._safe_name(parsed.path)
                if name is None:
                    self._json(400, {"error": "invalid strand name"})
                    return
                path = root_resolved / name
                with _lock_for(name):
                    if not path.is_file():
                        self._json(404, {"error": "not found"})
                        return
                    data = path.read_bytes()
                self._bytes(200, data)
            except Exception:
                self._json(500, {"error": "internal server error"})

        def log_message(self, *args) -> None:  # quiet
            pass

    return Handler


def build_relay(
    root,
    host: str = "127.0.0.1",
    port: int = 8788,
    token: str | None = None,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    validate_dna: bool = False,
):
    """Create a multi-threaded HTTP relay server.

    Requires `token` whenever binding to a non-loopback address (`host` not in loopback set).
    """
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")
    if host not in _LOOPBACK_HOSTS and not token:
        raise ValueError(
            "Refusing to bind relay to a non-loopback address without a bearer token; "
            "pass token= or set HELIX_RELAY_TOKEN."
        )
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    return _RelayServer(
        (host, port),
        _make_handler(root_path, token, max_bytes=max_bytes, validate_dna=validate_dna),
    )


def serve_relay(
    root,
    host: str = "127.0.0.1",
    port: int = 8788,
    token: str | None = None,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    validate_dna: bool = False,
) -> None:
    httpd = build_relay(
        root,
        host=host,
        port=port,
        token=token,
        max_bytes=max_bytes,
        validate_dna=validate_dna,
    )
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
