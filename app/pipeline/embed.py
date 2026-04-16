import logging
import threading

import numpy as np
from sentence_transformers import SentenceTransformer
from app.config import settings

_model = None
_model_lock = threading.Lock()
logger = logging.getLogger("rag-worker")


def _load_model() -> SentenceTransformer:
    # Force a full weight load to avoid meta-tensor initialization failures on
    # drifting torch/transformers/accelerate combinations.
    return SentenceTransformer(
        settings.EMBED_MODEL_NAME,
        device=settings.EMBED_DEVICE,
        model_kwargs={"low_cpu_mem_usage": False},
    )


def get_model() -> SentenceTransformer:
    global _model
    if _model is not None:
        return _model

    with _model_lock:
        if _model is None:
            logger.info(
                "Loading embedding model %s on %s",
                settings.EMBED_MODEL_NAME,
                settings.EMBED_DEVICE,
            )
            _model = _load_model()
    return _model


def warmup_model() -> None:
    get_model()


def embed_texts(texts: list[str]) -> list[list[float]]:
    m = get_model()
    vecs = m.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    if isinstance(vecs, np.ndarray):
        return vecs.astype("float32").tolist()
    return [list(map(float, v)) for v in vecs]

def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]
