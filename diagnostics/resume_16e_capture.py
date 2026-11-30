"""Observe sanitized API errors during an otherwise unchanged frozen resume.

Does not modify the request, retry policy, model, prompts, or scorer.
"""
import functools
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openai import APIStatusError
from openai.resources.responses import Responses
import evaluate_16e
from llm_provider import redact


def main():
    # Infrastructure readiness only; this is not a model/scorer change.
    with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=5) as response:
        models = json.load(response)
    if "qwen3-embedding:0.6b" not in {row["name"] for row in models["models"]}:
        raise RuntimeError("Required local embedding model is unavailable; no benchmark calls sent.")
    destination = ROOT / "diagnostics" / "api_error_16e.json"
    records = json.loads(destination.read_text(encoding="utf-8")) if destination.exists() else []
    original = Responses.create

    @functools.wraps(original)
    def observed(self, *args, **kwargs):
        try:
            return original(self, *args, **kwargs)
        except APIStatusError as error:
            body = error.body if isinstance(error.body, dict) else {}
            detail = body.get("error", body)
            detail = detail if isinstance(detail, dict) else {}
            record = {
                "at": datetime.now(timezone.utc).isoformat(),
                "http_status": error.status_code,
                "model": kwargs.get("model"),
                "text_format": kwargs.get("text"),
                "max_output_tokens": kwargs.get("max_output_tokens"),
                **{name: detail.get(name) for name in ("code", "param", "type", "message")},
            }
            record = redact(record, os.getenv("OPENAI_API_KEY", ""))
            # Also redact any key-like material unexpectedly echoed by the API.
            record = json.loads(re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", json.dumps(record)))
            records.append(record)
            destination.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            print("Sanitized API diagnostic:", json.dumps(record, ensure_ascii=False), flush=True)
            raise

    Responses.create = observed
    try:
        return evaluate_16e.main(["--live", "--resume"])
    finally:
        Responses.create = original


if __name__ == "__main__":
    raise SystemExit(main())
