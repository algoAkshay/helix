"""CLI UX tests for `helix --version` and error guidance."""

from __future__ import annotations

import importlib.metadata
import os
import subprocess
import sys
from pathlib import Path


def test_helix_cli_version_flag(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    py_paths = os.pathsep.join(
        [
            str(repo_root / "packages" / "helix-core" / "src"),
            str(repo_root / "packages" / "helix-cli" / "src"),
            str(repo_root / "packages" / "helix-mcp" / "src"),
        ]
    )
    env = {
        **os.environ,
        "HELIX_EMBEDDINGS_PROVIDER": "hashing",
        "HELIX_HOME": str(tmp_path),
        "PYTHONPATH": py_paths,
    }
    try:
        expected_ver = importlib.metadata.version("helix-dna-cli")
    except importlib.metadata.PackageNotFoundError:
        from helix_cli import __version__ as expected_ver

    for flag in ("--version", "-V"):
        res = subprocess.run(
            [sys.executable, "-m", "helix_cli.main", flag],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
        )
        assert res.returncode == 0, res.stderr
        assert expected_ver in res.stdout


def test_crypto_missing_pynacl_error_names_extra(monkeypatch) -> None:
    import pytest
    from helix_core.strand import crypto

    for mod in ("nacl", "nacl.bindings", "nacl.pwhash", "nacl.signing", "nacl.exceptions"):
        monkeypatch.setitem(sys.modules, mod, None)
    with pytest.raises(RuntimeError, match=r"helix-dna-core\[crypto\]"):
        crypto._nacl()


def test_verify_exits_nonzero_on_tampered_strand(tmp_path: Path) -> None:
    """A .dna whose signed manifest was altered must fail `helix verify` with exit code 1."""
    import json
    import zipfile

    repo_root = Path(__file__).resolve().parents[3]
    py_paths = os.pathsep.join(
        str(repo_root / "packages" / pkg / "src")
        for pkg in ("helix-core", "helix-cli", "helix-mcp")
    )
    env = {
        **os.environ,
        "HELIX_EMBEDDINGS_PROVIDER": "hashing",
        "HELIX_HOME": str(tmp_path / "home"),
        "HELIX_PASSPHRASE": "testpass",
        "PYTHONPATH": py_paths,
    }

    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "helix_cli.main", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )

    assert run("add", "We use Postgres for billing.", "--scope", "project:app").returncode == 0
    good = tmp_path / "good.dna"
    assert run("export", str(good)).returncode == 0
    assert run("verify", str(good)).returncode == 0

    bad = tmp_path / "bad.dna"
    with zipfile.ZipFile(good) as zi, zipfile.ZipFile(bad, "w") as zo:
        for info in zi.infolist():
            data = zi.read(info.filename)
            if info.filename == "manifest.json":
                manifest = json.loads(data)
                manifest["count_memories"] = 999
                data = json.dumps(manifest).encode()
            zo.writestr(info.filename, data)

    res = run("verify", str(bad))
    assert "INVALID" in res.stdout
    assert res.returncode == 1


def test_deletion_needs_exact_id(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from helix_cli.main import app
    from helix_core.engine import Engine

    monkeypatch.setenv("HELIX_HOME", str(tmp_path))
    runner = CliRunner()
    text = "We use Redis for job queues."
    assert runner.invoke(app, ["add", text]).exit_code == 0
    for cmd in ("forget", "erase"):
        result = runner.invoke(app, [cmd, text])
        assert result.exit_code == 0 and "helix search" in result.output
    eng = Engine()
    try:
        assert eng.list_memories()[0].content == text
    finally:
        eng.close()
