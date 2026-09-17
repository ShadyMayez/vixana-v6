import logging
import numpy as np
from typing import Optional

logger = logging.getLogger("VixanaEmbedder")

class VixanaEmbedder:
    """Lazy-loaded sentence-transformer wrapper with CPU-pinning to avoid GPU eviction conflicts."""
    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self._model = None

    @property
    def model(self):
        if self._model is None:
            # Lazy import to avoid loading costs unless memory system is active
            from sentence_transformers import SentenceTransformer
            # Force CPU to preserve VRAM for Ollama/TabPFN; prefer local cache to eliminate HF Hub network warnings
            try:
                self._model = SentenceTransformer(self.model_name, device="cpu", local_files_only=True)
            except Exception:
                self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def embed_text(self, text: str) -> Optional[np.ndarray]:
        """Generate a 384-dimensional float32 vector embedding of fingerprint text.
        
        Returns None on any network, missing package, or load failure to trigger metadata fallback.
        """
        try:
            embedding = self.model.encode(text, convert_to_numpy=True)
            return embedding.astype(np.float32)
        except Exception as exc:
            logger.warning("[VixanaEmbedder] SentenceTransformer encoding failed: %s. Fallback to metadata matching.", exc)
            return None

def build_dataset_fingerprint_text(
    rows: int,
    cols: int,
    task_type: str,
    class_ratio: float,
    missing_ratio: float,
    num_numeric: int,
    num_categorical: int,
    dominant_issue: str = ""
) -> str:
    """Format structured dataset statistics into a standard descriptive text block."""
    parts = [
        f"Dataset properties summary:",
        f"Rows: {rows}",
        f"Columns: {cols}",
        f"Task Type: {task_type}",
        f"Class Ratio (Imbalance): {class_ratio:.4f}",
        f"Missing Values Ratio: {missing_ratio:.4f}",
        f"Numeric Columns: {num_numeric}",
        f"Categorical Columns: {num_categorical}",
    ]
    if dominant_issue:
        parts.append(f"Dominant Issue: {dominant_issue}")
    return "\n".join(parts)
