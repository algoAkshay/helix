"""Two real stdio servers sharing one synthetic SQLite strand."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from helix_core.config import Config
from helix_core.engine import Engine


@asynccontextmanager
async def _agent(home):
    packages = Path(__file__).resolve().parents[2]
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from helix_mcp.server import main; main()", "--stdio"],
        cwd=str(home),
        env={
            "PYTHONPATH": os.pathsep.join(
                str(packages / p / "src") for p in ("helix-core", "helix-mcp")
            ),
            "HELIX_HOME": str(home),
            "HELIX_STRAND": "shared",
            "HELIX_EMBEDDINGS_PROVIDER": "hashing",
            "HELIX_LLM_PROVIDER": "none",
            "HELIX_DISABLE_NUMPY": "1",
        },
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **kwargs):
            result = await client.call_tool(name, kwargs)
            assert not result.isError, result.content
            return json.loads(result.content[0].text)

        yield call


def test_shared_strand_across_processes(tmp_path):
    scope = "project:billing"
    other = "project:shipping"
    text = "We use Postgres for billing."

    async def exercise():
        async with asyncio.timeout(120), _agent(tmp_path) as a, _agent(tmp_path) as b:
            old = (await a("memory_write", scope=scope, content=text))["results"][0]["id"]
            for agent in (b, a):  # Warm both caches before B changes the database.
                initial = await agent("memory_search", scope=scope, query="billing")
                assert initial["results"][0]["id"] == old
            assert not (await b("memory_search", scope=other, query="billing"))["results"]
            change = await b(
                "memory_write",
                scope=scope,
                content="We now use MySQL for billing, no longer Postgres.",
            )
            new = change["results"][0]["id"]
            assert change["results"][0]["op"] == "SUPERSEDE" and new != old
            hits = (await a("memory_search", scope=scope, query="billing"))["results"]
            assert [hit["id"] for hit in hits] == [new] and "MySQL" in hits[0]["content"]
            prior = (await a("memory_get", id=old))["memory"]
            assert prior["status"] == "superseded" and prior["valid_to"]
            for unknown in (new + "-typo", "billing", old):
                assert not (await a("memory_forget", id_or_query=unknown))["ok"]
            assert (await b("memory_get", id=new))["memory"]["status"] == "active"
            assert (await b("memory_forget", id_or_query=new))["forgot"] == [new]
            assert not (await a("memory_search", scope=scope, query="billing"))["results"]
            return old, new

    old, new = asyncio.run(exercise())
    engine = Engine(Config(home=tmp_path, strand="shared", embeddings_provider="hashing"))
    try:
        history = engine.history()
        assert [h["memory_id"] for h in history if h["op"] == "forget"] == [new]
        assert any(
            h["op"] == "supersede" and h["memory_id"] == new and h["detail"]["superseded"] == old
            for h in history
        )
    finally:
        engine.close()
