"""Embeddings. Local by default ($0); the dependency-free hashing embedder is the floor.

`get_embedder(config)` policy:
- provider "hashing"            -> HashingEmbedder (always available, offline, deterministic)
- "local" tries a cached model only. Explicit "fastembed" permits a download.
- Missing local models fall back visibly. The store enforces compatibility.
"""

from __future__ import annotations

import warnings

from .base import Embedder, cosine, from_bytes, normalize, to_bytes
from .hashing import HashingEmbedder

__all__ = [
    "Embedder",
    "HashingEmbedder",
    "get_embedder",
    "cosine",
    "normalize",
    "to_bytes",
    "from_bytes",
]


def get_embedder(config=None, *, pinned_model: str | None = None) -> Embedder:  # noqa: ANN001
    """Pick an embedder from config, degrading gracefully to the offline floor."""
    provider = getattr(config, "embeddings_provider", "local") if config else "local"
    if provider == "local" and pinned_model == HashingEmbedder().model:
        # Installing a model later must not switch a strand away from its original space.
        return HashingEmbedder()
    if provider in ("local", "fastembed"):
        try:
            from .local import LocalEmbedder

            model = getattr(config, "local_embed_model", "BAAI/bge-small-en-v1.5")
            return LocalEmbedder(model, local_files_only=provider == "local")
        except Exception as exc:
            if pinned_model and pinned_model != HashingEmbedder().model:
                raise RuntimeError(
                    f"Strand requires {pinned_model}. Restore the cached model or install "
                    "helix-dna-core[embeddings] and set HELIX_EMBEDDINGS_PROVIDER=fastembed "
                    f"and HELIX_LOCAL_EMBED_MODEL={pinned_model} to download it. "
                    "For offline hashing use a new HELIX_STRAND."
                ) from exc
            warnings.warn(
                f"FastEmbed unavailable ({type(exc).__name__}). Using offline hashing embeddings. "
                "Set HELIX_EMBEDDINGS_PROVIDER=hashing to select this explicitly.",
                RuntimeWarning,
                stacklevel=2,
            )
            return HashingEmbedder()
    return HashingEmbedder()
