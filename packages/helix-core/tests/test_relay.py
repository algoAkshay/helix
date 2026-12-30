"""Security, concurrency, atomicity, and validation tests for the optional HTTP relay."""

from __future__ import annotations

import io
import json
import socket
import threading
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from helix_core.relay import build_relay
from helix_core.sync import HttpBackend


def _make_valid_dna_bytes(content_tag: str = "v1") -> bytes:
    buf = io.BytesIO()
    manifest = json.dumps({"version": 1, "tag": content_tag}).encode("utf-8")
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", manifest)
        z.writestr("manifest.sig", b"sig-" + content_tag.encode("utf-8"))
        z.writestr("strand.db.enc", b"enc-" + content_tag.encode("utf-8"))
    return buf.getvalue()


def _raw_http_request(host: str, port: int, raw: bytes) -> tuple[int, dict[str, str], bytes]:
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.sendall(raw)
        sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
    resp = b"".join(chunks)
    head, _, body = resp.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    status = int(lines[0].split()[1])
    headers = {}
    for ln in lines[1:]:
        if ":" in ln:
            k, v = ln.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return status, headers, body


def _start_relay(
    tmp_path: Path,
    *,
    token: str | None = "relay-secret-token",
    max_bytes: int = 1024 * 1024,
    validate_dna: bool = False,
):
    httpd = build_relay(
        tmp_path / "relay-store",
        "127.0.0.1",
        0,
        token=token,
        max_bytes=max_bytes,
        validate_dna=validate_dna,
    )
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    port = httpd.server_address[1]
    return httpd, f"http://127.0.0.1:{port}", port


def test_relay_refuses_non_loopback_bind_without_token(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="token"):
        build_relay(tmp_path / "store", host="0.0.0.0", port=0, token=None)
    httpd = build_relay(tmp_path / "store", host="127.0.0.1", port=0, token=None)
    httpd.server_close()


def test_relay_auth_header_missing_wrong_and_query_param_rejected(tmp_path: Path) -> None:
    httpd, base, port = _start_relay(tmp_path, token="top-secret-123")
    try:
        good = HttpBackend(base, headers={"Authorization": "Bearer top-secret-123"})
        wrong = HttpBackend(base, headers={"Authorization": "Bearer wrong-secret"})
        anon = HttpBackend(base)

        payload = _make_valid_dna_bytes("auth")
        good.put("team.dna", payload)
        assert good.get("team.dna") == payload

        # GET / and /health
        st_idx, _, b_idx = _raw_http_request(
            "127.0.0.1",
            port,
            b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer top-secret-123\r\nConnection: close\r\n\r\n",
        )
        assert st_idx == 200
        assert json.loads(b_idx) == {"strands": ["team.dna"]}

        st_hlth, _, b_hlth = _raw_http_request(
            "127.0.0.1",
            port,
            b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
        )
        assert st_hlth == 200
        assert json.loads(b_hlth) == {"ok": True}

        # Missing & incorrect auth on PUT, GET file, GET /index
        for client in (anon, wrong):
            with pytest.raises(urllib.error.HTTPError) as exc:
                client.put("team.dna", payload)
            assert exc.value.code == 401
            with pytest.raises(urllib.error.HTTPError) as exc:
                client.get("team.dna")
            assert exc.value.code == 401

        st_unauth_idx, _, _ = _raw_http_request(
            "127.0.0.1",
            port,
            b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
        )
        assert st_unauth_idx == 401

        # Token in query string must always be rejected (even if header also present)
        st_q, _, _ = _raw_http_request(
            "127.0.0.1",
            port,
            b"GET /team.dna?token=top-secret-123 HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n",
        )
        assert st_q == 400
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_content_length_and_body_size_limits(tmp_path: Path) -> None:
    httpd, base, port = _start_relay(tmp_path, token="secret", max_bytes=256)
    try:
        # Missing Content-Length -> 411
        st_miss, _, _ = _raw_http_request(
            "127.0.0.1",
            port,
            b"PUT /a.dna HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer secret\r\nConnection: close\r\n\r\nhi",
        )
        assert st_miss == 411

        # Negative & non-numeric Content-Length -> 400
        for bad_cl in (b"-5", b"abc", b"0"):
            st_bad, _, _ = _raw_http_request(
                "127.0.0.1",
                port,
                b"PUT /a.dna HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer secret\r\nContent-Length: "
                + bad_cl
                + b"\r\nConnection: close\r\n\r\n",
            )
            assert st_bad == 400

        # Oversized body -> 413 and file not created
        good = HttpBackend(base, headers={"Authorization": "Bearer secret"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            good.put("big.dna", b"X" * 300)
        assert exc.value.code == 413
        assert good.get("big.dna") is None
        assert list((tmp_path / "relay-store").glob("*.tmp")) == []
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_atomic_write_interrupted_upload_and_payload_validation(
    tmp_path: Path, monkeypatch
) -> None:
    httpd, base, port = _start_relay(tmp_path, token="secret", validate_dna=True)
    try:
        handler = httpd.RequestHandlerClass
        send = handler.send_response
        pending = []

        def observe_response(self, code, message=None):
            if code >= 400:
                pending.append(list((tmp_path / "relay-store").glob("*.tmp")))
            return send(self, code, message)

        monkeypatch.setattr(handler, "send_response", observe_response)
        good = HttpBackend(base, headers={"Authorization": "Bearer secret"})
        valid_v1 = _make_valid_dna_bytes("v1")
        good.put("prod.dna", valid_v1)
        assert good.get("prod.dna") == valid_v1

        # 1) Interrupted/truncated upload: header claims 200 bytes, socket sends only 20 bytes then closes.
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            sock.sendall(
                b"PUT /prod.dna HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                b"Authorization: Bearer secret\r\nContent-Length: 200\r\nConnection: close\r\n\r\n"
                + b"partial-bytes-only"
            )
            sock.shutdown(socket.SHUT_WR)
            resp = sock.recv(4096)
        assert b"400" in resp or resp == b""
        # Previous valid file must remain untouched & temp files cleaned up
        assert good.get("prod.dna") == valid_v1
        assert list((tmp_path / "relay-store").glob("*.tmp")) == []

        # 2) Malformed binary data (not a .dna zip) rejected cleanly -> preserves v1
        with pytest.raises(urllib.error.HTTPError) as exc:
            good.put("prod.dna", b"not-a-valid-zip-archive")
        assert exc.value.code == 400
        assert good.get("prod.dna") == valid_v1
        assert list((tmp_path / "relay-store").glob("*.tmp")) == []

        # 3) Zip missing required member -> rejected cleanly
        bad_zip_buf = io.BytesIO()
        with zipfile.ZipFile(bad_zip_buf, "w") as z:
            z.writestr("manifest.json", "{}")
        with pytest.raises(urllib.error.HTTPError) as exc:
            good.put("prod.dna", bad_zip_buf.getvalue())
        assert exc.value.code == 400
        assert good.get("prod.dna") == valid_v1

        # 4) Zip with malformed JSON inside manifest.json -> rejected cleanly
        bad_json_buf = io.BytesIO()
        with zipfile.ZipFile(bad_json_buf, "w") as z:
            z.writestr("manifest.json", "{broken-json")
            z.writestr("manifest.sig", b"s")
            z.writestr("strand.db.enc", b"d")
        with pytest.raises(urllib.error.HTTPError) as exc:
            good.put("prod.dna", bad_json_buf.getvalue())
        assert exc.value.code == 400
        assert good.get("prod.dna") == valid_v1

        assert pending == [[], [], [], []]

        # 5) Valid replacement succeeds atomically
        valid_v2 = _make_valid_dna_bytes("v2")
        good.put("prod.dna", valid_v2)
        assert good.get("prod.dna") == valid_v2
        assert list((tmp_path / "relay-store").glob("*.tmp")) == []
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_path_traversal_invalid_names_and_error_hiding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpd, base, port = _start_relay(tmp_path, token="secret")
    try:
        good = HttpBackend(base, headers={"Authorization": "Bearer secret"})
        for bad_raw in (
            "/../secret.dna",
            "/%2e%2e/secret.dna",
            "/sub/dir.dna",
            "/sub%2fdir.dna",
            "/evil.txt",
            "/.hidden.dna",
            "/a\\b.dna",
        ):
            st, _, body = _raw_http_request(
                "127.0.0.1",
                port,
                f"PUT {bad_raw} HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer secret\r\nContent-Length: 4\r\nConnection: close\r\n\r\ndata".encode(
                    "ascii"
                ),
            )
            assert st == 400, f"{bad_raw} returned {st}"
            assert str(tmp_path) not in body.decode("utf-8", "replace")

        # Missing valid .dna returns 404 (HttpBackend.get -> None)
        assert good.get("absent.dna") is None

        # Even with validate_dna=False, corrupt zip payloads starting with PK header are rejected cleanly
        with pytest.raises(urllib.error.HTTPError) as exc:
            good.put("broken.dna", b"PK\x03\x04not-a-valid-zip-archive")
        assert exc.value.code == 400
        assert good.get("broken.dna") is None

        # Simulate unexpected I/O error -> 500 without leaking filesystem path or traceback
        def boom(*_args, **_kwargs):
            raise OSError(f"disk error under {tmp_path}")

        monkeypatch.setattr(Path, "read_bytes", boom)
        # Seed a dummy file so GET reaches read_bytes
        (tmp_path / "relay-store" / "crash.dna").write_bytes(_make_valid_dna_bytes("x"))
        st_500, _, body_500 = _raw_http_request(
            "127.0.0.1",
            port,
            b"GET /crash.dna HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer secret\r\nConnection: close\r\n\r\n",
        )
        assert st_500 == 500
        decoded = body_500.decode("utf-8", "replace")
        assert str(tmp_path) not in decoded
        assert "Traceback" not in decoded
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_concurrent_same_and_different_strands(tmp_path: Path) -> None:
    httpd, base, _ = _start_relay(tmp_path, token="secret", validate_dna=True)
    try:
        blobs = {i: _make_valid_dna_bytes(f"v{i:02d}") for i in range(12)}
        expected_set = set(blobs.values())

        def upload_same(idx: int) -> None:
            HttpBackend(base, headers={"Authorization": "Bearer secret"}).put(
                "shared.dna", blobs[idx]
            )

        def upload_distinct(idx: int) -> None:
            HttpBackend(base, headers={"Authorization": "Bearer secret"}).put(
                f"strand_{idx}.dna", blobs[idx]
            )

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(upload_same, range(12)))
            list(pool.map(upload_distinct, range(12)))

        reader = HttpBackend(base, headers={"Authorization": "Bearer secret"})
        final_shared = reader.get("shared.dna")
        assert final_shared in expected_set
        for i in range(12):
            assert reader.get(f"strand_{i}.dna") == blobs[i]
        assert list((tmp_path / "relay-store").glob("*.tmp")) == []
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_rejects_duplicate_content_length_headers(tmp_path: Path) -> None:
    httpd, _, port = _start_relay(tmp_path, token="secret", validate_dna=False)
    try:
        for name, cl_hdrs in (
            ("dup_conflict.dna", b"Content-Length: 4\r\nContent-Length: 100\r\n"),
            ("dup_identical.dna", b"Content-Length: 4\r\nContent-Length: 4\r\n"),
        ):
            st, _, body = _raw_http_request(
                "127.0.0.1",
                port,
                (
                    f"PUT /{name} HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                    f"Authorization: Bearer secret\r\n"
                ).encode("ascii")
                + cl_hdrs
                + b"Connection: close\r\n\r\n1234",
            )
            assert st == 400, f"{name} returned {st} {body!r}"
            assert not (tmp_path / "relay-store" / name).exists()
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_relay_rejects_oversized_manifest_zip_bomb(tmp_path: Path) -> None:
    httpd, base, _ = _start_relay(tmp_path, token="secret", max_bytes=256 * 1024, validate_dna=True)
    try:
        huge_manifest = json.dumps({"version": 1, "pad": "A" * (2 * 1024 * 1024)}).encode("utf-8")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            z.writestr("manifest.json", huge_manifest)
            z.writestr("manifest.sig", b"sig")
            z.writestr("strand.db.enc", b"enc")
        payload = buf.getvalue()
        assert len(payload) < 256 * 1024

        client = HttpBackend(base, headers={"Authorization": "Bearer secret"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            client.put("bomb.dna", payload)
        assert exc.value.code == 400
        assert client.get("bomb.dna") is None
        assert list((tmp_path / "relay-store").glob("*.tmp")) == []
    finally:
        httpd.shutdown()
        httpd.server_close()
