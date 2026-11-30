"""One minimal JSON-mode capability probe, separate from benchmark scoring."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
from openai import APIStatusError
from llm_provider import FULL_LUNA, OpenAIProvider, OpenAISettings, redact


def main():
    path = ROOT / "diagnostics" / "json_capability_16e.json"
    if path.exists():
        raise RuntimeError("Diagnostic already exists; do not repeat the call.")
    load_dotenv(ROOT / ".env", override=False)
    settings = OpenAISettings.from_environment()
    provider = OpenAIProvider(settings, mode=FULL_LUNA)
    original = provider.client.responses.create
    diagnostic = {"purpose": "Minimal JSON-mode compatibility probe, separate from official benchmark and scoring"}
    def observed(**kwargs):
        try:
            return original(**kwargs)
        except APIStatusError as error:
            body = error.body if isinstance(error.body, dict) else {}
            detail = body.get("error", body)
            detail = detail if isinstance(detail, dict) else {}
            diagnostic["error"] = {"http_status": error.status_code,
                                   **{key: detail.get(key) for key in ("code", "param", "type", "message")}}
            raise
    provider.client.responses.create = observed
    try:
        diagnostic["output"] = provider.generate('Keluarkan HANYA JSON {"ok":true}.', "JSON", 32, "evidence")
    except ValueError as error:
        diagnostic["stopped"] = str(error)
    finally:
        diagnostic["requests"] = provider.requests
        diagnostic = redact(diagnostic, settings.api_key)
        with path.open("x", encoding="utf-8") as stream:
            json.dump(diagnostic, stream, ensure_ascii=False, indent=2)
        print(json.dumps(diagnostic, ensure_ascii=False), flush=True)
        provider.close()


if __name__ == "__main__":
    main()
