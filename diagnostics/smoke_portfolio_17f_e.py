"""Offline packaging smoke: existing fixtures, blocked sockets/active Chroma."""
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from diagnostics.local_demo_preflight_17f_e import check, MODELS


class PackagingSmoke(unittest.TestCase):
    def setUp(self):
        # Windows asyncio creates a local socketpair for its wakeup pipe.
        # Block service transports, allowing that internal TestClient mechanism.
        for name in ("socket.create_connection", "urllib.request.urlopen", "chromadb.PersistentClient"):
            blocker = patch(name, side_effect=AssertionError("Live network/active DB forbidden in packaging smoke"))
            blocker.start()
            self.addCleanup(blocker.stop)

    def corpus_fixture(self):
        temporary = tempfile.TemporaryDirectory(prefix="portfolio-smoke-")
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        docs, db = folder / "documents", folder / "chroma"
        docs.mkdir()
        db.mkdir()
        (docs / "fixture.pdf").write_bytes(b"%PDF-fixture-not-a-real-PDF")
        (db / "chroma.sqlite3").write_bytes(b"fixture-not-an-index")
        return SimpleNamespace(documents_dir=docs, chroma_dir=db, ollama_base_url="http://localhost:11434")

    def http_fixture(self):
        from test_backend_diagnostics_17f_a import HttpDiagnosticsTests
        fixture = HttpDiagnosticsTests()
        fixture.setUp()  # No lifespan: no real startup permission probe.
        self.addCleanup(fixture.doCleanups)
        return fixture

    def test_app_import_health_and_all_frontend_assets_without_pipeline(self):
        fixture = self.http_fixture()
        self.assertEqual(fixture.client.get("/health").json(), {"status": "ok"})
        response = fixture.client.get("/")
        self.assertEqual(response.status_code, 200)
        for name in ("style.css", "app.js", "documents.js", "conversations.js", "explainability.js"):
            self.assertIn("/static/" + name, response.text)
            self.assertEqual(fixture.client.get("/static/" + name).status_code, 200)
        fixture.db.assert_not_called()
        fixture.rag.assert_not_called()

    def test_mocked_rag_answer_citation_and_matching_diagnostic_trace(self):
        from test_backend_diagnostics_17f_a import ollama_response
        from test_robustness_14c import record, primary, collection_with
        import rag_chat
        fixture = self.http_fixture()
        row = record(text="Karyawan mendapat cuti tahunan 12 hari.")
        fixture.db.return_value = collection_with()
        fixture.db.return_value.count.return_value = 80
        fixture.rag.side_effect = rag_chat.jawab_pertanyaan
        with patch("query_router.cari_chunk", return_value=primary(row)), patch("rag_chat.urlopen", side_effect=[
            ollama_response("Cuti tahunan 12 hari."), ollama_response('{"evidence_ids":["A.pdf|1|1"]}')
        ]):
            response = fixture.chat("Berapa hari cuti tahunan?")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["sources"])
        trace = fixture.last()
        self.assertEqual(trace["request_id"], response.headers["x-request-id"])
        self.assertEqual(trace["generation"]["budget"], 384)
        self.assertEqual(trace["verification"]["status"], "skipped")

    def test_document_list_uses_mock_registry(self):
        fixture = self.http_fixture()
        with patch("api.daftar_dokumen", return_value={"documents": [{"source_file": "fixture.pdf", "page_count": 1, "chunk_count": 1}], "total": 1}):
            response = fixture.client.get("/documents")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["documents"][0]["source_file"], "fixture.pdf")
        fixture.db.assert_not_called()

    def test_preflight_offline_performs_no_metadata_call(self):
        config = self.corpus_fixture()
        with patch("urllib.request.urlopen", side_effect=AssertionError("network forbidden")):
            errors, warnings = check(config, ("http://127.0.0.1:8000",), offline=True,
                                     opener=lambda *a, **kw: self.fail("offline must not call metadata"))
        self.assertFalse(errors)
        self.assertTrue(warnings)

    def test_preflight_down_ollama_warning_does_not_expose_exception(self):
        def unavailable(*args, **kwargs):
            raise URLError("PRIVATE_FIXTURE_SECRET")
        errors, warnings = check(self.corpus_fixture(), ("http://127.0.0.1:8000",), opener=unavailable)
        self.assertFalse(errors)
        self.assertIn("Ollama", " ".join(warnings))
        self.assertNotIn("PRIVATE_FIXTURE_SECRET", " ".join(warnings))

    def test_preflight_checks_exact_models_via_metadata_only(self):
        config = self.corpus_fixture()
        payload = json.dumps({"models": [{"name": name} for name in MODELS]}).encode()
        with patch("urllib.request.urlopen", return_value=io.BytesIO(payload)) as opener:
            errors, warnings = check(config, ("http://127.0.0.1:8000",), opener=opener)
        self.assertEqual((errors, warnings), ([], []))
        opener.assert_called_once_with("http://localhost:11434/api/tags", timeout=3)
        errors, warnings = check(config, ("http://127.0.0.1:8000",), opener=lambda *a, **kw: io.BytesIO(b'{"models":[]}'))
        self.assertFalse(errors)
        self.assertIn("qwen3:4b-instruct", " ".join(warnings))

    def test_preflight_rejects_remote_host_wrong_origin_and_missing_data(self):
        config = self.corpus_fixture()
        config.ollama_base_url = "https://remote.invalid"
        config.chroma_dir = config.chroma_dir / "missing"
        errors, _ = check(config, (), opener=lambda *a, **kw: self.fail("must not call remote host"))
        self.assertEqual(len(errors), 3)

    def test_windows_helper_default_is_local_and_non_mutating(self):
        code = (ROOT / "run_local_demo.ps1").read_text(encoding="utf-8")
        for text in ("--host 127.0.0.1", "--workers 1", "--no-proxy-headers", "-CheckOnly", "-OfflineCheck", "finally", "$oldDiagnostics"):
            self.assertIn(text, code)
        for text in ("pip install", "ollama pull", "ollama serve", "Start-Process", "Stop-Process", "Set-ExecutionPolicy", "vector_store.py", "evaluate_"):
            self.assertNotIn(text, code)


def main():
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(PackagingSmoke))
    (ROOT / "diagnostics/portfolio_17f_e_python_smoke.log").write_text(stream.getvalue(), encoding="utf-8")
    outcomes = []
    for path in sorted((ROOT / "frontend").glob("*.js")):
        completed = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
        outcomes.append({"file": path.relative_to(ROOT).as_posix(), "exit_code": completed.returncode})
    frontend = subprocess.run(["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    (ROOT / "diagnostics/portfolio_17f_e_frontend_smoke.log").write_text(frontend.stdout + frontend.stderr, encoding="utf-8")
    report = {"mode": "OFFLINE_MOCK_ONLY", "python_smoke": {"checks": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)},
              "javascript_syntax": outcomes, "frontend_existing_fixture_exit": frontend.returncode,
              "live_ai_calls": 0, "benchmarks": 0, "active_chroma_opened": False,
              "note": "Existing 554 regression receipt remains separate; no new model quality measurement."}
    success = result.wasSuccessful() and all(row["exit_code"] == 0 for row in outcomes) and frontend.returncode == 0
    (ROOT / "diagnostics/portfolio_17f_e_smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(stream.getvalue())
    print(json.dumps(report, indent=2))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
