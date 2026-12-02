"""Offline BGE-small embeddings using pinned files and the ONNX CPU runtime."""

from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
from threading import Lock

_MODEL_FILES = {
    "model.onnx": "828e1496d7fabb79cfa4dcd84fa38625c0d3d21da474a00f08db0f559940cf35",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}
MODEL_FINGERPRINT = ":".join(_MODEL_FILES.values()) + ":cls-normalized-v1"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class PolicyEmbedder:
    def __init__(self, directory: Path):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ort.disable_telemetry_events()
        for name, expected in _MODEL_FILES.items():
            with (directory / name).open("rb") as artifact:
                if file_digest(artifact, "sha256").hexdigest() != expected:
                    raise ValueError(f"Unexpected BGE-small artifact digest for {name}")
        self._np = np
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(
            str(directory / "model.onnx"), sess_options=options, providers=["CPUExecutionProvider"],
        )
        self._tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self._lock = Lock()

    def _encode(self, text: str) -> tuple[float, ...]:
        np = self._np
        encoding = self._tokenizer.encode(text)
        if not 1 <= len(encoding.ids) <= 512:
            raise ValueError("BGE-small text exceeds its token limit")
        inputs = {
            "input_ids": np.asarray([encoding.ids], dtype=np.int64),
            "attention_mask": np.asarray([encoding.attention_mask], dtype=np.int64),
            "token_type_ids": np.asarray([encoding.type_ids], dtype=np.int64),
        }
        with self._lock:
            vector = self._session.run(["last_hidden_state"], inputs)[0][0, 0]
        magnitude = float(np.linalg.norm(vector))
        if vector.shape != (384,) or not np.isfinite(magnitude) or magnitude <= 0:
            raise ValueError("BGE-small returned an invalid embedding")
        return tuple((vector / magnitude).tolist())

    @lru_cache(maxsize=512)
    def passage(self, text: str) -> tuple[float, ...]:
        return self._encode(text)

    def query(self, text: str) -> tuple[float, ...]:
        return self._encode(QUERY_PREFIX + text)
