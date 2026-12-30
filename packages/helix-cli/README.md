# helix-cli

The `helix` command — the operator surface for Helix. Git-like verbs over the engine:

```
helix init            # create your local strand + signing identity
helix connect cursor  # wire Helix into an agent over MCP
helix add / search / forget
helix export / import / merge / log   # the portable .dna strand
helix doctor          # diagnose setup & connections
```

Thin front-end over [`helix-core`](../helix-core); no business logic here. Alpha (`0.1.1`) — local CLI commands, daemon/dashboard server, and optional `helix relay` HTTP sync server are implemented and tested.

Run `helix search "billing" --json` first. Use the exact result ID with `helix forget ID` (soft deletion) or `helix erase ID` (permanent). Queries and unknown IDs do nothing.
