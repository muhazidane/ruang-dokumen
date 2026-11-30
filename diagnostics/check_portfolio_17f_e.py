"""17F-E receipt: read-only source/data hashes; logical check on disposable copy."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DOCUMENTATION = ("README.md", "DEMO_GUIDE.md", "PORTFOLIO_NOTES.md", "SCREENSHOTS.md", "FINAL_PORTFOLIO_READINESS_17F_E.md")
SCREENSHOTS = ("17f_c_empty_desktop.png", "17f_b_answer_citation_desktop.png", "17f_c_restored_citations_desktop.png",
               "17f_b_document_management_desktop.png", "17f_d_process_desktop.png", "17f_d_generation_desktop.png", "17f_d_process_mobile.png")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    before = json.loads((ROOT / "diagnostics/portfolio_17f_e_before.json").read_text(encoding="utf-8"))["files"]
    changed = [name for name, old in before.items() if not (ROOT / name).is_file() or digest(ROOT / name) != old]
    assert changed == [".gitignore"], "Unexpected change to frozen preexisting files"
    for folder in ("documents", "chroma_data", "frontend"):
        actual = {p.relative_to(ROOT).as_posix(): digest(p) for p in (ROOT / folder).rglob("*") if p.is_file()}
        expected = {name: value for name, value in before.items() if name.startswith(folder + "/")}
        assert actual == expected, "Protected directory changed"

    import chromadb
    from chromadb.config import Settings
    import corpus_migration as migration
    from vector_store import COLLECTION_NAME
    with tempfile.TemporaryDirectory(prefix="portfolio-integrity-") as temporary:
        folder = Path(temporary)
        for name in ("documents", "chroma_data"):
            shutil.copytree(ROOT / name, folder / name)
        pdfs, expected = migration.scan_documents(folder / "documents")
        client = chromadb.PersistentClient(path=str(folder / "chroma_data"), settings=Settings(anonymized_telemetry=False))
        try:
            state = migration.snapshot(client.get_collection(COLLECTION_NAME, embedding_function=None), expected)
        finally:
            client.close()
        state.update(pdf_count=len(pdfs), page_count=sum(row["pages"] for row in pdfs.values()))
    previous = json.loads((ROOT / "diagnostics/explainability_17f_d_validation.json").read_text())["knowledge_base"]
    assert state == previous
    assert all(digest(ROOT / name) == value for name, value in before.items() if name != ".gitignore")

    from dotenv import dotenv_values
    configured = dict(dotenv_values(ROOT / ".env"))
    configured.update({key: value for key, value in os.environ.items() if any(word in key.upper() for word in ("ADMIN_TOKEN", "OPENAI_API_KEY"))})
    secrets = {value for key, value in configured.items() if value and any(word in key.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD"))}
    scanned = 0
    for path in ROOT.rglob("*"):
        if not path.is_file() or path == ROOT / ".env" or any(part in (".git", ".venv", "venv", "__pycache__", "node_modules") for part in path.relative_to(ROOT).parts):
            continue
        body = path.read_bytes()
        assert not any(secret.encode() in body or secret.encode("utf-16le") in body for secret in secrets), "Configured secret outside .env; inspect locally without printing it"
        scanned += 1
    ignore = (ROOT / ".gitignore").read_text().splitlines()
    assert all(pattern in ignore for pattern in (".env", ".env.*", "!.env.example", "__pycache__/", "chroma_data/"))
    broken = []
    for name in DOCUMENTATION:
        body = (ROOT / name).read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", body):
            # This check writes its own linked receipt at the end of the run.
            if (target != "diagnostics/portfolio_17f_e_validation.json"
                    and not target.startswith(("http:", "https:", "#"))
                    and not (ROOT / target.split("#")[0]).exists()):
                broken.append({"file": name, "target": target})
        assert not re.search(r"\bsk-[A-Za-z0-9_-]{30,}", body), "Potential hardcoded key in new documentation"
    assert not broken, "Broken local documentation link"
    screenshots = {}
    for name in SCREENSHOTS:
        data = (ROOT / "diagnostics" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        screenshots[name] = {"width": width, "height": height, "sha256": hashlib.sha256(data).hexdigest(), "fixture": True}
    historical = []
    for stage in ("16b", "16c", "16d_luna", "16e_full_luna", "16f_b_twohop", "17c1_adaptive_budget"):
        name = f"evaluation_v2_result_{stage}.json"
        row = json.loads((ROOT / name).read_text(encoding="utf-8"))
        assert row["status"] == "complete"
        historical.append({"file": name, "passed": row["passed"], "total": row["total"], "percent": round(100 * row["passed"] / row["total"], 2)})
    assert [row["passed"] for row in historical] == [29, 33, 39, 38, 35, 34]
    smoke = json.loads((ROOT / "diagnostics/portfolio_17f_e_smoke.json").read_text())
    assert smoke["python_smoke"] == {"checks": 8, "failures": 0, "errors": 0}
    assert smoke["frontend_existing_fixture_exit"] == 0
    assert all(row["exit_code"] == 0 for row in smoke["javascript_syntax"])
    frontend_log = (ROOT / "diagnostics/portfolio_17f_e_frontend_smoke.log").read_text(encoding="utf-8")
    assert re.search(r"\btests 125\b", frontend_log) and re.search(r"\bfail 0\b", frontend_log)
    receipt = {
        "stage": "17F-E", "changed_preexisting": changed, "preexisting_files": len(before),
        "checks": {"frozen_code_tests_frontend_and_env_identical": True, "active_pdf_chroma_bytes_identical": True,
                   "copied_database_logical_state_identical": True, "historical_artifacts_unchanged": True,
                   "documentation_local_links_valid": True, "safe_environment_example_exists": (ROOT / ".env.example").exists()},
        "knowledge_base": state, "historical_scores": historical, "screenshots": screenshots,
        "secret_audit": {"configured_values_present": bool(secrets), "files_scanned": scanned, "configured_secret_matches": 0,
                         "env_unchanged": True, "ignore_rules_prepared": True, "git_repository_present": (ROOT / ".git").exists(),
                         "limitation": "Configured-value byte scan plus visual review of selected screenshots; not an exhaustive OCR/history/credential audit."},
        "regression_baseline": {"stage": "17F-D", "python": 424, "frontend": 125, "transport": 5, "total": 554, "failed": 0, "rerun_full_suite": False},
        "smoke": {"python": 8, "frontend_existing": 125, "javascript_syntax": 4, "failed": 0},
        "logical_read": "temporary copy only; active SDK never opened", "live_ai_calls": 0, "benchmarks": 0,
        "reindex": False, "deployment": False,
    }
    (ROOT / "diagnostics/portfolio_17f_e_validation.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: receipt[key] for key in ("stage", "changed_preexisting", "checks", "secret_audit", "regression_baseline", "smoke")}, indent=2))


if __name__ == "__main__":
    main()
