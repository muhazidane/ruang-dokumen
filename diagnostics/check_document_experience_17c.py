"""17C mock regressions and active-corpus integrity. No benchmark or live AI calls."""
import hashlib
import importlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def main():
    before = read("diagnostics/document_experience_preflight_17c.json")["files"]
    delta = read("diagnostics/document_experience_delta_17c.json")["files"]
    allowed = {"api.py", "document_ingestion.py", *(str(Path("frontend") / n) for n in ("documents.js", "index.html", "style.css"))}
    assert set(delta) == allowed
    assert all(before[name] == row["before"] and digest(name) == row["after"] for name, row in delta.items())
    changed_tests = {"test_api.py", "test_twohop_expansion.py", "test_document_upload.py", "test_frontend_documents.cjs"}
    protected = {name: value for name, value in before.items()
                 if name not in allowed | changed_tests and Path(name).parts[0] != "chroma_data"}
    assert all(digest(name) == value for name, value in protected.items())
    commands = [[sys.executable, "-m", "unittest", "discover", "-q"],
                ["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"],
                [sys.executable, "diagnostics/test_json_transport_candidate.py"]]
    outcomes = []
    with (ROOT / ".qa_document_experience_17c.log").open("w", encoding="utf-8") as log:
        for command in commands:
            result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
            outcomes.append({"command": command, "exit_code": result.returncode})
            print(f"{command[1]}: exit={result.returncode}", flush=True)
    assert all(row["exit_code"] == 0 for row in outcomes)
    assert all(digest(name) == value for name, value in protected.items())
    runner = importlib.import_module("diagnostics.16f_b.evaluate")
    state, frozen = read("corpus_twohop_preflight_16f_b.json"), read("corpus_twohop_manifest_16f_b.json")
    checks = runner.integrity(runner.baseline.rag_chat.buka_collection(), state, frozen)
    del checks["foundation"], checks["tests"]
    expected = {name: before[name] for name in runner.baseline.foundation_hashes()}
    expected.update({name: row["after"] for name, row in delta.items()})
    checks["only_authorized_document_runtime_delta"] = runner.baseline.foundation_hashes() == expected
    checks["all_other_preexisting_files_unchanged"] = all(digest(name) == value for name, value in protected.items())
    database_binary_delta = {name: {"before": value, "after": digest(name)} for name, value in before.items()
                             if Path(name).parts[0] == "chroma_data" and digest(name) != value}
    checks["official_16f_b_result_unchanged"] = digest("evaluation_v2_result_16f_b_twohop.json") == read("corpus_twohop_integrity_16f_b.json")["official_result_sha256"]
    assert all(checks.values()), checks
    result = {"stage": "17C", "commands": outcomes, "checks": checks, "production_delta": delta,
              "database_binary_delta": database_binary_delta,
              "knowledge_base": frozen["knowledge_base"], "live_ai_calls": 0, "benchmarks_run": 0}
    (ROOT / "diagnostics/document_experience_validation_17c.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"tests": "all passed", "integrity": checks}, indent=2))


if __name__ == "__main__":
    main()
