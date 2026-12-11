"""Central paths and version for the production model artifact."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = PROJECT_ROOT / "models"

MODEL_VERSION = "v5"
MODEL_PATH = MODELS_DIR / f"{MODEL_VERSION}.pkl"
METADATA_PATH = MODELS_DIR / f"{MODEL_VERSION}_metadata.json"
