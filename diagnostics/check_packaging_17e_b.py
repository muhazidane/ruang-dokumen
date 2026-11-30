"""Validate packaging on an isolated copy; never open active Chroma via SDK."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    before = json.loads((ROOT / "diagnostics/production_packaging_17e_b_before.json").read_text())["files"]
    delta = json.loads((ROOT / "diagnostics/production_packaging_delta_17e_b.json").read_text())["files"]
    authorized = {"api.py", "embedder.py", "pdf_reader.py", "rag_chat.py", "vector_store.py", "frontend/app.js",
                  "test_api.py", "test_twohop_expansion.py", "test_frontend_history.cjs"}
    changed = [name for name, value in before.items() if not (ROOT / name).is_file() or digest(ROOT / name) != value]
    assert set(changed) == authorized, "Unexpected preexisting file change"
    assert all(before.get(name.replace("\\", "/")) == row["before"] and digest(ROOT / name) == row["after"]
               for name, row in delta.items()), "Packaging delta no longer matches"
    # SDK operations ONLY on copy; source hashes checked again afterwards.
    import chromadb
    from chromadb.config import Settings
    import corpus_migration as migration
    from vector_store import COLLECTION_NAME
    with tempfile.TemporaryDirectory(prefix="packaging-validation-") as temporary:
        stage = Path(temporary)
        for name in ("documents", "chroma_data"):
            shutil.copytree(ROOT / name, stage / name)
        files, expected = migration.scan_documents(stage / "documents")
        client = chromadb.PersistentClient(path=str(stage / "chroma_data"), settings=Settings(anonymized_telemetry=False))
        try:
            collection = client.get_collection(COLLECTION_NAME, embedding_function=None)
            state = migration.snapshot(collection, expected)
        finally:
            client.close()
        state["pdf_count"] = len(files)
        state["page_count"] = sum(row["pages"] for row in files.values())
    old = json.loads((ROOT / "diagnostics/document_admin_validation_17d1.json").read_text())["knowledge_base"]
    assert state["sha256"] == old["sha256"]
    assert (state["pdf_count"], state["page_count"], state["record_count"], state["embedding_count"], state["dimensions"], state["unique_ids"]) == (10, 40, 80, 80, 1024, 80)
    from diagnostics.check_document_admin_17d1 import credential_scan
    secrets = credential_scan()
    groups = {
        "active_chroma_bytes": [name for name in before if name.startswith("chroma_data/")],
        "active_pdfs": [name for name in before if name.startswith("documents/")],
        "historical_artifacts_and_all_other_preexisting_files": [name for name in before if name not in authorized],
    }
    checks = {name: all(digest(ROOT / path) == before[path] for path in paths) for name, paths in groups.items()}
    checks.update(logical_fingerprint=state["sha256"] == old["sha256"],
                  only_authorized_preexisting_changes=set(changed) == authorized,
                  no_configured_secret_leaks=secrets["configured_secret_matches"] == 0)
    python_log = (ROOT / "diagnostics/packaging_17e_b_regression.log").read_text(encoding="utf-8")
    frontend_log = (ROOT / "diagnostics/packaging_17e_b_frontend.log").read_text(encoding="utf-8")
    transport_log = (ROOT / "diagnostics/packaging_17e_b_transport.log").read_text(encoding="utf-8")
    tests = {"python": int(re.search(r"Ran (\d+) tests", python_log)[1]),
             "frontend": int(re.search(r"\btests (\d+)", frontend_log)[1]),
             "transport": int(re.search(r"Ran (\d+) tests", transport_log)[1])}
    checks["recorded_test_suites_passed"] = (python_log.strip().endswith("OK") and transport_log.strip().endswith("OK")
                                            and re.search(r"\bfail 0\b", frontend_log) is not None)
    report = (ROOT / "PRODUCTION_PACKAGING_17E_B.md").read_text(encoding="utf-8")
    checks["report_21_sections"] = [int(n) for n in re.findall(r"^## (\d+)\.", report, re.M)] == list(range(1, 22))
    assert all(checks.values()), "Integrity check failed"
    result = {"stage": "17E-B", "checks": checks, "preexisting_files": len(before), "changed_preexisting": changed,
              "active_chroma_files_compared": len(groups["active_chroma_bytes"]), "knowledge_base": state,
              "logical_validation_location": "Temporary copy only; active DB never opened by SDK",
              "secret_scan": secrets, "live_ai_calls": 0, "benchmarks_run": 0,
              "deployment_performed": False,
              "automated_tests": {**tests, "total": sum(tests.values()), "failed": 0},
              "test_evidence": ["diagnostics/packaging_17e_b_regression.log", "diagnostics/packaging_17e_b_frontend.log",
                                "diagnostics/packaging_17e_b_transport.log"]}
    (ROOT / "diagnostics/production_packaging_17e_b_validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
