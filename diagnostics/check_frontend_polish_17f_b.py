"""Offline receipt. Active KB is hashed only; SDK opens a temporary copy."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    before = json.loads((ROOT / "diagnostics/frontend_polish_17f_b_before.json").read_text())["files"]
    frontend = {f"frontend/{name}" for name in ("index.html", "style.css", "app.js", "documents.js")}
    authorized = frontend | {"test_frontend_history.cjs", "test_frontend_documents.cjs", "test_api.py", "test_twohop_expansion.py"}
    changed = {name for name, value in before.items() if not (ROOT / name).is_file() or digest(ROOT / name) != value}
    assert changed == authorized, "Unexpected existing file delta"
    delta = json.loads((ROOT / "diagnostics/frontend_polish_delta_17f_b.json").read_text())["files"]
    assert set(delta) == {str(Path(name)) for name in frontend}
    assert all(row["before"] == before[Path(name).as_posix()] and row["after"] == digest(ROOT / name) for name, row in delta.items())
    for folder in ("documents", "chroma_data"):
        actual = {p.relative_to(ROOT).as_posix(): digest(p) for p in (ROOT / folder).rglob("*") if p.is_file()}
        expected = {name: value for name, value in before.items() if name.startswith(folder + "/")}
        assert actual == expected, "Active knowledge base file/byte delta"

    import chromadb
    from chromadb.config import Settings
    import corpus_migration as migration
    from vector_store import COLLECTION_NAME
    with tempfile.TemporaryDirectory(prefix="frontend-integrity-") as temporary:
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
    old = json.loads((ROOT / "diagnostics/backend_diagnostics_17f_a_validation.json").read_text())["knowledge_base"]
    assert state["sha256"] == old["sha256"]
    assert (state["pdf_count"], state["page_count"], state["record_count"], state["embedding_count"], state["dimensions"], state["unique_ids"]) == (10, 40, 80, 80, 1024, 80)
    # Recheck after temporary SDK read: active store has not been opened/mutated.
    assert all(digest(ROOT / name) == value for name, value in before.items() if name not in authorized)

    counts = {}
    runs = json.loads((ROOT / "diagnostics/frontend_polish_17f_b_test_runs.json").read_text())
    assert all(row["exit_code"] == 0 for row in runs)
    for name in ("regression", "frontend", "transport"):
        log = (ROOT / f"diagnostics/frontend_polish_17f_b_{name}.log").read_text(encoding="utf-8")
        if name == "frontend":
            assert re.search(r"\bfail 0\b", log)
            counts[name] = int(re.search(r"\btests (\d+)", log)[1])
        else:
            assert log.strip().endswith("OK")
            counts[name] = int(re.search(r"Ran (\d+) tests", log)[1])
    assert counts == {"regression": 424, "frontend": 64, "transport": 5}

    screenshots = {}
    for path in sorted((ROOT / "diagnostics").glob("17f_b_*.png")):
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        screenshots[path.name] = dict(zip(("width", "height"), struct.unpack(">II", data[16:24])))
    from diagnostics.check_document_admin_17d1 import credential_scan
    secrets = credential_scan()
    result = {
        "stage": "17F-B", "changed_existing": sorted(changed), "preexisting_files": len(before),
        "checks": {"all_other_existing_files_identical": True, "backend_runtime_identical": True,
                   "active_pdf_and_chroma_trees_identical": True, "logical_fingerprint_identical": True,
                   "all_regressions_pass": True, "configured_secret_matches": 0},
        "knowledge_base": state, "logical_check": "temporary copy only; no active SDK open",
        "tests": {**counts, "total": sum(counts.values()), "failed": 0, "added": 8},
        "screenshots": screenshots, "secret_scan": secrets,
        "live_ai_calls": 0, "quality_benchmarks": 0, "reindex": False, "deployment": False,
    }
    (ROOT / "diagnostics/frontend_polish_17f_b_validation.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
