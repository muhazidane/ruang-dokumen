"""Mock/unit checks and read-only integrity; never starts services or benchmarks."""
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
    commands = [
        [sys.executable, "-m", "unittest", "discover", "-q"],
        ["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"],
        [sys.executable, "diagnostics/test_json_transport_candidate.py"],
    ]
    outcomes = []
    # Capture child stderr directly, avoiding PowerShell NativeCommandError wrapping.
    with (ROOT / ".qa_dependency_failure_checks.log").open("w", encoding="utf-8") as log:
        for command in commands:
            result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            outcomes.append({"command": command, "exit_code": result.returncode})
            print(f"{command[1]}: exit={result.returncode}", flush=True)
    assert all(row["exit_code"] == 0 for row in outcomes)

    runner = importlib.import_module("diagnostics.16f_b.evaluate")
    frozen, state = read("corpus_twohop_manifest_16f_b.json"), read("corpus_twohop_preflight_16f_b.json")
    delta = read("diagnostics/http_dependency_failure_delta.json")["files"]
    current = runner.baseline.foundation_hashes()
    checks = runner.integrity(runner.baseline.rag_chat.buka_collection(), state, frozen)
    # Current HTTP/UI and unit tests intentionally postdate the old benchmark freeze.
    del checks["foundation"], checks["tests"]
    checks["only_authorized_http_ui_runtime_delta"] = (
        {key for key in current if current[key] != frozen["foundation_sha256"][key]} == set(delta)
        and all(current[key] == value["after"] and frozen["foundation_sha256"][key] == value["before"]
                for key, value in delta.items())
    )
    checks["official_16f_b_result_unchanged"] = (
        runner.migration.digest(ROOT / "evaluation_v2_result_16f_b_twohop.json")
        == read("corpus_twohop_integrity_16f_b.json")["official_result_sha256"]
    )
    checks["old_manifest_unchanged"] = frozen == read("evaluation_v2_result_16f_b_twohop.json")["frozen"]
    assert all(checks.values()), checks
    receipt = {"commands": outcomes, "checks": checks, "runtime_delta": delta,
               "knowledge_base": frozen["knowledge_base"], "live_ai_calls": 0, "benchmarks_run": 0}
    (ROOT / "diagnostics/http_dependency_failure_validation.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"tests": "all passed", "integrity": checks}, indent=2))


if __name__ == "__main__":
    main()
