"""Phase 7 tests: optional encrypted team sync (bring-your-own-storage).

Requires PyNaCl (the .dna backend); skipped if unavailable. Offline.
"""

from __future__ import annotations

import pytest

pytest.importorskip("nacl")

from helix_core.config import Config  # noqa: E402
from helix_core.engine import Engine  # noqa: E402
from helix_core.sync import (  # noqa: E402
    HttpBackend,
    LocalDirBackend,
    S3Backend,
    backend_from_uri,
)

PW = "team-shared-passphrase"


def _engine(home):
    return Engine(Config(home=home))


def test_push_then_pull_merges_memory_across_machines(tmp_path):
    shared = tmp_path / "shared"
    a = _engine(tmp_path / "a")
    a.remember("We use Postgres for the billing service.", scope="project:billing")
    a.remember("We deploy on Fridays only.", scope="project:billing")
    a.push(str(shared), passphrase=PW, name="team.dna")
    a.close()

    b = _engine(tmp_path / "b")
    b.remember("We use Postgres for the billing service.", scope="project:billing")  # duplicate
    res = b.pull(str(shared), passphrase=PW, name="team.dna")
    assert res["mode"] == "merge"
    assert res["merged"]["ADD"] >= 1  # the Fridays fact was new

    contents = [m.content.lower() for m in b.list_memories()]
    assert any("fridays" in c for c in contents)  # came from A
    assert sum("postgres" in c for c in contents) == 1  # deduped, not duplicated
    b.close()


def test_pushed_file_is_encrypted_at_rest(tmp_path):
    shared = tmp_path / "shared"
    a = _engine(tmp_path / "a")
    a.remember("SECRETMARKER about the deploy process", scope="g")
    a.push(str(shared), passphrase=PW, name="team.dna")
    a.close()
    data = (shared / "team.dna").read_bytes()
    assert b"SECRETMARKER" not in data  # the backend only ever sees ciphertext


def test_pull_missing_strand_raises(tmp_path):
    b = _engine(tmp_path / "b")
    with pytest.raises(ValueError):
        b.pull(str(tmp_path / "empty-dir"), passphrase=PW, name="nope.dna")
    b.close()


def test_backend_selection(tmp_path):
    assert isinstance(backend_from_uri(str(tmp_path / "d")), LocalDirBackend)
    assert isinstance(backend_from_uri("dir:" + str(tmp_path / "d")), LocalDirBackend)
    assert isinstance(backend_from_uri("s3://bucket/prefix"), S3Backend)
    assert isinstance(backend_from_uri("https://example.com/store"), HttpBackend)
    assert isinstance(backend_from_uri("http://127.0.0.1:9/store"), HttpBackend)


# --- HTTP object-store backend (tested against a local stub server) ---


def _start_object_server():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    blobs: dict[str, bytes] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_PUT(self):
            n = int(self.headers.get("Content-Length", 0) or 0)
            blobs[self.path] = self.rfile.read(n)
            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            data = blobs.get(self.path)
            if data is None:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def test_http_backend_roundtrip():
    httpd, base = _start_object_server()
    try:
        backend = HttpBackend(base)
        backend.put("x.dna", b"hello-bytes")
        assert backend.get("x.dna") == b"hello-bytes"
        assert backend.get("missing.dna") is None
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_engine_sync_over_http(tmp_path):
    httpd, base = _start_object_server()
    try:
        a = _engine(tmp_path / "a")
        a.remember("We use Postgres for billing.", scope="project:billing")
        a.push(base, passphrase=PW, name="team.dna")
        a.close()

        b = _engine(tmp_path / "b")
        b.pull(base, passphrase=PW, name="team.dna")
        contents = " ".join(m.content.lower() for m in b.list_memories())
        assert "postgres" in contents  # pulled over HTTP and merged
        b.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_auth_and_name_validation(tmp_path):
    import threading
    import urllib.error

    from helix_core.relay import build_relay
    from helix_core.sync import HttpBackend

    httpd = build_relay(tmp_path / "store", "127.0.0.1", 0, token="secret")
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        auth = HttpBackend(base, headers={"Authorization": "Bearer secret"})
        auth.put("team.dna", b"ciphertext")
        assert auth.get("team.dna") == b"ciphertext"
        with pytest.raises(urllib.error.HTTPError):  # no token -> 401
            HttpBackend(base).put("x.dna", b"y")
        with pytest.raises(urllib.error.HTTPError):  # non-.dna name -> 400
            auth.put("evil.txt", b"y")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_full_sync_cycle(tmp_path):
    import threading

    from helix_core.relay import build_relay

    httpd = build_relay(tmp_path / "store", "127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        a = _engine(tmp_path / "a")
        a.remember("We use Postgres for billing.", scope="project:b")
        a.push(base, passphrase=PW, name="team.dna")
        a.close()
        b = _engine(tmp_path / "b")
        b.pull(base, passphrase=PW, name="team.dna")
        assert any("postgres" in m.content.lower() for m in b.list_memories())
        b.close()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_local_dir_backend_roundtrip(tmp_path):
    backend = LocalDirBackend(tmp_path / "store")
    backend.put("a.dna", b"hello")
    assert backend.get("a.dna") == b"hello"
    assert backend.get("missing.dna") is None
    assert "a.dna" in backend.list()


# --- S3Backend unit & integration tests (mocked, not live-tested) ---


class _FakeNoSuchKeyError(Exception):
    pass


class _FakeS3PermissionError(Exception):
    pass


class _FakeBody:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data


class _FakeS3Client:
    """In-memory fake boto3 S3 client (mocked, not live-tested)."""

    class exceptions:
        NoSuchKey = _FakeNoSuchKeyError

    def __init__(self, *, page_size: int = 1000) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.calls: list[tuple[str, dict]] = []
        self.page_size = page_size
        self.fail_on: Exception | None = None

    def put_object(self, *, Bucket: str, Key: str, Body: bytes) -> dict:  # noqa: N803
        self.calls.append(("put_object", {"Bucket": Bucket, "Key": Key, "len": len(Body)}))
        if self.fail_on is not None:
            raise self.fail_on
        self.objects[(Bucket, Key)] = bytes(Body)
        return {"ETag": '"fake"'}

    def get_object(self, *, Bucket: str, Key: str) -> dict:  # noqa: N803
        self.calls.append(("get_object", {"Bucket": Bucket, "Key": Key}))
        if self.fail_on is not None:
            raise self.fail_on
        data = self.objects.get((Bucket, Key))
        if data is None:
            raise _FakeNoSuchKeyError(f"NoSuchKey: {Bucket}/{Key}")
        return {"Body": _FakeBody(data)}

    def list_objects_v2(
        self, *, Bucket: str, Prefix: str = "", ContinuationToken: str | None = None  # noqa: N803
    ) -> dict:
        self.calls.append(
            (
                "list_objects_v2",
                {"Bucket": Bucket, "Prefix": Prefix, "ContinuationToken": ContinuationToken},
            )
        )
        if self.fail_on is not None:
            raise self.fail_on
        matching = sorted(
            k for (b, k) in self.objects if b == Bucket and (not Prefix or k.startswith(Prefix))
        )
        start = int(ContinuationToken) if ContinuationToken is not None else 0
        chunk = matching[start : start + self.page_size]
        end = start + len(chunk)
        resp: dict = {
            "Contents": [{"Key": k} for k in chunk],
            "IsTruncated": end < len(matching),
        }
        if end < len(matching):
            resp["NextContinuationToken"] = str(end)
        return resp


def _install_fake_boto3(monkeypatch, fake_client: _FakeS3Client) -> list[str]:
    import sys
    from types import SimpleNamespace

    requested_services: list[str] = []

    def _client(service_name: str, **_kwargs):
        requested_services.append(service_name)
        return fake_client

    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=_client))
    return requested_services


def test_s3_uri_parsing_mocked_not_live_tested():
    """Verify URI parsing across prefixes, trailing slashes, and empty bucket (mocked, not live-tested)."""
    b1 = backend_from_uri("s3://my-bucket/team")
    assert isinstance(b1, S3Backend)
    assert (b1.bucket, b1.prefix) == ("my-bucket", "team")
    assert b1._key("a.dna") == "team/a.dna"

    b2 = backend_from_uri("s3://my-bucket/team/")
    assert (b2.bucket, b2.prefix) == ("my-bucket", "team")
    assert b2._key("a.dna") == "team/a.dna"

    b3 = backend_from_uri("s3://my-bucket/org/sub/team/")
    assert (b3.bucket, b3.prefix) == ("my-bucket", "org/sub/team")
    assert b3._key("a.dna") == "org/sub/team/a.dna"

    b4 = backend_from_uri("s3://my-bucket")
    b5 = backend_from_uri("s3://my-bucket/")
    assert (b4.bucket, b4.prefix) == ("my-bucket", "")
    assert (b5.bucket, b5.prefix) == ("my-bucket", "")
    assert b4._key("a.dna") == "a.dna"

    with pytest.raises(ValueError, match="bucket"):
        S3Backend("s3:///orphan-prefix")


def test_s3_put_get_missing_and_client_errors_mocked_not_live_tested(monkeypatch):
    """Cover S3 put, get, missing key -> None/pull error, and client error propagation (mocked, not live-tested)."""
    fake = _FakeS3Client()
    services = _install_fake_boto3(monkeypatch, fake)

    backend = S3Backend("s3://helix-vault/prod/strands/")
    backend.put("alpha.dna", b"ciphertext-payload")
    assert services[-1] == "s3"
    assert fake.objects[("helix-vault", "prod/strands/alpha.dna")] == b"ciphertext-payload"
    assert backend.get("alpha.dna") == b"ciphertext-payload"
    assert backend.get("missing.dna") is None

    # No-prefix bucket stores directly at root key.
    root_backend = S3Backend("s3://helix-vault")
    root_backend.put("root.dna", b"root-bytes")
    assert fake.objects[("helix-vault", "root.dna")] == b"root-bytes"
    assert root_backend.get("root.dna") == b"root-bytes"

    # Non-NoSuchKey client errors must propagate cleanly rather than returning None.
    fake.fail_on = _FakeS3PermissionError("AccessDenied")
    with pytest.raises(_FakeS3PermissionError, match="AccessDenied"):
        backend.get("alpha.dna")
    with pytest.raises(_FakeS3PermissionError, match="AccessDenied"):
        backend.put("alpha.dna", b"x")
    with pytest.raises(_FakeS3PermissionError, match="AccessDenied"):
        backend.list()


def test_s3_list_prefix_isolation_and_pagination_mocked_not_live_tested(monkeypatch):
    """Verify prefix scoping, .dna filtering, and ContinuationToken pagination (mocked, not live-tested)."""
    fake = _FakeS3Client(page_size=2)
    _install_fake_boto3(monkeypatch, fake)

    fake.objects[("bkt", "team/one.dna")] = b"1"
    fake.objects[("bkt", "team/two.dna")] = b"2"
    fake.objects[("bkt", "team/three.dna")] = b"3"
    fake.objects[("bkt", "team/readme.txt")] = b"ignored"
    fake.objects[("bkt", "team/nested/sub.dna")] = b"nested-ignored"
    fake.objects[("bkt", "team-other/leak.dna")] = b"must-not-appear"

    listed = S3Backend("s3://bkt/team").list()
    assert listed == ["one.dna", "three.dna", "two.dna"]
    list_calls = [args for op, args in fake.calls if op == "list_objects_v2"]
    assert list_calls[0]["Prefix"] == "team/"
    assert any(args["ContinuationToken"] is not None for args in list_calls)


def test_s3_encrypted_push_then_pull_mocked_not_live_tested(tmp_path, monkeypatch):
    """End-to-end push and pull of encrypted .dna over fake S3 backend (mocked, not live-tested)."""
    fake = _FakeS3Client()
    _install_fake_boto3(monkeypatch, fake)
    uri = "s3://helix-sync-bucket/team-a"

    a = _engine(tmp_path / "a")
    try:
        a.remember("We use Postgres for billing.", scope="project:billing")
        a.remember("SYNC_SECRET_MARKER is never plaintext on S3.", scope="project:billing")
        pushed = a.push(uri, passphrase=PW, name="team.dna")
        assert pushed["pushed"] == "team.dna"
    finally:
        a.close()

    stored = fake.objects[("helix-sync-bucket", "team-a/team.dna")]
    assert b"SYNC_SECRET_MARKER" not in stored

    b = _engine(tmp_path / "b")
    try:
        res = b.pull(uri, passphrase=PW, name="team.dna")
        assert res["mode"] == "merge"
        contents = [m.content for m in b.list_memories()]
        assert any("Postgres" in c for c in contents)
        with pytest.raises(ValueError, match="missing.dna"):
            b.pull(uri, passphrase=PW, name="missing.dna")
    finally:
        b.close()
