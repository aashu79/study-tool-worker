import numpy as np
from sentence_transformers import SentenceTransformer
from app.config import settings

_model = None

def get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(settings.EMBED_MODEL_NAME)
    return _model

def embed_texts(texts: list[str]) -> list[list[float]]:
    m = get_model()
    vecs = m.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    if isinstance(vecs, np.ndarray):
        return vecs.astype("float32").tolist()
    return [list(map(float, v)) for v in vecs]

def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]
