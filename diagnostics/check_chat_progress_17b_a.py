"""17B-A regression and read-only integrity; no live AI or benchmark calls."""
import importlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def main():
    before = read("diagnostics/chat_progress_preflight_17b_a.json")
    delta = read("diagnostics/chat_progress_delta_17b_a.json")["files"]
    runner = importlib.import_module("diagnostics.16f_b.evaluate")
    allowed = {str(Path("frontend") / name) for name in ("app.js", "style.css")}
    assert set(delta) == allowed
    expected = dict(before["foundation"])
    for name, hashes in delta.items():
        assert hashes["before"] == expected[name]
        expected[name] = hashes["after"]
    assert runner.baseline.foundation_hashes() == expected

    commands = [
        [sys.executable, "-m", "unittest", "discover", "-q"],
        ["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"],
        [sys.executable, "diagnostics/test_json_transport_candidate.py"],
    ]
    outcomes = []
    with (ROOT / ".qa_chat_progress_17b_a.log").open("w", encoding="utf-8") as log:
        for command in commands:
            result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            outcomes.append({"command": command, "exit_code": result.returncode})
            print(f"{command[1]}: exit={result.returncode}", flush=True)
    assert all(row["exit_code"] == 0 for row in outcomes)

    frozen, state = read("corpus_twohop_manifest_16f_b.json"), read("corpus_twohop_preflight_16f_b.json")
    collection = runner.baseline.rag_chat.buka_collection()
    checks = runner.integrity(collection, state, frozen)
    del checks["foundation"], checks["tests"]  # Those predate the authorized 17A/17B-A changes.
    checks["only_frontend_runtime_delta_since_17a"] = runner.baseline.foundation_hashes() == expected
    checks["backend_17a_unchanged"] = runner.migration.digest(ROOT / "api.py") == before["foundation"]["api.py"]
    checks["all_preexisting_reports_and_diagnostics_unchanged"] = all(
        runner.migration.digest(ROOT / name) == digest for name, digest in before["protected"].items())
    checks["official_16f_b_result_unchanged"] = (
        runner.migration.digest(ROOT / "evaluation_v2_result_16f_b_twohop.json")
        == read("corpus_twohop_integrity_16f_b.json")["official_result_sha256"])
    assert all(checks.values()), checks
    receipt = {"stage": "17B-A", "commands": outcomes, "checks": checks, "frontend_delta": delta,
               "knowledge_base": frozen["knowledge_base"], "live_ai_calls": 0, "benchmarks_run": 0}
    (ROOT / "diagnostics/chat_progress_validation_17b_a.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"tests": "all passed", "integrity": checks}, indent=2))


if __name__ == "__main__":
    main()
