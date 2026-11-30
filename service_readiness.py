"""Lightweight availability checks: no embedding, generation or index creation."""
import json
from urllib.request import Request, urlopen

from runtime_config import RUNTIME_CONFIG

REQUIRED_MODELS = ("qwen3:4b-instruct", "qwen3-embedding:0.6b")


def check_readiness(open_collection, config=RUNTIME_CONFIG):
    if not config.directories_accessible():
        raise OSError("Persistent storage unavailable")
    collection = open_collection()  # Existing collection only; never ingestion.
    if collection.count() <= 0:
        raise ValueError("Collection unavailable")
    request = Request(config.ollama_base_url + "/api/tags", method="GET")
    with urlopen(request, timeout=3) as response:
        raw = response.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Model metadata unavailable")
    data = json.loads(raw)
    models = {model.get("name") for model in data["models"] if isinstance(model, dict)}
    if not set(REQUIRED_MODELS) <= models:
        raise ValueError("Required model unavailable")
