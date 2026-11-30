"""Trace/integrity receipt; logical KB validation opens only a temporary copy."""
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
    before = json.loads((ROOT / "diagnostics/backend_diagnostics_17f_a_before.json").read_text())["files"]
    authorized = {"api.py", "rag_chat.py", "security.py", "runtime_config.py", "test_api.py",
                  "test_twohop_expansion.py", "test_production_packaging_17e_b.py"}
    changed = {name for name, value in before.items() if not (ROOT / name).is_file() or digest(ROOT / name) != value}
    assert changed == authorized, "Unexpected existing file delta"
    from diagnostics.verify_observation_17f_a import original_rag_source
    original_rag_source()
    delta = json.loads((ROOT / "diagnostics/backend_diagnostics_delta_17f_a.json").read_text())["files"]
    assert set(delta) == {"api.py", "rag_chat.py", "security.py", "runtime_config.py", "backend_diagnostics.py"}
    assert all(before.get(name) == row["before"] and digest(ROOT / name) == row["after"] for name, row in delta.items())
    import chromadb
    from chromadb.config import Settings
    import corpus_migration as migration
    from vector_store import COLLECTION_NAME
    with tempfile.TemporaryDirectory(prefix="diagnostics-integrity-") as temporary:
        stage = Path(temporary)
        for name in ("documents", "chroma_data"):
            shutil.copytree(ROOT / name, stage / name)
        files, expected = migration.scan_documents(stage / "documents")
        client = chromadb.PersistentClient(path=str(stage / "chroma_data"), settings=Settings(anonymized_telemetry=False))
        try:
            state = migration.snapshot(client.get_collection(COLLECTION_NAME, embedding_function=None), expected)
        finally:
            client.close()
        state.update(pdf_count=len(files), page_count=sum(row["pages"] for row in files.values()))
    old = json.loads((ROOT / "diagnostics/production_packaging_17e_b_validation.json").read_text())["knowledge_base"]
    assert state["sha256"] == old["sha256"]
    assert (state["pdf_count"], state["page_count"], state["record_count"], state["embedding_count"], state["dimensions"], state["unique_ids"]) == (10, 40, 80, 80, 1024, 80)
    from diagnostics.check_document_admin_17d1 import credential_scan
    secrets = credential_scan()
    checks = {
        "active_chroma_all_bytes_identical": all(digest(ROOT / name) == value for name, value in before.items() if name.startswith("chroma_data/")),
        "pdfs_and_all_other_protected_existing_files_identical": all(digest(ROOT / name) == value for name, value in before.items() if name not in authorized),
        "rag_ast_identical_without_observation": True,
        "logical_fingerprint_identical": state["sha256"] == old["sha256"],
        "no_configured_secret_leaks": secrets["configured_secret_matches"] == 0,
    }
    counts = {}
    for name in ("regression", "frontend", "transport"):
        text = (ROOT / f"diagnostics/backend_diagnostics_17f_a_{name}.log").read_text(encoding="utf-8")
        if name == "frontend":
            assert re.search(r"\bfail 0\b", text)
            counts[name] = int(re.search(r"\btests (\d+)", text)[1])
        else:
            assert text.strip().endswith("OK")
            counts[name] = int(re.search(r"Ran (\d+) tests", text)[1])
    checks["all_test_suites_pass"] = True
    assert all(checks.values()), "Integrity check failed"
    result = {"stage": "17F-A", "direction": "local portfolio demo, no deployment",
              "checks": checks, "preexisting_files": len(before), "changed_existing": sorted(changed),
              "knowledge_base": state, "logical_check": "temporary copy, active SDK never opened",
              "tests": {**counts, "total": sum(counts.values()), "failed": 0}, "secret_scan": secrets,
              "live_ai_calls": 0, "quality_benchmarks": 0, "deployment_performed": False}
    (ROOT / "diagnostics/backend_diagnostics_17f_a_validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
