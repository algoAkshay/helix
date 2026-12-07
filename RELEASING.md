# Release Process (Manual Checklist)

> [!CAUTION]
> **DO NOT RUN UNTIL MANUAL ACCEPTANCE IS DONE.**
> Publishing packages to TestPyPI, PyPI, or npm, pushing tags, and deploying docs/websites are manual maintainer actions after verification passes.

---

## 1. Prerequisites & Accounts (Manual Setup)

### PyPI & TestPyPI Trusted Publishing

In [`.github/workflows/release.yml`](.github/workflows/release.yml), publishing uses `pypa/gh-action-pypi-publish@release/v1` with OIDC (`id-token: write`) on tag pushes matching `v*`.

For **each** of the five Python distributions (`helix-dna`, `helix-dna-core`, `helix-dna-cli`, `helix-dna-mcp`, `helix-dna-sdk`), configure a pending Trusted Publisher on **TestPyPI** (`https://test.pypi.org`) first and then **PyPI** (`https://pypi.org`):

- **PyPI project name:** `<distribution-name>` (`helix-dna`, `helix-dna-core`, `helix-dna-cli`, `helix-dna-mcp`, `helix-dna-sdk`)
- **Owner:** `algoAkshay`
- **Repository name:** `helix`
- **Workflow name:** `release.yml`
- **Environment name:** *(leave blank unless you add `environment: pypi` to `release.yml` and create that environment in GitHub repo settings)*

*(Note: `.github/workflows/release.yml` currently targets live PyPI on `v*` tags; verify artifacts manually on TestPyPI first before pushing a `v*` tag.)*

### npm (`@helix-dna/sdk`)

1. Create/claim the `@helix-dna` scope organization on `https://www.npmjs.com` (`@helix-dna/sdk` is currently unpublished / `E404`).
2. Authenticate locally (`npm login`) with 2FA enabled.

---

## 2. Pre-Release Checklist (TestPyPI First)

1. Confirm all tests, linters, types, docs strict build, and `twine check` pass cleanly:
   ```bash
   HELIX_EMBEDDINGS_PROVIDER=hashing python -m pytest -p no:cacheprovider -r s
   ruff check packages conftest.py
   black --check packages conftest.py examples
   mypy packages/helix-core/src packages/helix-cli/src packages/helix-mcp/src packages/helix-sdk-python/src
   mkdocs build --strict
   ```
2. Bump versions consistently across:
   - `pyproject.toml` (`helix-dna`)
   - `packages/helix-core/pyproject.toml` + `packages/helix-core/src/helix_core/__init__.py`
   - `packages/helix-cli/pyproject.toml` + `packages/helix-cli/src/helix_cli/__init__.py`
   - `packages/helix-mcp/pyproject.toml` + `packages/helix-mcp/src/helix_mcp/__init__.py`
   - `packages/helix-sdk-python/pyproject.toml` + `packages/helix-sdk-python/src/helix_sdk/__init__.py`
   - `sdks/typescript/package.json` (if releasing JS SDK)
3. Update `CHANGELOG.md` (move `[Unreleased]` entries under the new version heading & date).
4. Build clean distributions into a temporary directory and validate with `twine check`:
   ```bash
   python -m build . --outdir dist_check
   for pkg in helix-core helix-cli helix-mcp helix-sdk-python; do
     python -m build "packages/$pkg" --outdir dist_check
   done
   twine check dist_check/*
   ```
5. Test uploading `dist_check/*` to **TestPyPI** (`twine upload --repository testpypi dist_check/*`) and verify installing into a fresh venv before tagging.

---

## 3. Release Execution

1. Commit release version & changelog updates and tag cleanly:
   ```bash
   git tag -a v0.1.1 -m "Release v0.1.1"
   git push origin main --tags
   ```
2. Watch `.github/workflows/release.yml` on GitHub Actions until all 5 distributions publish via Trusted Publishing.
3. Publish TypeScript SDK:
   ```bash
   cd sdks/typescript
   npm run typecheck && npm test && npm run build
   npm pack --dry-run
   npm publish --access public
   ```
4. Verify fresh-venv `pip install helix-dna` after PyPI propagation (~2–5 min).
