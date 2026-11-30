"""One fresh official run after approved transport patch; no partial-run reuse."""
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
from embedder import buat_embedding
from llm_provider import redact


class Tee:
    def __init__(self, console, log):
        self.console, self.log = console, log
    def write(self, value):
        self.console.write(value)
        self.log.write(value)
    def flush(self):
        self.console.flush()
        self.log.flush()


def main():
    assert not evaluate_16e.OUTPUT.exists(), "Fresh run only; do not overwrite/reuse any result."
    frozen = json.loads(evaluate_16e.MANIFEST.read_text(encoding="utf-8"))
    assert evaluate_16e.baseline.foundation_hashes() == frozen["foundation_sha256"]
    with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=10) as response:
        models = json.load(response)
    assert "qwen3-embedding:0.6b" in {row["name"] for row in models["models"]}
    vector = buat_embedding("Pemeriksaan kesiapan embedding lokal.")
    assert len(vector) == 1024
    print("Local embedding ready, dimension=1024; fresh official preflight follows.", flush=True)
    original = Responses.create
    @functools.wraps(original)
    def observed(self, *args, **kwargs):
        try:
            return original(self, *args, **kwargs)
        except APIStatusError as error:
            body = error.body if isinstance(error.body, dict) else {}
            detail = body.get("error", body)
            detail = detail if isinstance(detail, dict) else {}
            record = {"at": datetime.now(timezone.utc).isoformat(), "http_status": error.status_code,
                      "model": kwargs.get("model"), "max_output_tokens": kwargs.get("max_output_tokens"),
                      **{key: detail.get(key) for key in ("code", "param", "type", "message")}}
            record = redact(record, os.getenv("OPENAI_API_KEY", ""))
            record = json.loads(re.sub(r"sk-[A-Za-z0-9_-]+", "[REDACTED]", json.dumps(record)))
            path = ROOT / "diagnostics" / "api_error_16e_official.json"
            records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            records.append(record)
            path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
            print("Sanitized API diagnostic:", json.dumps(record, ensure_ascii=False), flush=True)
            raise
    Responses.create = observed
    console = sys.stdout
    try:
        with (ROOT / ".qa_16e_official_evaluation.log").open("x", encoding="utf-8") as log:
            sys.stdout = Tee(console, log)
            return evaluate_16e.main(["--live"])  # fresh preflight, no --resume
    finally:
        sys.stdout = console
        Responses.create = original


if __name__ == "__main__":
    raise SystemExit(main())
