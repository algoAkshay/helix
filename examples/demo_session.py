"""Offline, disposable CLI → MCP → CLI walkthrough. Run after installing Helix."""

import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SCOPE = "project:billing"
OLD = "We use Postgres for billing."
NEW = "We now use MySQL for billing, no longer Postgres."


async def demo(home):
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "SYSTEMROOT", "TEMP", "TMP"}}
    env.update(
        {
            "PYTHONUTF8": "1",
            "HELIX_HOME": home,
            "HELIX_STRAND": "demo",
            "HELIX_EMBEDDINGS_PROVIDER": "hashing",
            "HELIX_LLM_PROVIDER": "none",
            "HELIX_DISABLE_NUMPY": "1",
        }
    )

    def cli(*args):
        print("\n$ helix", *args, flush=True)
        subprocess.run(
            [sys.executable, "-m", "helix_cli.main", *args],
            cwd=home,
            env=env,
            check=True,
        )

    cli("init")
    cli("add", OLD, "--scope", SCOPE)
    cli("search", "billing", "--scope", SCOPE)

    server = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from helix_mcp.server import main; main()", "--stdio"],
        cwd=home,
        env=env,
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool, **params):
            reply = await client.call_tool(tool, params)
            if reply.isError:
                raise RuntimeError(str(reply.content))
            data = json.loads(reply.content[0].text)
            print(f"\nMCP {tool}", data, flush=True)
            return data

        old = (await call("memory_search", scope=SCOPE, query="billing"))["results"]
        if [hit["content"] for hit in old] != [OLD]:
            raise RuntimeError("MCP did not find the original decision")
        change = (await call("memory_write", scope=SCOPE, content=NEW))["results"][0]
        current = (await call("memory_search", scope=SCOPE, query="billing"))["results"]
        if change["op"] != "SUPERSEDE" or [hit["content"] for hit in current] != [NEW]:
            raise RuntimeError("Expected only the replacement decision")
        prior = (await call("memory_get", id=old[0]["id"]))["memory"]
        if prior["status"] != "superseded" or not prior["valid_to"]:
            raise RuntimeError("Missing historical decision")

    cli("timeline", "billing")
    env["HELIX_PASSPHRASE"] = secrets.token_urlsafe()
    cli("export", "demo.dna")
    cli("verify", "demo.dna")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="helix-demo-") as directory:
        asyncio.run(demo(directory))
