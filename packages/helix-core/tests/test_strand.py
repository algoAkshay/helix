"""Phase 4 tests: the portable .dna strand (export/import/verify/merge/diff/history).

Requires PyNaCl (the .dna crypto backend); skipped if unavailable.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

pytest.importorskip("nacl")

from helix_core.config import Config  # noqa: E402
from helix_core.engine import Engine  # noqa: E402

PW = "correct horse battery staple"


def _engine(home: Path, strand: str = "default") -> Engine:
    return Engine(Config(home=home, strand=strand))


def test_export_import_roundtrip_preserves_recall(tmp_path):
    eng = _engine(tmp_path)
    eng.remember("We chose Postgres over Mongo for billing.", scope="project:billing")
    eng.remember("All API errors use RFC-7807.", scope="project:billing")
    out = tmp_path / "brain.dna"
    m = eng.export_strand(str(out), passphrase=PW, label="laptop")
    assert out.exists()
    assert m.count_memories == 2
    assert m.created_by_pubkey and m.merkle_root
    eng.close()

    home2 = tmp_path / "home2"
    eng2 = _engine(home2)  # default strand; import writes a *different* file
    res = eng2.import_strand(str(out), passphrase=PW, as_strand="imported")
    assert res["manifest"].count_memories == 2
    eng2.close()

    eng3 = _engine(home2, strand="imported")
    hits = eng3.recall("which database for billing", scope="project:billing")
    assert any("postgres" in h.memory.content.lower() for h in hits)
    eng3.close()


def test_verify_reports_valid_signature_and_integrity(tmp_path):
    eng = _engine(tmp_path)
    eng.remember("important durable fact about the project", scope="project:x")
    out = tmp_path / "b.dna"
    eng.export_strand(str(out), passphrase=PW)
    v = eng.verify_strand(str(out))
    assert v["signature_valid"] is True
    assert v["db_hash_valid"] is True
    eng.close()


def test_tampered_ciphertext_is_detected(tmp_path):
    eng = _engine(tmp_path)
    eng.remember("a fact worth protecting", scope="g")
    src = tmp_path / "ok.dna"
    eng.export_strand(str(src), passphrase=PW)

    bad = tmp_path / "tampered.dna"
    with zipfile.ZipFile(src) as z:
        manifest, sig, ct = (
            z.read("manifest.json"),
            z.read("manifest.sig"),
            bytearray(z.read("strand.db.enc")),
        )
    ct[10] ^= 0xFF  # flip a byte of the encrypted DB
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("manifest.json", manifest)
        z.writestr("manifest.sig", sig)
        z.writestr("strand.db.enc", bytes(ct))

    v = eng.verify_strand(str(bad))
    assert v["db_hash_valid"] is False  # integrity check catches the tamper
    with pytest.raises(ValueError):
        eng.import_strand(str(bad), passphrase=PW, as_strand="nope")
    eng.close()


def test_wrong_passphrase_fails(tmp_path):
    eng = _engine(tmp_path)
    eng.remember("secret project detail", scope="project:x")
    out = tmp_path / "b.dna"
    eng.export_strand(str(out), passphrase=PW)
    eng.close()

    eng2 = _engine(tmp_path / "h2")
    with pytest.raises(RuntimeError):  # DecryptionError
        eng2.import_strand(str(out), passphrase="not the passphrase", as_strand="x")
    eng2.close()


def test_merge_dedups_and_adds(tmp_path):
    a = _engine(tmp_path / "a")
    a.remember("We use Postgres for billing.", scope="project:billing")
    a.remember("We use Kafka for events.", scope="project:billing")
    out = tmp_path / "a.dna"
    a.export_strand(str(out), passphrase=PW)
    a.close()

    b = _engine(tmp_path / "b")
    b.remember("We use Postgres for billing.", scope="project:billing")  # duplicate of a's
    b.remember("We deploy on Fridays.", scope="project:billing")  # unique to b
    res = b.merge_strand(str(out), passphrase=PW)
    assert res["merged"]["ADD"] >= 1  # Kafka was new
    contents = [m.content.lower() for m in b.list_memories()]
    assert any("kafka" in c for c in contents)  # merged in
    assert sum("postgres" in c for c in contents) == 1  # not duplicated
    b.close()


def test_diff_reports_changes(tmp_path):
    a = _engine(tmp_path / "a")
    a.remember("Shared fact about deploys.", scope="g")
    a.remember("Only-in-A fact.", scope="g")
    out = tmp_path / "a.dna"
    a.export_strand(str(out), passphrase=PW)
    a.close()

    b = _engine(tmp_path / "b")
    b.remember("Shared fact about deploys.", scope="g")
    b.remember("Only-in-B fact.", scope="g")
    d = b.diff_strand(str(out), passphrase=PW)
    assert d["added"] >= 1 and d["removed"] >= 1 and d["common"] >= 1
    b.close()


def test_reembed_on_import_when_embedding_space_differs(tmp_path):
    from helix_core.embed.hashing import HashingEmbedder
    from helix_core.stores import SqliteStore

    a = _engine(tmp_path / "a")
    a.remember("We use Postgres for the billing service.", scope="project:billing")
    out = tmp_path / "a.dna"
    a.export_strand(str(out), passphrase=PW)  # exported with the default 256-dim embedder
    a.close()

    b = _engine(tmp_path / "b")
    b.embedder = HashingEmbedder(dim=128)  # a DIFFERENT embedding space
    res = b.import_strand(str(out), passphrase=PW, as_strand="imp")
    assert res["reembedded"] >= 1
    b.close()

    imp = SqliteStore(tmp_path / "b" / "imp.helix.db")
    assert imp.get_meta("embedding_dim") == "128"  # re-pinned to the local space
    hits = imp.vector_search(HashingEmbedder(128).embed(["postgres billing"])[0], 5)
    assert hits  # search works at 128 dims — no silent vector-space mix
    imp.close()


def test_history_records_ops(tmp_path):
    eng = _engine(tmp_path)
    eng.remember("a durable fact", scope="g")
    assert any(r["op"] == "add" for r in eng.history())
    eng.close()


def test_stream_crypto_roundtrip_tamper_and_truncation():
    from helix_core.strand import crypto

    key = crypto.random_bytes(crypto.KEY_BYTES)
    msg = b"helix" * (40 * 1024)  # ~200 KiB -> several 64 KiB chunks
    blob = crypto.encrypt_stream(key, msg)
    assert crypto.decrypt_stream(key, blob) == msg

    with pytest.raises(crypto.DecryptionError):  # truncation is detected (no final tag)
        crypto.decrypt_stream(key, blob[:-40])

    tampered = bytearray(blob)
    tampered[-10] ^= 0xFF
    with pytest.raises(crypto.DecryptionError):  # tamper is detected
        crypto.decrypt_stream(key, bytes(tampered))


def test_dna_uses_chunked_stream_mode(tmp_path):
    from helix_core.strand.codec import read_manifest

    eng = _engine(tmp_path)
    eng.remember("a durable fact about the deploy process", scope="project:ops")
    out = tmp_path / "s.dna"
    eng.export_strand(str(out), passphrase=PW)
    manifest, _, _ = read_manifest(out)
    assert manifest.enc_mode == "stream"  # chunked secretstream, not legacy single-blob
    eng.close()


def test_export_records_merkle_hash_algo(tmp_path):
    from helix_core.strand import crypto
    from helix_core.strand.codec import read_manifest

    eng = _engine(tmp_path)
    eng.remember("a durable fact", scope="g")
    out = tmp_path / "h.dna"
    eng.export_strand(str(out), passphrase=PW)
    manifest, _, _ = read_manifest(out)
    assert manifest.hash_algo in {"blake3", "blake2b"}
    assert manifest.hash_algo == crypto.hash_algo()  # BLAKE3 when installed, else BLAKE2b
    eng.close()


def test_merkle_root_is_algo_specific_and_deterministic():
    from helix_core.strand import crypto

    leaves = [crypto.leaf_hex(b"a", "blake2b"), crypto.leaf_hex(b"b", "blake2b")]
    assert crypto.merkle_root(leaves, "blake2b") == crypto.merkle_root(leaves, "blake2b")
    if crypto.HAVE_BLAKE3:
        l3 = [crypto.leaf_hex(b"a", "blake3"), crypto.leaf_hex(b"b", "blake3")]
        assert crypto.merkle_root(l3, "blake3") != crypto.merkle_root(leaves, "blake2b")


def test_verify_merkle_detects_content_mismatch(tmp_path):
    from helix_core.strand.codec import _verify_merkle, import_dna

    eng = _engine(tmp_path)
    eng.remember("an important fact", scope="g")
    out = tmp_path / "a.dna"
    eng.export_strand(str(out), passphrase=PW)
    eng.close()

    dest = tmp_path / "imp.helix.db"
    manifest = import_dna(out, dest, passphrase=PW)  # happy path: merkle verified, no error
    manifest.merkle_root = "00" * 32  # doctor the expected root
    with pytest.raises(ValueError):
        _verify_merkle(dest, manifest)


def test_corrupted_dna_raises_clean_value_error(tmp_path):
    eng = _engine(tmp_path)
    eng.remember("a durable fact for corruption checks", scope="project:ops")
    valid = tmp_path / "valid.dna"
    eng.export_strand(str(valid), passphrase=PW)

    # (d) Valid file verifies cleanly.
    v_ok = eng.verify_strand(str(valid))
    assert v_ok["signature_valid"] is True
    assert v_ok["db_hash_valid"] is True

    raw = bytearray(valid.read_bytes())

    # (a) Flip one byte mid-file.
    flipped = tmp_path / "flipped.dna"
    bad_bytes = bytearray(raw)
    bad_bytes[len(bad_bytes) // 2] ^= 0xFF
    flipped.write_bytes(bytes(bad_bytes))
    with pytest.raises(ValueError, match="not a valid .dna strand") as exc_info:
        eng.verify_strand(str(flipped))
    assert exc_info.value.__cause__ is not None

    # (b) Truncated file.
    truncated = tmp_path / "truncated.dna"
    truncated.write_bytes(bytes(raw[: len(raw) // 2]))
    with pytest.raises(ValueError, match="not a valid .dna strand"):
        eng.verify_strand(str(truncated))

    # (c) A text file renamed .dna.
    text_dna = tmp_path / "text.dna"
    text_dna.write_text("definitely not a zip strand\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a valid .dna strand"):
        eng.verify_strand(str(text_dna))
    with pytest.raises(ValueError, match="not a valid .dna strand"):
        eng.import_strand(str(text_dna), passphrase=PW, as_strand="bad")

    # Missing required archive member raises clean ValueError with KeyError cause.
    missing_member = tmp_path / "missing_sig.dna"
    with zipfile.ZipFile(valid, "r") as zin, zipfile.ZipFile(missing_member, "w") as zout:
        zout.writestr("manifest.json", zin.read("manifest.json"))
        zout.writestr("strand.db.enc", zin.read("strand.db.enc"))
    with pytest.raises(ValueError, match="not a valid .dna strand") as missing_exc:
        eng.verify_strand(str(missing_member))
    assert isinstance(missing_exc.value.__cause__, KeyError)

    eng.close()


def test_cli_verify_and_import_corrupted_dna(tmp_path, monkeypatch):
    pytest.importorskip("typer")
    from helix_cli.main import app
    from typer.testing import CliRunner

    monkeypatch.setenv("HELIX_HOME", str(tmp_path))
    monkeypatch.setenv("HELIX_PASSPHRASE", PW)

    eng = _engine(tmp_path)
    eng.remember("a durable fact for cli checks", scope="project:ops")
    good = tmp_path / "good.dna"
    eng.export_strand(str(good), passphrase=PW)
    eng.close()

    bad = tmp_path / "bad.dna"
    data = bytearray(good.read_bytes())
    data[len(data) // 2] ^= 0xFF
    bad.write_bytes(bytes(data))

    runner = CliRunner()
    v_res = runner.invoke(app, ["verify", str(bad)])
    assert v_res.exit_code != 0
    assert "Traceback" not in v_res.output
    assert "not a valid .dna strand" in v_res.output
    assert len(v_res.output.strip().splitlines()) == 1

    i_res = runner.invoke(app, ["import", str(bad), "--as", "bad"])
    assert i_res.exit_code != 0
    assert "Traceback" not in i_res.output
    assert "not a valid .dna strand" in i_res.output
    assert len(i_res.output.strip().splitlines()) == 1


def test_replace_refuses_wrong_dimension_without_conversion(tmp_path):
    source = _engine(tmp_path / "source")
    source.remember("Synthetic source uses Redis.")
    # Simulate an older revision that used the same model identifier at a different width.
    with source.store.tx() as conn:
        conn.execute("UPDATE vectors SET dim=128, data=substr(data,1,512)")
    source.store.set_meta("embedding_dim", "128")
    path = tmp_path / "incoming.dna"
    source.export_strand(str(path), passphrase=PW)
    source.close()
    dest = _engine(tmp_path / "dest")
    try:
        original = dest.remember("Synthetic destination uses Postgres.")[0].memory_id
        with pytest.raises(ValueError, match="HELIX_STRAND"):
            dest.import_strand(path, passphrase=PW, replace=True, reembed=False)
        assert dest.recall("Postgres")[0].memory.id == original
        result = dest.import_strand(path, passphrase=PW, replace=True)
        assert result["reembedded"] == 1
        assert dest.store.get_meta("embedding_dim") == str(dest.embedder.dim)
        assert "Redis" in dest.recall("Redis")[0].memory.content
    finally:
        dest.close()
