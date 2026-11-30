"""Tests first, then a new manifest; no live API calls in this preparation."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evaluate_16e as benchmark
from llm_provider import ACTIVE_GENERATOR

parser = argparse.ArgumentParser()
parser.add_argument("--freeze", action="store_true")
args = parser.parse_args()
archive = ROOT / "diagnostics" / "16e_failed_transport_20261021"
old = json.loads((archive / benchmark.MANIFEST.name).read_text(encoding="utf-8"))
before = json.loads(benchmark.PREFLIGHT.read_text(encoding="utf-8"))
foundation = benchmark.baseline.foundation_hashes()
changes = [name for name in set(foundation) | set(old["foundation_sha256"])
           if foundation.get(name) != old["foundation_sha256"].get(name)]
assert changes == ["llm_provider.py"], changes
assert not benchmark.OUTPUT.exists(), "Fresh run must not reuse a result."
frozen = {**old, "foundation_sha256": foundation}
collection = benchmark.baseline.rag_chat.buka_collection()
_, expected = benchmark.migration.scan_documents(ROOT / "documents", 10)
checks = benchmark.integrity(collection, expected, before, frozen)
assert all(checks.values()), checks
state_path = ROOT / "diagnostics" / "transport_tests_16e.json"
if not args.freeze:
    commands = [[sys.executable, "-m", "unittest", "discover", "-q"],
                ["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"],
                [sys.executable, "diagnostics/test_json_transport_candidate.py"]]
    outcomes = []
    with (ROOT / ".qa_16e_transport_tests.log").open("w", encoding="utf-8") as stream:
        for command in commands:
            print("Running:", " ".join(command), flush=True)
            outcome = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
            outcomes.append({"command": command, "exit_code": outcome.returncode})
            print("Exit:", outcome.returncode, flush=True)
    after = benchmark.integrity(collection, expected, before, frozen)
    assert all(after.values()), after
    result = {"commands": outcomes, "before": checks, "after": after,
              "foundation_sha256": foundation, "runtime_default_model": benchmark.baseline.rag_chat.MODEL_JAWABAN,
              "provider_scope_default_is_none": ACTIVE_GENERATOR.get() is None,
              "only_runtime_file_changed": changes, "official_run_started": False}
    state_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    assert all(item["exit_code"] == 0 for item in outcomes), "Tests failed; do not freeze or run live."
    print("All test commands passed; integrity unchanged.")
else:
    result = json.loads(state_path.read_text(encoding="utf-8"))
    assert result["foundation_sha256"] == foundation
    assert all(item["exit_code"] == 0 for item in result["commands"])
    assert all(result["after"].values())
    with benchmark.MANIFEST.open("x", encoding="utf-8") as stream:
        json.dump(frozen, stream, ensure_ascii=False, indent=2)
    amendment = {"authorized_at": "2026-10-21", "authorization": "User authorized transport-only repair and a fresh 55-case benchmark after tests, a new manifest and new preflight.",
                 "old_manifest_archive": str((archive / benchmark.MANIFEST.name).relative_to(ROOT)),
                 "new_manifest": benchmark.MANIFEST.name,
                 "old_adapter_sha256": old["foundation_sha256"]["llm_provider.py"],
                 "new_adapter_sha256": foundation["llm_provider.py"],
                 "new_manifest_sha256": hashlib.sha256(benchmark.MANIFEST.read_bytes()).hexdigest(),
                 "changed_runtime_files": changes,
                 "transport": {"verifier": "input=[system message, user message]", "evidence": "input=[system message, user message]"},
                 "all_other_manifest_fields_identical": {k: v for k, v in frozen.items() if k != "foundation_sha256"} == {k: v for k, v in old.items() if k != "foundation_sha256"},
                 "new_run_reuses_no_prior_cases_requests_or_preflight": True, "integrity_before_run": checks}
    (ROOT / "corpus_full_luna_transport_amendment_16e.json").write_text(json.dumps(amendment, indent=2), encoding="utf-8")
    print("New manifest frozen. No live calls sent; old failed run is diagnostic only.")
