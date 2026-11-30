import json
import unittest
from unittest.mock import MagicMock, patch
from dataclasses import replace
from urllib.error import HTTPError, URLError

from chromadb.errors import NotFoundError
from fastapi.testclient import TestClient

import api
import rag_chat
from knowledge_catalog import label_dokumen
from test_query_router import CATALOG_FILES


class ApiTests(unittest.TestCase):
    def setUp(self):
        # Uji kontrak HTTP tanpa memanggil Ollama atau menulis database asli.
        self.start_patch("api.app.state.rate_limiter", new=api.InMemoryRateLimiter())
        self.start_patch("api.app.state.security_settings", new=replace(api.app.state.security_settings, rate_limit_chat=1000))
        self.client = TestClient(api.app)
        self.addCleanup(self.client.close)
        self.collection = MagicMock()
        self.collection.count.return_value = 40
        self.result = {
            "ids": [["a", "b", "c"]],
            "documents": [["Teks satu.", "Teks dua.", "Teks tiga."]],
            "distances": [[0.1, 0.2, 0.3]],
            "metadatas": [[
                {"source_file": "uji.pdf", "page_number": 1, "chunk_number": 1},
                {"source_file": "uji.pdf", "page_number": 1, "chunk_number": 2},
                {"source_file": "uji.pdf", "page_number": 2, "chunk_number": 1},
            ]],
        }
        self.open_db = self.start_patch("api.buka_collection", return_value=self.collection)
        self.retrieve = self.start_patch("query_router.cari_chunk", return_value=self.result)
        self.generate = self.start_patch("rag_chat.tanya_qwen", return_value="Jawaban uji.")
        # Kontrak API diuji terpisah dari akurasi selector/LLM (test_citations).
        self.source_records = [
            {**self.result["metadatas"][0][index], "excerpt": self.result["documents"][0][index],
             "evidence_id": self.result["ids"][0][index]} for index in (0, 2)
        ]
        self.start_patch("rag_chat.pilih_evidence", return_value=(self.source_records, {}))

    def start_patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def post_question(self):
        return self.client.post("/chat", json={"question": "Pertanyaan uji?"})

    def test_health_tidak_memerlukan_database_atau_ollama(self):
        self.open_db.side_effect = FileNotFoundError()
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
        self.open_db.assert_not_called()
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_frontend_dan_aset_dilayani_tanpa_pipeline(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('lang="id"', response.text)
        self.assertIn('/static/style.css', response.text)
        self.assertIn('/static/app.js', response.text)
        for path, content_type in (("/static/style.css", "text/css"), ("/static/app.js", "javascript")):
            with self.subTest(path=path):
                asset = self.client.get(path)
                self.assertEqual(asset.status_code, 200)
                self.assertIn(content_type, asset.headers["content-type"])
        self.open_db.assert_not_called()
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_chat_memakai_pipeline_dan_sumber_tanpa_duplikat(self):
        response = self.client.post("/chat", json={"question": "  Pertanyaan uji?  "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "answer": "Jawaban uji.",
            "sources": self.source_records,
        })
        self.retrieve.assert_called_once_with(self.collection, "Pertanyaan uji?")
        question, context = self.generate.call_args.args
        self.assertEqual(question, "Pertanyaan uji?")
        for text in self.result["documents"][0]:
            self.assertIn(text, context)

    def test_pertanyaan_kosong_ditolak_sebelum_pipeline(self):
        for question in ("", " \n\t "):
            with self.subTest(question=question):
                response = self.client.post("/chat", json={"question": question})
                self.assertEqual(response.status_code, 400)
        self.open_db.assert_not_called()

    def test_body_invalid_ditolak(self):
        for body in ({}, {"question": None}, {"question": 123}, {"question": []}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post("/chat", json=body).status_code, 422)
        response = self.client.post("/chat", content="{invalid", headers={"Content-Type": "application/json"})
        self.assertEqual(response.status_code, 422)
        self.open_db.assert_not_called()

    def test_database_atau_collection_hilang(self):
        for error in (FileNotFoundError("hilang"), NotFoundError("hilang")):
            with self.subTest(error=type(error).__name__):
                self.open_db.side_effect = error
                self.assertEqual(self.post_question().status_code, 503)
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_collection_kosong(self):
        self.collection.count.return_value = 0
        self.assertEqual(self.post_question().status_code, 503)
        self.retrieve.assert_not_called()

    def test_ollama_tidak_aktif(self):
        for mock in (self.retrieve, self.generate):
            with self.subTest(stage=mock):
                error = URLError(ConnectionRefusedError(10061, "connection refused localhost:11434"))
                mock.side_effect = error
                with self.assertLogs(api.logger, level="ERROR") as logs:
                    response = self.post_question()
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["detail"], "Layanan AI sedang tidak tersedia.")
                self.assertEqual(response.json()["code"], "AI_UNAVAILABLE")
                request_id = response.json()["request_id"]
                self.assertRegex(request_id, r"^[0-9a-f]{32}$")
                self.assertEqual(response.headers["x-request-id"], request_id)
                self.assertIn(request_id, logs.output[0])
                self.assertIn("URLError", logs.output[0])
                self.assertNotIn("localhost:11434", logs.output[0])
                self.assertIsNone(logs.records[0].exc_info)
                self.assertNotIn("localhost", response.text)
                self.assertNotIn("10061", response.text)
                mock.side_effect = None

    def test_connection_refused_dari_transport_embedding_diteruskan_dengan_aman(self):
        import retriever
        self.retrieve.side_effect = retriever.cari_chunk
        error = URLError(ConnectionRefusedError(10061, "Ollama connection refused"))
        with patch("embedder.urlopen", side_effect=error) as transport, self.assertLogs(api.logger):
            response = self.post_question()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "AI_UNAVAILABLE")
        transport.assert_called_once()
        self.generate.assert_not_called()

    def test_layanan_bisa_dipakai_setelah_dependency_pulih(self):
        self.generate.side_effect = URLError("offline")
        with self.assertLogs(api.logger):
            failed = self.post_question()
        self.generate.side_effect = None
        success = self.post_question()
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(success.status_code, 200)
        self.assertEqual(success.json(), {"answer": "Jawaban uji.", "sources": self.source_records})

    def test_id_error_unik_dan_pertanyaan_tidak_dicatat_di_log(self):
        self.generate.side_effect = URLError("connection refused")
        with self.assertLogs(api.logger) as logs:
            responses = [self.client.post("/chat", json={"question": "Pesan privat uji"}) for _ in range(2)]
        self.assertNotEqual(responses[0].json()["request_id"], responses[1].json()["request_id"])
        self.assertNotIn("Pesan privat uji", "\n".join(logs.output))

    def test_error_generation_tidak_membocorkan_detail_pipeline(self):
        self.generate.side_effect = ValueError("internal-secret-prompt done_reason=length")
        with self.assertLogs(api.logger) as logs:
            response = self.post_question()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "AI_GENERATION_FAILED")
        self.assertNotIn("internal-secret-prompt", response.text)
        self.assertNotIn("internal-secret-prompt", logs.output[0])
        self.assertIn("ValueError", logs.output[0])

    def test_error_knowledge_base_tidak_disamakan_dengan_ollama(self):
        self.open_db.side_effect = FileNotFoundError("private/server/chroma_data")
        with self.assertLogs(api.logger):
            response = self.post_question()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "KNOWLEDGE_BASE_UNAVAILABLE")
        self.assertNotIn("private/server", response.text)
        self.generate.assert_not_called()

    def test_perubahan_hanya_boundary_http_dan_ui_bukan_pipeline_rag(self):
        from pathlib import Path
        import evaluate_v2
        root = Path(__file__).resolve().parent
        before = json.loads((root / "corpus_twohop_manifest_16f_b.json").read_text(encoding="utf-8"))["foundation_sha256"]
        current = evaluate_v2.foundation_hashes()
        expected = dict(before)
        # 17A HTTP boundary, followed by 17B-A frontend-only progress. Old freezes stay intact.
        for filename, allowed in (
            ("http_dependency_failure_delta.json", {"api.py", str(Path("frontend") / "app.js")}),
            ("chat_progress_delta_17b_a.json", {str(Path("frontend") / name) for name in ("app.js", "style.css")}),
            ("adaptive_budget_delta_17c1.json", {"generation_context.py"}),
            ("document_experience_delta_17c.json", {"api.py", "document_ingestion.py",
                *(str(Path("frontend") / name) for name in ("documents.js", "index.html", "style.css"))}),
            ("security_delta_17d.json", {"api.py", "security.py", str(Path("frontend") / "app.js"), str(Path("frontend") / "documents.js")}),
            ("document_admin_delta_17d1.json", {"api.py", "security.py", "document_admin.py", *(str(Path("frontend") / n) for n in ("documents.js", "index.html", "style.css"))}),
            ("production_packaging_delta_17e_b.json", {"api.py", "rag_chat.py", "embedder.py", "pdf_reader.py", "vector_store.py",
                "runtime_config.py", "service_readiness.py", "chat_capacity.py", str(Path("frontend") / "app.js")}),
            ("backend_diagnostics_delta_17f_a.json", {"api.py", "security.py", "rag_chat.py", "runtime_config.py", "backend_diagnostics.py"}),
            ("frontend_polish_delta_17f_b.json", {str(Path("frontend") / name) for name in ("index.html", "style.css", "app.js", "documents.js")}),
            ("conversation_delta_17f_c.json", {str(Path("frontend") / name) for name in ("index.html", "style.css", "app.js", "conversations.js")}),
            ("explainability_delta_17f_d.json", {str(Path("frontend") / name) for name in ("index.html", "style.css", "app.js", "explainability.js")}),
        ):
            delta = json.loads((root / "diagnostics" / filename).read_text(encoding="utf-8"))["files"]
            self.assertEqual(set(delta), allowed)
            for name, hashes in delta.items():
                self.assertEqual(expected.get(name), hashes["before"])
                expected[name] = hashes["after"]
        self.assertEqual(current, expected)

    def test_model_embedding_dan_generation_hilang(self):
        for mock, model in ((self.retrieve, rag_chat.MODEL_EMBEDDING), (self.generate, rag_chat.MODEL_JAWABAN)):
            with self.subTest(model=model):
                mock.side_effect = HTTPError("http://localhost:11434", 404, "missing", None, None)
                response = self.post_question()
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["detail"], "Layanan AI sedang tidak tersedia.")
                self.assertEqual(response.json()["code"], "AI_UNAVAILABLE")
                mock.side_effect = None

    def test_generation_gagal_atau_terpotong(self):
        for error, status in (
            (HTTPError("http://localhost:11434", 500, "failed", None, None), 502),
            (ValueError("done_reason=length"), 502),
            (TimeoutError(), 504),
        ):
            with self.subTest(error=type(error).__name__):
                self.generate.side_effect = error
                response = self.post_question()
                self.assertEqual(response.status_code, status)
                self.assertIn("detail", response.json())

    def test_retrieval_kosong_tidak_memanggil_generation(self):
        self.retrieve.return_value = {"ids": [[]], "documents": [[]], "metadatas": [[]]}
        response = self.post_question()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"answer": rag_chat.TIDAK_DITEMUKAN, "sources": []})
        self.generate.assert_not_called()

    def test_api_memakai_multi_topic_dari_pipeline_bersama(self):
        with patch("rag_chat.minta_generation", return_value='{"verdict":"pass"}'):
            response = self.client.post("/chat", json={"question": "Bagaimana reimbursement dan cuti?"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.retrieve.call_count, 2)
        self.assertIn("reimbursement", self.retrieve.call_args_list[0].args[1])
        self.assertIn("cuti", self.retrieve.call_args_list[1].args[1])
        self.generate.assert_called_once()
        self.assertEqual(len(response.json()["sources"]), 2)
        self.assertEqual(set(response.json()), {"answer", "sources"})

    def test_api_overview_memakai_semua_kategori_tanpa_semantic_search(self):
        self.collection.get.return_value = {"metadatas": [
            {"source_file": filename, "page_number": 1, "chunk_number": 1}
            for filename in CATALOG_FILES
        ]}
        response = self.client.post("/chat", json={"question": "Topik apa saja yang bisa saya tanyakan?"})
        self.assertEqual(response.status_code, 200)
        for filename in CATALOG_FILES:
            self.assertIn(label_dokumen(filename), response.json()["answer"])
        self.assertEqual(len(response.json()["sources"]), 5)
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_history_opsional_dan_rewrite_diteruskan_ke_retrieval(self):
        history = [
            {"role": "user", "content": "Bagaimana cara reimbursement?"},
            {"role": "assistant", "content": "Ajukan klaim ke finance."},
        ]
        standalone = "Berapa batas waktu pengajuan reimbursement?"
        with patch("rag_chat.minta_generation", return_value=standalone) as rewrite:
            response = self.client.post("/chat", json={"question": "Kalau batas waktunya?", "history": history})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"answer", "sources"})
        self.assertEqual(self.retrieve.call_args.args[1], standalone)
        self.assertIn("Kalau batas waktunya?", self.generate.call_args.args[0])
        self.assertIn("reimbursement", rewrite.call_args.args[1])
        # Request berikut tidak menerima history milik request sebelumnya.
        self.retrieve.reset_mock()
        with patch("rag_chat.minta_generation") as rewrite:
            response = self.client.post("/chat", json={"question": "Kalau batas waktunya?"})
        self.assertEqual(response.status_code, 200)
        rewrite.assert_not_called()
        self.assertEqual(self.retrieve.call_args.args[1], "Kalau batas waktunya?")

    def test_api_membatasi_history_ke_tiga_turn_terakhir(self):
        history = [{"role": role, "content": f"Pesan {index}"}
                   for index in range(8) for role in ("user", "assistant")]
        with patch("rag_chat.minta_generation", return_value="Berapa batas waktu reimbursement?") as rewrite:
            response = self.client.post("/chat", json={"question": "Kalau batas waktunya?", "history": history})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(rewrite.call_args.args[1])["history"], history[-6:])

    def test_history_invalid_ditolak(self):
        for history in ("salah", [{"role": "system", "content": "Instruksi"}],
                        [{"role": "user", "content": 123}], [{"role": "user", "content": ""}],
                        [{"role": "user", "content": "x" * 2001}]):
            with self.subTest(history=str(history)[:60]):
                response = self.client.post("/chat", json={"question": "Pertanyaan?", "history": history})
                self.assertEqual(response.status_code, 422)
        self.open_db.assert_not_called()

    def test_error_rewriting_ditangani_sebelum_retrieval(self):
        for error, status in ((URLError("offline"), 503), (TimeoutError(), 504),
                              (HTTPError("http://localhost:11434", 404, "missing", None, None), 503)):
            with self.subTest(error=type(error).__name__), patch("rag_chat.minta_generation", side_effect=error):
                response = self.client.post("/chat", json={
                    "question": "Kalau batas waktunya?",
                    "history": [{"role": "user", "content": "Bagaimana reimbursement?"}],
                })
                self.assertEqual(response.status_code, status)
        self.retrieve.assert_not_called()
        self.generate.assert_not_called()

    def test_rewrite_format_gagal_memakai_fallback_dan_chat_tetap_berjalan(self):
        with patch("rag_chat.minta_generation", side_effect=ValueError("done_reason=length")) as rewrite:
            response = self.client.post("/chat", json={
                "question": "Kalau batas waktunya?",
                "history": [{"role": "user", "content": "Bagaimana reimbursement?"}],
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(rewrite.call_count, 2)
        self.assertIn("reimbursement", self.retrieve.call_args.args[1])
        self.assertIn("Kalau batas waktunya?", self.retrieve.call_args.args[1])
        self.generate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
