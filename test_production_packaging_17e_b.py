"""Packaging tests use mocks or temporary data; no live AI/active DB opens."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event, Lock
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from fastapi.testclient import TestClient
import api
from chat_capacity import ChatCapacity, BUSY_MESSAGE
from deploy.backup import create_backup, inventory
import embedder
import rag_chat
import runtime_config as config
import service_readiness as readiness


class ConfigTests(unittest.TestCase):
    def test_rag_source_changes_are_exactly_config_import_and_constant_only(self):
        before = json.loads((config.PROJECT_ROOT / "diagnostics/production_packaging_17e_b_before.json").read_text())["files"]
        replacements = {
            "rag_chat.py": ('OLLAMA_URL = RUNTIME_CONFIG.ollama_base_url + "/api/generate"', 'OLLAMA_URL = "http://localhost:11434/api/generate"'),
            "embedder.py": ('OLLAMA_URL = RUNTIME_CONFIG.ollama_base_url + "/api/embed"', 'OLLAMA_URL = "http://localhost:11434/api/embed"'),
            "pdf_reader.py": ('DOCUMENTS_FOLDER = RUNTIME_CONFIG.documents_dir', 'DOCUMENTS_FOLDER = Path(__file__).resolve().parent / "documents"'),
            "vector_store.py": ('CHROMA_FOLDER = RUNTIME_CONFIG.chroma_dir', 'CHROMA_FOLDER = Path(__file__).resolve().parent / "chroma_data"'),
        }
        for name, (new, old) in replacements.items():
            source = (config.PROJECT_ROOT / name).read_text(encoding="utf-8")
            if name == "rag_chat.py":
                from diagnostics.verify_observation_17f_a import original_rag_source
                source = original_rag_source()  # Assert observation-only delta first.
            self.assertEqual(source.count(new), 1)
            original = source.replace("from runtime_config import RUNTIME_CONFIG\n", "").replace(new, old)
            # Frozen Windows source may have CRLF; content must match exactly.
            candidates = (original, original.replace("\n", "\r\n"))
            self.assertIn(before[name], [hashlib.sha256(text.encode()).hexdigest() for text in candidates], name)

    def test_development_defaults_and_models_unchanged(self):
        with patch.dict(os.environ, {}, clear=True):
            settings = config.RuntimeConfig.from_environment()
        self.assertEqual(settings.documents_dir, config.PROJECT_ROOT / "documents")
        self.assertEqual(settings.chroma_dir, config.PROJECT_ROOT / "chroma_data")
        self.assertEqual(settings.ollama_base_url, "http://localhost:11434")
        self.assertEqual(settings.max_concurrent_chats, 1)
        self.assertEqual(embedder.MODEL, "qwen3-embedding:0.6b")
        self.assertEqual(rag_chat.MODEL_JAWABAN, "qwen3:4b-instruct")

    def test_relative_paths_anchor_to_project_not_cwd(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"DOCUMENTS_DIR": "relative-pdf", "CHROMA_DIR": "relative-db"}, clear=True):
            old = Path.cwd()
            try:
                os.chdir(folder)
                settings = config.RuntimeConfig.from_environment()
            finally:
                os.chdir(old)
        self.assertEqual(settings.documents_dir, config.PROJECT_ROOT / "relative-pdf")
        self.assertEqual(settings.chroma_dir, config.PROJECT_ROOT / "relative-db")

    def test_custom_paths_and_endpoint_consumed_at_import_without_windows_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            docs, db = Path(folder) / "pdf", Path(folder) / "db"
            docs.mkdir(); db.mkdir()
            env = {**os.environ, "DOCUMENTS_DIR": str(docs), "CHROMA_DIR": str(db),
                   "OLLAMA_BASE_URL": "http://127.0.0.1:12345/", "PYTHONDONTWRITEBYTECODE": "1"}
            code = "import pdf_reader,vector_store,embedder,rag_chat,json; print(json.dumps([str(pdf_reader.DOCUMENTS_FOLDER),str(vector_store.CHROMA_FOLDER),embedder.OLLAMA_URL,rag_chat.OLLAMA_URL]))"
            result = subprocess.run([sys.executable, "-c", code], cwd=config.PROJECT_ROOT, env=env,
                                    capture_output=True, text=True, timeout=30, check=True)
            self.assertEqual(json.loads(result.stdout), [str(docs.resolve()), str(db.resolve()),
                "http://127.0.0.1:12345/api/embed", "http://127.0.0.1:12345/api/generate"])
            self.assertEqual(list(db.iterdir()), [])  # Import never builds a DB.

    def test_invalid_config_never_echoes_value(self):
        for key, value in (("DOCUMENTS_DIR", ""), ("CHROMA_DIR", "\x00"),
                           ("OLLAMA_BASE_URL", "http://user:SECRET@example.com"),
                           ("OLLAMA_BASE_URL", "http://0.0.0.0:11434"),
                           ("OLLAMA_BASE_URL", "http://localhost:0"),
                           ("OLLAMA_BASE_URL", "http://localhost/path"),
                           ("OLLAMA_BASE_URL", "file:///SECRET"),
                           ("MAX_CONCURRENT_CHATS", "0"), ("MAX_CONCURRENT_CHATS", "17"),
                           ("MAX_CONCURRENT_CHATS", "SECRET")):
            with self.subTest(key=key, value=value), patch.object(config.os, "environ", {key: value}):
                with self.assertRaises(ValueError) as caught:
                    config.RuntimeConfig.from_environment()
                self.assertNotIn("SECRET", str(caught.exception))

    def test_custom_paths_use_real_temporary_pdf_and_existing_collection(self):
        import chromadb
        from chromadb.config import Settings
        from test_document_upload import make_pdf
        from vector_store import COLLECTION_NAME
        with tempfile.TemporaryDirectory() as folder:
            docs, db = Path(folder) / "pdf", Path(folder) / "index"
            docs.mkdir()
            (docs / "A.pdf").write_bytes(make_pdf(["Portable document."]))
            client = chromadb.PersistentClient(path=str(db), settings=Settings(anonymized_telemetry=False))
            collection = client.create_collection(COLLECTION_NAME, embedding_function=None)
            collection.add(ids=["A.pdf|1|1"], documents=["Portable document."], embeddings=[[0.1, 0.2]],
                           metadatas=[{"source_file": "A.pdf", "page_number": 1, "chunk_number": 1}])
            client.close()
            env = {**os.environ, "DOCUMENTS_DIR": str(docs), "CHROMA_DIR": str(db)}
            code = ("from pdf_reader import cari_pdf,baca_pdf; from retriever import buka_collection; "
                    "assert len(cari_pdf())==1; assert 'Portable document.' in baca_pdf(cari_pdf()[0])[0]; "
                    "assert buka_collection().count()==1; print('temporary-storage-ok')")
            result = subprocess.run([sys.executable, "-c", code], cwd=config.PROJECT_ROOT, env=env,
                                    capture_output=True, text=True, check=True, timeout=30)
            self.assertEqual(result.stdout.strip(), "temporary-storage-ok")

    def test_data_directories_cannot_overlap(self):
        with patch.dict(os.environ, {"DOCUMENTS_DIR": "data", "CHROMA_DIR": "data/db"}, clear=True):
            with self.assertRaises(ValueError):
                config.RuntimeConfig.from_environment()

    def test_startup_write_probe_and_missing_directory_fail_without_creating_db(self):
        with tempfile.TemporaryDirectory() as folder:
            docs, db = Path(folder) / "docs", Path(folder) / "db"
            settings = config.RuntimeConfig(docs, db)
            with self.assertRaisesRegex(ValueError, "DOCUMENTS_DIR"):
                settings.validate_directories()
            self.assertFalse(docs.exists())
            docs.mkdir(); db.mkdir()
            settings.validate_directories()
            self.assertEqual(list(docs.iterdir()), [])
            self.assertEqual(list(db.iterdir()), [])
            with patch("runtime_config.tempfile.TemporaryFile", side_effect=PermissionError("SECRET path")):
                with self.assertRaises(ValueError) as caught:
                    settings.validate_directories()
            self.assertNotIn("SECRET", str(caught.exception))

    def test_configurable_maximum(self):
        with patch.dict(os.environ, {"MAX_CONCURRENT_CHATS": "2"}, clear=True):
            self.assertEqual(config.RuntimeConfig.from_environment().max_concurrent_chats, 2)


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        docs, db = Path(self.root.name) / "docs", Path(self.root.name) / "db"
        docs.mkdir(); db.mkdir()
        self.config = config.RuntimeConfig(docs, db)
        self.collection = MagicMock()
        self.collection.count.return_value = 80
        self.open_db = MagicMock(return_value=self.collection)
        self.response = MagicMock()
        self.response.__enter__.return_value.read.return_value = json.dumps({"models": [
            {"name": model} for model in readiness.REQUIRED_MODELS]}).encode()

    def test_ready_success_only_get_tags_no_inference(self):
        with patch("service_readiness.urlopen", return_value=self.response) as request, \
             patch("embedder.buat_embedding") as embed, patch("rag_chat.minta_generation") as generate:
            readiness.check_readiness(self.open_db, self.config)
        req = request.call_args.args[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.full_url, "http://localhost:11434/api/tags")
        self.assertEqual(request.call_args.kwargs["timeout"], 3)
        embed.assert_not_called(); generate.assert_not_called()

    def test_ollama_unavailable(self):
        with patch("service_readiness.urlopen", side_effect=URLError("SECRET")):
            with self.assertRaises(URLError):
                readiness.check_readiness(self.open_db, self.config)

    def test_each_model_missing(self):
        for remaining in readiness.REQUIRED_MODELS:
            self.response.__enter__.return_value.read.return_value = json.dumps({"models": [{"name": remaining}]}).encode()
            with patch("service_readiness.urlopen", return_value=self.response), self.assertRaises(ValueError):
                readiness.check_readiness(self.open_db, self.config)

    def test_chroma_unavailable_or_empty_skips_ollama(self):
        for error in (FileNotFoundError("SECRET"), None):
            self.open_db.side_effect = error
            self.collection.count.return_value = 0
            with patch("service_readiness.urlopen") as network, self.assertRaises((ValueError, FileNotFoundError)):
                readiness.check_readiness(self.open_db, self.config)
            network.assert_not_called()

    def test_missing_storage_skips_chroma(self):
        self.config.documents_dir.rmdir()
        with self.assertRaises(OSError):
            readiness.check_readiness(self.open_db, self.config)
        self.open_db.assert_not_called()

    def test_malformed_or_excessive_metadata_fails(self):
        for data in (b"not JSON", b"{}", b"x" * (1024 * 1024 + 1)):
            self.response.__enter__.return_value.read.return_value = data
            with patch("service_readiness.urlopen", return_value=self.response), self.assertRaises((ValueError, KeyError)):
                readiness.check_readiness(self.open_db, self.config)

    def test_http_liveness_and_ready_success_with_lifespan(self):
        with patch("api.RUNTIME_CONFIG", self.config), patch("api.check_readiness") as check, TestClient(api.app) as client:
            self.assertTrue(api.app.state.initialized)
            self.assertEqual(client.get("/health").json(), {"status": "ok"})
            self.assertEqual(client.get("/ready").json(), {"status": "ready"})
            check.assert_called_once_with(api.buka_collection)
        self.assertFalse(api.app.state.initialized)

    def test_http_dependency_failure_safe_logs_and_health_stays_live(self):
        for error in (URLError("SECRET /private/path"), ValueError("SECRET model"), OSError("SECRET DB")):
            with patch("api.RUNTIME_CONFIG", self.config), patch("api.check_readiness", side_effect=error), TestClient(api.app) as client:
                with self.assertLogs(api.logger, level="WARNING") as logs:
                    response = client.get("/ready")
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "SERVICE_NOT_READY")
                self.assertEqual(response.headers["x-request-id"], response.json()["request_id"])
                self.assertNotIn("SECRET", response.text + str(logs.output))
                self.assertNotIn("/private", response.text + str(logs.output))
                self.assertEqual(client.get("/health").status_code, 200)

    def test_not_initialized_safe_unavailable(self):
        with patch.object(api.app.state, "initialized", False), patch("api.check_readiness") as check:
            client = TestClient(api.app)  # No lifespan: deliberately not initialized.
            self.addCleanup(client.close)
            self.assertEqual(client.get("/ready").status_code, 503)
            check.assert_not_called()

    def test_startup_invalid_storage_prevents_initialized(self):
        with patch.object(api.app.state, "initialized", False), patch("api.RUNTIME_CONFIG") as settings:
            settings.validate_directories.side_effect = ValueError("DOCUMENTS_DIR invalid")
            with self.assertRaisesRegex(ValueError, "DOCUMENTS_DIR"), TestClient(api.app):
                pass
            self.assertFalse(api.app.state.initialized)


class CapacityTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)
        self.addCleanup(self.client.close)
        self.patcher("api.app.state.rate_limiter", new=api.InMemoryRateLimiter())
        self.patcher("api.app.state.security_settings", new=replace(api.app.state.security_settings, rate_limit_chat=1000))
        self.guard = self.patcher("api.app.state.chat_capacity", new=ChatCapacity(1))
        self.db = self.patcher("api.buka_collection", return_value=MagicMock())
        self.db.return_value.count.return_value = 80
        self.rag = self.patcher("api.jawab_pertanyaan", return_value={"answer": "Final.", "sources": []})

    def patcher(self, name, **kwargs):
        patcher = patch(name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def post(self):
        return self.client.post("/chat", json={"question": "Pertanyaan."})

    def test_busy_is_immediate_safe_and_does_not_open_db_or_rag(self):
        self.assertTrue(self.guard.acquire())
        try:
            response = self.post()
        finally:
            self.guard.release()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "SERVICE_BUSY")
        self.assertEqual(response.json()["detail"], BUSY_MESSAGE)
        self.assertEqual(response.headers["retry-after"], "3")
        self.assertEqual(response.headers["x-request-id"], response.json()["request_id"])
        self.db.assert_not_called(); self.rag.assert_not_called()

    def test_slot_released_on_success_and_known_exceptions_including_timeout(self):
        for error, status in ((None, 200), (TimeoutError("SECRET"), 504), (ValueError("SECRET"), 502), (URLError("SECRET"), 503)):
            self.rag.side_effect = error
            response = self.post()
            self.assertEqual(response.status_code, status)
            self.assertNotIn("SECRET", response.text)
            self.assertTrue(self.guard.acquire())
            self.guard.release()
        self.rag.side_effect = None
        self.assertEqual(self.post().status_code, 200)

    def test_slot_released_on_db_failure(self):
        self.db.side_effect = FileNotFoundError("SECRET")
        self.assertEqual(self.post().status_code, 503)
        self.assertTrue(self.guard.acquire()); self.guard.release()

    def test_slot_released_on_unexpected_exception(self):
        self.rag.side_effect = RuntimeError("SECRET")
        self.assertEqual(self.post().status_code, 500)
        self.assertTrue(self.guard.acquire()); self.guard.release()

    def test_concurrent_chat_never_exceeds_limit_and_overflow_does_not_wait(self):
        guard = ChatCapacity(2)
        active, maximum = [0], [0]
        lock, two_entered, release = Lock(), Event(), Event()
        def slow(*args, **kwargs):
            with lock:
                active[0] += 1
                maximum[0] = max(maximum[0], active[0])
                if active[0] == 2:
                    two_entered.set()
            try:
                if not release.wait(5):
                    raise TimeoutError()
                return {"answer": "Final.", "sources": []}
            finally:
                with lock:
                    active[0] -= 1
        with patch.object(api.app.state, "chat_capacity", guard), patch("api.jawab_pertanyaan", side_effect=slow), ThreadPoolExecutor(max_workers=3) as pool:
            pending = [pool.submit(self.post) for _ in range(2)]
            try:
                self.assertTrue(two_entered.wait(5))
                overflow = pool.submit(self.post).result(timeout=3)
                self.assertEqual(overflow.status_code, 503)
                self.assertEqual(overflow.json()["code"], "SERVICE_BUSY")
            finally:
                release.set()
            self.assertEqual([job.result(timeout=5).status_code for job in pending], [200, 200])
        self.assertEqual(maximum[0], 2)
        self.assertTrue(guard.acquire()); self.assertTrue(guard.acquire())
        guard.release(); guard.release()


class BackupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.docs, self.db, self.output = (self.root / name for name in ("docs", "db", "backups"))
        self.docs.mkdir(); self.db.mkdir()
        (self.docs / "A.pdf").write_bytes(b"%PDF-fixture")
        (self.db / "chroma.sqlite3").write_bytes(b"fixture-db")

    def test_backup_requires_offline_attestation(self):
        with self.assertRaises(ValueError):
            create_backup(self.docs, self.db, self.output)
        self.assertFalse(self.output.exists())

    def test_matching_snapshot_hashes_without_secret_or_mutating_sources(self):
        before = inventory(self.docs), inventory(self.db)
        (self.root / ".env").write_text("SECRET", encoding="utf-8")
        target = create_backup(self.docs, self.db, self.output, confirmed_offline=True)
        manifest = json.loads((target / "manifest.json").read_text())
        self.assertEqual(manifest["files"], {"documents": before[0], "chroma": before[1]})
        self.assertEqual((inventory(target / "documents"), inventory(target / "chroma")), before)
        self.assertEqual((inventory(self.docs), inventory(self.db)), before)
        self.assertNotIn("SECRET", (target / "manifest.json").read_text())
        self.assertFalse((target / ".env").exists())

    def test_separate_output_and_no_overwrite(self):
        with self.assertRaises(ValueError):
            create_backup(self.docs, self.db, self.docs / "backup", confirmed_offline=True)
        first = create_backup(self.docs, self.db, self.output, confirmed_offline=True)
        second = create_backup(self.docs, self.db, self.output, confirmed_offline=True)
        self.assertNotEqual(first, second)
        self.assertTrue(first.exists())

    def test_staging_or_secret_file_rejected(self):
        for name in (".env", "temporary.txt"):
            path = self.docs / name
            path.write_text("SECRET", encoding="utf-8")
            with self.assertRaises(ValueError):
                create_backup(self.docs, self.db, self.output, confirmed_offline=True)
            path.unlink()

    def test_copy_failure_leaves_no_success_snapshot(self):
        with patch("deploy.backup.shutil.copytree", side_effect=OSError("disk full")), self.assertRaises(OSError):
            create_backup(self.docs, self.db, self.output, confirmed_offline=True)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_detects_source_changes_and_discards_snapshot(self):
        import shutil
        original = shutil.copytree
        def change(source, target):
            result = original(source, target)
            (source / "A.pdf").write_bytes(b"changed")
            return result
        with patch("deploy.backup.shutil.copytree", side_effect=change), self.assertRaises(ValueError):
            create_backup(self.docs, self.db, self.output, confirmed_offline=True)
        self.assertEqual(list(self.output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
