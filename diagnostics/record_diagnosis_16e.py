"""Update diagnosis/audit only; no engine, manifest, dataset, or score edits."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import dotenv_values
import evaluate_16e as benchmark
from llm_provider import aggregate_usage

result_path = ROOT / "evaluation_v2_result_16e_full_luna.json"
report = json.loads(result_path.read_text(encoding="utf-8"))
manifest = json.loads(benchmark.MANIFEST.read_text(encoding="utf-8"))
assert report["total"] == 0 and not report["cases"]
assert benchmark.baseline.foundation_hashes() == manifest["foundation_sha256"]
assert all(report["integrity"].values())
for name in (result_path.name, benchmark.MANIFEST.name):
    copy = ROOT / "diagnostics" / ("frozen_before_transport_" + name)
    if not copy.exists():
        with copy.open("xb") as stream:
            stream.write((ROOT / name).read_bytes())
error = json.loads((ROOT / "diagnostics" / "api_error_16e.json").read_text(encoding="utf-8"))[-1]
probe = json.loads((ROOT / "diagnostics" / "json_capability_16e.json").read_text(encoding="utf-8"))
review_path = ROOT / "evaluation_v2_review_16e_full_luna.json"
review = json.loads(review_path.read_text(encoding="utf-8"))
review["failure_diagnosis"] = {
    "confirmed": error,
    "root_cause": "JSON mode requires the word json in input messages; the existing selector JSON instruction is only in instructions. JSON mode itself is supported, confirmed by a separate minimal probe.",
    "proposed_fix": "For verifier/evidence only, send the exact existing system and user texts as input messages, without adding, removing, or duplicating instructions. All other component payloads remain unchanged.",
    "state": "Patch prepared and mock-tested only. Frozen source and manifest have not been modified. Awaiting explicit authorization to amend the frozen transport.",
    "local_outage": "Five attempts stopped before retrieval/OpenAI because Ollama was unavailable. Full attempts archived separately in diagnostics/local_outage_16e_20261021.json; excluded from model scores.",
    "tests": {"candidate_mock_tests": 5, "passed": 5, "live_calls_in_tests": 0},
    "resume_attempts": 1,
}
review["usage"] = report["usage"]
review["usage_by_component"] = report["usage_by_component"]
review["diagnostic_probe_usage_separate"] = aggregate_usage(probe["requests"])
review["all_known_requests_including_probe"] = aggregate_usage(report["openai_requests"] + probe["requests"])
def known_cost(rows):
    usage = aggregate_usage(rows)
    return round(((usage["input_tokens"] - usage["cached_input_tokens"]) * .1
                  + usage["cached_input_tokens"] * .01 + usage["output_tokens"] * .5) / 1_000_000, 10)
review["estimated_cost"].update(generator=known_cost([r for r in report["openai_requests"] if r["phase"] in ("generation", "revision")]),
    known_subtotal=known_cost(report["openai_requests"]), diagnostic_probe_known=known_cost(probe["requests"]),
    known_subtotal_including_probe=known_cost(report["openai_requests"] + probe["requests"]))
review_path.write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")

secret = dotenv_values(ROOT / ".env").get("OPENAI_API_KEY", "")
paths = [path for path in (ROOT / "diagnostics").rglob("*") if path.is_file() and "__pycache__" not in str(path)]
paths += [result_path, review_path, ROOT / "MODEL_CEILING_16E.md"]
leaks = [str(path.relative_to(ROOT)) for path in paths if secret and secret.encode() in path.read_bytes()]
assert not leaks, "Credential scan failed"
audit = {"frozen_foundation_unchanged": True, "integrity": report["integrity"],
         "candidate_tests": "5/5 mock-only", "credential_scan_files": len(paths), "credential_leaks": leaks,
         "official_cases_scored": 0, "pending_cases": 55, "transport_patch_applied": False}
(ROOT / "diagnostics" / "resume_integrity_16e.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
print(json.dumps(audit, indent=2))
