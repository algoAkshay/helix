# Privacy & Network Inventory

Helix is **local-first, offline, and $0 by default**. Core memory extraction, hashing embeddings, SQLite storage (`SqliteStore`), hybrid retrieval, redaction, and `.dna` signing/encryption perform **zero network calls** and emit **zero telemetry**.

This behavior was verified empirically by running `remember()`, `recall()`, `export_strand()`, and `verify_strand()` with Python's `socket.socket` and `urllib.request.urlopen` monkeypatched to raise (`NETBLOCK_OK op=ADD hits=1 sig=True hash=True`, exit `0`).

---

## Complete Code Network Inventory

Every code path in `packages/*/src/` capable of network or local socket I/O is listed below:

| File & Line | Mechanism | When Triggered / Setting | Local by Default? |
|---|---|---|---|
| `packages/helix-core/src/helix_core/llm/providers.py:52,71,115` | `urllib.request.urlopen` (`GeminiProvider`, `OpenAIProvider`) | **Opt-in only:** requires setting `HELIX_LLM_PROVIDER=gemini` or `openai` **plus** `GEMINI_API_KEY` or `OPENAI_API_KEY`. Default is `HELIX_LLM_PROVIDER=none` (`Config.llm_enabled() == False`). | Yes (no calls unless configured with key) |
| `packages/helix-core/src/helix_core/llm/providers.py:150` | `urllib.request.urlopen` (`OllamaProvider`) | **Opt-in local HTTP:** `HELIX_LLM_PROVIDER=ollama`, defaults to `http://127.0.0.1:11434`. | Yes (loopback only, opt-in) |
| `packages/helix-core/src/helix_core/embed/local.py:17,20` | `fastembed.TextEmbedding` | **Opt-in optional extra (`[embeddings]`):** only if `fastembed` is installed and `HELIX_EMBEDDINGS_PROVIDER` is `"local"`/`"fastembed"`; `fastembed` downloads `BAAI/bge-small-en-v1.5` from Hugging Face on first uncached run. Without `fastembed` (or with `HELIX_EMBEDDINGS_PROVIDER=hashing`), falls back to offline `HashingEmbedder`. | Yes (`fastembed` not installed by default) |
| `packages/helix-core/src/helix_core/sync.py:59,65` | `urllib.request.urlopen` (`HttpBackend`) | **Opt-in only:** when user runs `helix push` / `pull` with an `http(s)://` URI. | Yes |
| `packages/helix-core/src/helix_core/sync.py:88,94` | `boto3.client("s3")` (`S3Backend`) | **Opt-in only:** when user passes an `s3://bucket/prefix` URI and has `boto3` + AWS/R2 credentials. *(Mocked-tested only; live S3/R2 not tested.)* | Yes |
| `packages/helix-core/src/helix_core/stores/pgvector_store.py:57` | `psycopg.connect(dsn)` (`PgVectorStore`) | **Opt-in experimental backend (`[postgres]`):** only when explicitly instantiated with a `HELIX_TEST_PG_DSN` / Postgres DSN. *(Experimental, partial parity; live Postgres not tested.)* | Yes (`SqliteStore` file is default) |
| `packages/helix-core/src/helix_core/daemon.py:215,231` | `ThreadingHTTPServer`, `webbrowser.open` | **Explicit CLI only:** `helix dashboard` / `helix daemon`; binds `127.0.0.1:8787` (loopback) and rejects non-loopback `Host`/`Origin` with HTTP `403`. | Yes (loopback, user-started) |
| `packages/helix-core/src/helix_core/relay.py:315` | `_RelayServer(ThreadingHTTPServer)` | **Explicit CLI only:** `helix relay`; binds `127.0.0.1:8788` by default, requires bearer `token` for any non-loopback host (`ValueError` otherwise). | Yes (user-started) |

---

## Telemetry, Logging & Redaction Notes

- **Telemetry:** `Config.telemetry` defaults to `"off"` (`HELIX_TELEMETRY=off`, [config.py](https://github.com/algoAkshay/helix/blob/main/packages/helix-core/src/helix_core/config.py#L107)). There is **no telemetry client or analytics endpoint** anywhere in the repository.
- **Secret & PII redaction:** Secrets (`redact()`) are always stripped before storage (`HELIX_REDACT_PII=1` by default). Neither `daemon.py` nor `relay.py` logs HTTP request bodies or bearer headers (`log_message` is a no-op).
- **Caveat on opt-in Gemini errors:** When opting into `GeminiProvider` (`providers.py:73`), Gemini's REST URL passes `?key={self._key}`, and `_post_json` (`providers.py:55`) wraps `urllib` network errors as `ProviderError(str(exc))` — avoid logging raw `ProviderError` strings publicly if using Gemini.

---

## Where Data Lives & How to Delete Everything

- **Strand SQLite database:** `<HELIX_HOME>/<strand>.helix.db` (`default.helix.db` by default).
  - Windows default: `%APPDATA%\helix`
  - Linux default: `$XDG_DATA_HOME/helix` or `~/.local/share/helix`
  - macOS default: `$XDG_DATA_HOME/helix` if set, else `~/.local/share/helix`
- **Full erasure:** Deleting that directory removes all stored memories, graph edges, history, and signing identity keys (`helix-identity`). If you exported `.dna` archives elsewhere, delete those files too.
