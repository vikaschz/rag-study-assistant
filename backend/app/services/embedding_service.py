from threading import RLock

import numpy as np

from app.config import get_settings


def query_input(query: str) -> str:
    if get_settings().embedding_model.lower() == "baai/bge-small-en-v1.5":
        return "Represent this sentence for searching relevant passages: " + query
    return query


def _load_model(model_name: str):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name, device="cpu")


class EmbeddingService:
    def __init__(self) -> None:
        self._lock = RLock()
        self._model = None
        self._model_name = None

    @property
    def model(self):
        model_name = get_settings().embedding_model
        with self._lock:
            if self._model is None or self._model_name != model_name:
                self._model = _load_model(model_name)
                self._model_name = model_name
            return self._model

    @property
    def dimension(self) -> int:
        model = self.model
        get_dimension = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
        dimension = get_dimension()
        if not isinstance(dimension, int) or dimension <= 0:
            raise ValueError("The embedding model does not report a valid vector dimension")
        return dimension

    def _tokenizer(self):
        tokenizer = self.model.tokenizer
        if not tokenizer.is_fast:
            raise ValueError("The embedding model must use a fast tokenizer with character offsets")
        return tokenizer

    @property
    def token_limit(self) -> int:
        with self._lock:
            return self.model.max_seq_length - self._tokenizer().num_special_tokens_to_add(pair=False)

    def tokenize(self, text: str, **kwargs):
        # Fast tokenizers change their padding and truncation settings during calls.
        with self._lock:
            return self._tokenizer()(text, **kwargs)

    def embed(self, texts: list[str]) -> np.ndarray:
        if any(not item.strip() for item in texts):
            raise ValueError("Cannot embed blank text")
        dimension = self.dimension
        if not texts:
            return np.empty((0, dimension), dtype=np.float32)
        with self._lock:
            encoded = self.model.encode(
                texts, batch_size=get_settings().embedding_batch_size,
                convert_to_numpy=True, show_progress_bar=False,
            )
        vectors = np.asarray(encoded, dtype=np.float32)
        if vectors.shape != (len(texts), dimension) or not np.isfinite(vectors).all():
            raise ValueError("The embedding model returned invalid vectors")
        norms = np.linalg.norm(vectors.astype(np.float64), axis=1)
        if np.any(norms == 0):
            raise ValueError("The embedding model returned a zero vector")
        return np.ascontiguousarray(vectors / norms[:, None], dtype=np.float32)


embedding_service = EmbeddingService()
