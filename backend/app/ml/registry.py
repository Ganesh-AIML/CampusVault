"""Model registry: each model is loaded once per process and reused (v1 loaded BGE-M3 twice).

Embeddings are L2-normalised, so a dot product is the cosine similarity. On CUDA the models run
in fp16, which halves their VRAM (ADR-020 measured ~5.9 of 6 GB with the LLM loaded).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np


def resolve_device(preference: str) -> str:
    if preference != "auto":
        return preference
    import torch

    return "cuda" if torch.cuda.is_available() else "cpu"


@lru_cache(maxsize=4)
def get_embedder(model_name: str, device: str) -> Any:
    import torch
    from sentence_transformers import SentenceTransformer

    dtype = torch.float16 if device == "cuda" else torch.float32
    model = SentenceTransformer(model_name, device=device, model_kwargs={"torch_dtype": dtype})
    model.max_seq_length = 512
    return model


@lru_cache(maxsize=2)
def get_reranker(model_name: str, device: str) -> Any:
    import torch
    from sentence_transformers import CrossEncoder

    dtype = torch.float16 if device == "cuda" else torch.float32
    return CrossEncoder(
        model_name, device=device, max_length=512, model_kwargs={"torch_dtype": dtype}
    )


def rerank_scores(
    query: str, texts: list[str], model_name: str, device: str, batch_size: int = 16
) -> list[float]:
    """Relevance score per text (higher = more relevant); bge rerankers output a logit."""
    if not texts:
        return []
    model = get_reranker(model_name, device)
    scores = model.predict([(query, t) for t in texts], batch_size=batch_size)
    return [float(s) for s in scores]


@lru_cache(maxsize=4)
def get_tokenizer(model_name: str) -> Any:
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(model_name)


def token_counter(model_name: str) -> Callable[[str], int]:
    """Counts tokens the way the embedder sees them (no special tokens)."""
    tok = get_tokenizer(model_name)

    def count(text: str) -> int:
        return len(tok.encode(text, add_special_tokens=False))

    return count


def embed(texts: list[str], model_name: str, device: str, batch_size: int = 16) -> np.ndarray:
    model = get_embedder(model_name, device)
    return model.encode(
        texts, batch_size=batch_size, normalize_embeddings=True, convert_to_numpy=True
    )
