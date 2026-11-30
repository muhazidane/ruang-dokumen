"""Metadata/timing/http diagnostics: mocks only, no live AI or active DB open."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
import tempfile
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from fastapi.testclient import TestClient
import api
import backend_diagnostics as diagnostics
import rag_chat
from runtime_config import RuntimeConfig
from test_robustness_14c import record, primary, collection_with


def ollama_response(text, tokens=12):
    response = MagicMock()
    response.__enter__.return_value = response
    response.read.return_value = json.dumps({"done": True, "done_reason": "stop", "response": text,
        "eval_count": tokens, "prompt_eval_count": 123, "model": "qwen3:4b-instruct"}).encode()
    return response


class PipelineTraceTests(unittest.TestCase):
    def setUp(self):
        self.row = record(text="Karyawan mendapat cuti tahunan 12 hari.")
        self.collection = collection_with()
        self.trace = diagnostics.ChatDiagnosticTrace("unit-request")
        token = diagnostics.ACTIVE_TRACE.set(self.trace)
        self.addCleanup(diagnostics.ACTIVE_TRACE.reset, token)
        self.patches = []
        self.patch("query_router.cari_chunk", return_value=primary(self.row))
        self.patch("backend_diagnostics.logger.info")

    def patch(self, name, **kwargs):
        item = patch(name, **kwargs)
        self.addCleanup(item.stop)
        return item.start()

    def run_chat(self, outputs=None, question="Berapa hari cuti tahunan?", history=None):
        outputs = outputs or ["Cuti tahunan 12 hari.", '{"evidence_ids":["A.pdf|1|1"]}']
        http = self.patch("rag_chat.urlopen", side_effect=[ollama_response(text) for text in outputs])
        result = rag_chat.jawab_pertanyaan(question, self.collection, history=history)
        self.trace.finish(200)
        return result, self.trace.snapshot(), http

    def test_success_metadata_route_counts_budget_actual_usage_and_timing(self):
        result, trace, http = self.run_chat()
        self.assertEqual(result["answer"], "Cuti tahunan 12 hari.")
        self.assertEqual(trace["route"], {"query_type": "single_topic", "topics": ["cuti"], "topic_count": 1, "subquery_count": 1})
        self.assertEqual(trace["retrieval"]["primary_chunks"], 1)
        self.assertEqual(trace["context"], {"chunks": 1, "source_count": 1})
        self.assertEqual(trace["generation"]["budget"], 384)
        self.assertEqual(trace["generation"]["eval_count"], 12)
        self.assertEqual(trace["generation"]["prompt_eval_count"], 123)
        self.assertEqual(trace["generation"]["done_reason"], "stop")
        self.assertEqual(trace["evidence"], {"status": "selected", "candidates": 1, "selected": 1, "fallback_used": False})
        for stage in ("routing", "retrieval", "context", "context_preparation", "generation", "evidence", "total"):
            self.assertGreaterEqual(trace["timing_ms"][stage], 0)
        self.assertGreaterEqual(trace["timing_ms"]["total"], trace["timing_ms"]["generation"])
        self.assertEqual(http.call_count, 2)

    def test_skipped_verifier_and_rewrite_have_no_fake_model_timing(self):
        _, trace, _ = self.run_chat()
        self.assertEqual(trace["verification"]["status"], "skipped")
        self.assertFalse(trace["rewrite"]["used"])
        for stage in ("rewrite", "verification", "revision"):
            self.assertNotIn(stage, trace["timing_ms"])

    def test_verifier_pass_has_actual_verification_timing_no_revision(self):
        _, trace, _ = self.run_chat(["Cuti tahunan 12 hari.", '{"verdict":"pass"}', '{"evidence_ids":["A.pdf|1|1"]}'], "Benarkah cuti tahunan 30 hari?")
        self.assertEqual(trace["verification"]["status"], "pass")
        self.assertIn("verification", trace["timing_ms"])
        self.assertNotIn("revision", trace["timing_ms"])

    def test_revision_only_when_existing_verifier_requests_it(self):
        _, trace, http = self.run_chat(["Draft.", '{"verdict":"revise","missing_points":["detail"]}',
            "Cuti tahunan 12 hari.", '{"evidence_ids":["A.pdf|1|1"]}'], "Benarkah cuti tahunan 30 hari?")
        self.assertEqual(trace["verification"]["status"], "revise")
        self.assertTrue(trace["verification"]["revision_used"])
        self.assertEqual(trace["revision"]["status"], "completed")
        self.assertIn("revision", trace["timing_ms"])
        self.assertEqual([call["phase"] for call in trace["model_calls"]], ["generation", "verifier", "revision", "evidence"])
        self.assertEqual(http.call_count, 4)

    def test_verifier_invalid_and_evidence_fallback_recovered_without_raw_error(self):
        _, trace, _ = self.run_chat(["Cuti tahunan 12 hari.", "SECRET malformed verdict", "SECRET malformed evidence"], "Benarkah cuti tahunan 30 hari?")
        self.assertEqual(trace["verification"]["status"], "invalid")
        self.assertEqual(trace["evidence"]["status"], "fallback")
        self.assertTrue(trace["evidence"]["fallback_used"])
        self.assertTrue(all(row["recovered"] for row in trace["errors"]))
        self.assertNotIn("SECRET", json.dumps(trace))
        self.assertEqual({row["category"] for row in trace["errors"]}, {"VERIFICATION_FAILURE", "EVIDENCE_FAILURE"})

    def test_revision_transport_failure_keeps_existing_draft(self):
        responses = [ollama_response("Cuti tahunan 12 hari."), ollama_response('{"verdict":"revise","missing_points":["detail"]}'),
                     URLError("SECRET cause"), ollama_response('{"evidence_ids":["A.pdf|1|1"]}')]
        with patch("rag_chat.urlopen", side_effect=responses):
            result = rag_chat.jawab_pertanyaan("Benarkah cuti tahunan 30 hari?", self.collection)
        self.trace.finish(200)
        self.assertEqual(result["answer"], "Cuti tahunan 12 hari.")
        self.assertEqual(self.trace.data["revision"]["status"], "failed")
        self.assertNotIn("SECRET", json.dumps(self.trace.snapshot()))

    def test_followup_rewrite_called_and_timed_without_query_content(self):
        _, trace, http = self.run_chat(["Berapa jatah cuti tahunan?", "Cuti tahunan 12 hari.", '{"evidence_ids":["A.pdf|1|1"]}'],
            "Kalau jumlahnya?", [{"role": "user", "content": "Bagaimana cuti tahunan?"}])
        self.assertTrue(trace["rewrite"]["used"])
        self.assertIn("rewrite", trace["timing_ms"])
        self.assertEqual(trace["model_calls"][0]["phase"], "rewrite")
        self.assertEqual(trace["model_calls"][0]["budget"], 256)
        self.assertNotIn("Kalau jumlahnya?", json.dumps(trace))
        self.assertEqual(http.call_count, 3)

    def test_context_expansion_actual_counts_without_extra_scan(self):
        rows = [record(chunk=i, text="Cuti tahunan 12 hari.") for i in range(1, 4)]
        self.collection = collection_with(*rows)
        with patch("query_router.cari_chunk", return_value=primary(rows[1])):
            _, trace, _ = self.run_chat()
        self.assertEqual(trace["retrieval"]["primary_chunks"], 1)
        self.assertEqual(trace["context"]["chunks"], 3)
        self.collection.get.assert_called_once()

    def test_overview_does_not_fake_retrieval_generation_or_citations(self):
        catalog = [{"topic": "Cuti", "source_file": "A.pdf", "page_number": 1}]
        with patch("query_router.buat_catalog", return_value=catalog), patch("rag_chat.urlopen") as http:
            rag_chat.jawab_pertanyaan("Topik apa saja yang bisa saya tanyakan?", self.collection)
        self.trace.finish(200)
        self.assertEqual(self.trace.data["route"]["query_type"], "overview")
        self.assertEqual(self.trace.data["evidence"]["status"], "not_applicable")
        for stage in ("retrieval", "generation", "verification", "evidence", "revision"):
            self.assertNotIn(stage, self.trace.data["timing_ms"])
        http.assert_not_called()

    def test_empty_retrieval_no_generation(self):
        with patch("query_router.cari_chunk", return_value=primary()), patch("rag_chat.urlopen") as http:
            result = rag_chat.jawab_pertanyaan("Berapa cuti?", self.collection)
        self.assertEqual(result["sources"], [])
        self.assertEqual(self.trace.data["retrieval"]["primary_chunks"], 0)
        self.assertNotIn("generation", self.trace.data["timing_ms"])
        http.assert_not_called()

    def test_trace_never_retains_question_answer_context_embeddings_or_secret(self):
        self.row["text"] += " PRIVATE_CONTEXT"
        _, trace, _ = self.run_chat(question="Berapa cuti? PRIVATE_QUESTION")
        text = json.dumps(trace)
        for raw in ("PRIVATE_CONTEXT", "PRIVATE_QUESTION", "Cuti tahunan 12 hari.", "embeddings", "system_prompt", "original_question"):
            self.assertNotIn(raw, text)

    def test_on_off_pipeline_results_calls_and_payloads_identical(self):
        result1, _, http1 = self.run_chat()
        token = diagnostics.ACTIVE_TRACE.set(None)
        try:
            result2, _, http2 = self.run_chat()
        finally:
            diagnostics.ACTIVE_TRACE.reset(token)
        self.assertEqual(result1, result2)
        self.assertEqual([call.args[0].data for call in http1.call_args_list], [call.args[0].data for call in http2.call_args_list])

    def test_observer_preserves_original_keyword_call_signature(self):
        with patch("rag_chat.urlopen", side_effect=[ollama_response("Cuti tahunan 12 hari."),
                ollama_response('{"evidence_ids":["A.pdf|1|1"]}')]):
            result = rag_chat.jawab_pertanyaan(pertanyaan="Berapa cuti?", collection=self.collection, debug=False)
        self.assertEqual(result["answer"], "Cuti tahunan 12 hari.")
        self.assertEqual(self.trace.data["query_chars"], len("Berapa cuti?"))

    def test_observer_capture_failure_does_not_change_pipeline(self):
        with patch.object(self.trace, "capture", side_effect=RuntimeError("observer broke")):
            result, _, _ = self.run_chat()
        self.assertEqual(result["answer"], "Cuti tahunan 12 hari.")

    def test_missing_token_metadata_stays_unknown_and_never_retains_extra_payload(self):
        diagnostics.record_model_response({"response": "SECRET", "embeddings": [[123, 456]], "eval_count": True,
            "prompt_eval_count": "SECRET", "done_reason": "SECRET"}, "generation", 384)
        self.assertNotIn("eval_count", self.trace.data["generation"])
        self.assertNotIn("prompt_eval_count", self.trace.data["generation"])
        self.assertNotIn("done_reason", self.trace.data["generation"])
        self.assertNotIn("SECRET", json.dumps(self.trace.snapshot()))

    def test_truncated_generation_keeps_length_diagnostic_and_original_error(self):
        response = ollama_response("SECRET output")
        data = json.loads(response.read.return_value)
        data["done_reason"] = "length"
        response.read.return_value = json.dumps(data).encode()
        with patch("rag_chat.urlopen", return_value=response), self.assertRaisesRegex(ValueError, "terpotong"):
            rag_chat.jawab_pertanyaan("Berapa cuti?", self.collection)
        self.assertEqual(self.trace.data["generation"]["done_reason"], "length")
        self.assertEqual(self.trace.data["generation"]["status"], "failed")
        self.assertEqual(self.trace.failure_stage, "generation")
        self.assertNotIn("SECRET", json.dumps(self.trace.snapshot()))


class HttpDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        for name, value in (("diagnostics_enabled", True), ("last_chat_trace", diagnostics.LastChatStore()),
                            ("rate_limiter", api.InMemoryRateLimiter()), ("chat_capacity", api.ChatCapacity(1))):
            self.patch("api.app.state." + name, new=value)
        self.patch("api.app.state.security_settings", new=replace(api.app.state.security_settings, rate_limit_chat=1000))
        self.client = TestClient(api.app, client=("127.0.0.1", 5000))
        self.addCleanup(self.client.close)
        self.db = self.patch("api.buka_collection", return_value=MagicMock())
        self.db.return_value.count.return_value = 80
        self.rag = self.patch("api.jawab_pertanyaan", return_value={"answer": "Mock answer.", "sources": []})
        self.log = self.patch("backend_diagnostics.logger.info")

    def patch(self, name, **kwargs):
        item = patch(name, **kwargs)
        self.addCleanup(item.stop)
        return item.start()

    def chat(self, question="SECRET-QUESTION"):
        return self.client.post("/chat", json={"question": question})

    def last(self):
        return self.client.get("/diagnostics/last-chat").json()["trace"]

    def test_success_chat_header_log_and_trace_share_id_body_unchanged(self):
        response = self.chat()
        trace = self.last()
        self.assertEqual(response.json(), {"answer": "Mock answer.", "sources": []})
        self.assertEqual(response.headers["x-request-id"], trace["request_id"])
        self.assertIn("finalization", trace["timing_ms"])
        self.assertIn("total", trace["timing_ms"])
        events = [json.loads(row.args[0]) for row in self.log.call_args_list]
        completed = next(row for row in events if row["event"] == "chat_completed")
        self.assertEqual(completed["request_id"], response.headers["x-request-id"])
        self.assertNotIn("SECRET-QUESTION", str(events))

    def test_error_body_log_trace_and_header_share_request_id(self):
        self.rag.side_effect = URLError("SECRET-ERROR")
        response = self.chat()
        trace = self.last()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "AI_UNAVAILABLE")
        self.assertEqual(response.headers["x-request-id"], response.json()["request_id"])
        self.assertEqual(trace["request_id"], response.json()["request_id"])
        self.assertEqual(trace["failure"]["category"], "AI_UNAVAILABLE")
        self.assertNotIn("SECRET", json.dumps(trace) + str(self.log.call_args_list))

    def test_busy_trace_preserves_existing_503_contract(self):
        capacity = api.app.state.chat_capacity
        self.assertTrue(capacity.acquire())
        try:
            response = self.chat()
        finally:
            capacity.release()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "SERVICE_BUSY")
        self.assertEqual(self.last()["failure"]["category"], "SERVICE_BUSY")
        self.rag.assert_not_called()

    def test_invalid_request_classified_and_no_raw_input(self):
        response = self.client.post("/chat", json={"question": {"SECRET": 123}})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.last()["failure"]["category"], "INVALID_REQUEST")
        self.assertNotIn("SECRET", str(self.log.call_args_list))

    def test_disabled_endpoints_404_and_no_retained_chat(self):
        with patch.object(api.app.state, "diagnostics_enabled", False), patch("api.runtime_snapshot") as runtime:
            self.assertEqual(self.chat().status_code, 200)
            for path in ("/diagnostics/runtime", "/diagnostics/last-chat"):
                self.assertEqual(self.client.get(path).status_code, 404)
            runtime.assert_not_called()
        self.assertIsNone(api.app.state.last_chat_trace.read())

    def test_remote_peer_cannot_access_enabled_diagnostics_or_spoof_loopback(self):
        client = TestClient(api.app, client=("203.0.113.5", 5000))
        self.addCleanup(client.close)
        with patch("api.runtime_snapshot") as inspect:
            for path in ("/diagnostics/runtime", "/diagnostics/last-chat"):
                self.assertEqual(client.get(path, headers={"X-Forwarded-For": "127.0.0.1"}).status_code, 404)
            inspect.assert_not_called()

    def test_runtime_safe_counts_and_get_only_model_inspection(self):
        collection = self.db.return_value
        collection.get.side_effect = [{"metadatas": [{"source_file": "SECRET.pdf"}]}, {"embeddings": [[0.1, 0.2, 0.3]]}]
        response = ollama_response("")
        response.read.return_value = json.dumps({"models": [{"name": "qwen3:4b-instruct"}, {"name": "qwen3-embedding:0.6b"}]}).encode()
        with patch("backend_diagnostics.urlopen", return_value=response) as http, patch("rag_chat.minta_generation") as generate:
            result = self.client.get("/diagnostics/runtime")
        self.assertEqual(result.status_code, 200)
        data = result.json()
        self.assertTrue(data["ollama_reachable"])
        self.assertTrue(data["chroma_accessible"])
        self.assertEqual((data["document_count"], data["vector_record_count"], data["embedding_dimension"]), (1, 80, 3))
        self.assertEqual(data["max_concurrent_chats"], 1)
        self.assertEqual(http.call_args.args[0].get_method(), "GET")
        self.assertNotIn("SECRET", result.text)
        self.assertNotIn("0.1", result.text)
        generate.assert_not_called()

    def test_runtime_dependency_failures_return_safe_partial_metadata(self):
        self.db.side_effect = OSError("SECRET C:/private/path")
        with patch("backend_diagnostics.urlopen", side_effect=URLError("SECRET token")):
            response = self.client.get("/diagnostics/runtime")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["ollama_reachable"])
        self.assertFalse(response.json()["chroma_accessible"])
        self.assertNotIn("SECRET", response.text)
        self.assertNotIn("private", response.text)

    def test_liveness_ready_and_documents_share_canonical_request_id(self):
        with patch("api.check_readiness", side_effect=OSError("SECRET")), patch.object(api.app.state, "initialized", True), \
             patch("api.daftar_dokumen", return_value={"documents": [], "total": 0}):
            for path in ("/health", "/ready", "/documents"):
                response = self.client.get(path)
                self.assertEqual(len(response.headers["x-request-id"]), 32)
                if "request_id" in response.json():
                    self.assertEqual(response.json()["request_id"], response.headers["x-request-id"])
            self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        events = [json.loads(row.args[0]) for row in self.log.call_args_list]
        self.assertTrue({"health", "ready", "documents"} <= {row.get("operation") for row in events})

    def test_document_error_no_longer_mints_a_different_id(self):
        from document_ingestion import DocumentError
        with patch("api.daftar_dokumen", side_effect=DocumentError(503, "SECRET cause")):
            response = self.client.get("/documents")
        self.assertEqual(response.headers["x-request-id"], response.json()["request_id"])

    def test_last_snapshot_bounded_and_returns_copies(self):
        self.assertIsNone(self.last())
        first = self.chat().headers["x-request-id"]
        second = self.chat().headers["x-request-id"]
        value = self.last()
        self.assertEqual(value["request_id"], second)
        self.assertNotEqual(first, second)
        value["query_chars"] = 999
        self.assertNotEqual(api.app.state.last_chat_trace.read()["query_chars"], 999)

    def test_diagnostics_sink_failure_does_not_change_response_or_leak_contextvars(self):
        with patch.object(api.app.state.last_chat_trace, "publish", side_effect=RuntimeError("SECRET sink")):
            self.assertEqual(self.chat().status_code, 200)
        self.assertIsNone(diagnostics.ACTIVE_TRACE.get())
        self.assertIsNone(diagnostics.REQUEST_ID.get())

    def test_two_active_chats_are_isolated_and_last_is_completed_not_mutable(self):
        entered, release = Event(), Event()
        def answer(question, *args, **kwargs):
            if question == "First":
                entered.set()
                self.assertTrue(release.wait(5))
            return {"answer": "safe", "sources": []}
        with patch.object(api.app.state, "chat_capacity", api.ChatCapacity(2)), patch("api.jawab_pertanyaan", side_effect=answer), ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.chat, "First")
            try:
                self.assertTrue(entered.wait(5))
                second = pool.submit(self.chat, "Second").result(timeout=3)
                self.assertEqual(self.last()["request_id"], second.headers["x-request-id"])
                self.assertEqual(self.last()["query_chars"], 6)
            finally:
                release.set()
            response = first.result(timeout=5)
        self.assertEqual(self.last()["request_id"], response.headers["x-request-id"])
        self.assertEqual(self.last()["query_chars"], 5)


class SafetyTests(unittest.TestCase):
    def test_feature_flag_default_disabled_and_explicit_boolean(self):
        for value, expected in ((None, False), ("false", False), ("true", True)):
            with patch.dict(os.environ, {} if value is None else {"ENABLE_DIAGNOSTICS": value}, clear=True):
                self.assertIs(RuntimeConfig.from_environment().enable_diagnostics, expected)
        with patch.dict(os.environ, {"ENABLE_DIAGNOSTICS": "SECRET"}, clear=True), self.assertRaises(ValueError) as caught:
            RuntimeConfig.from_environment()
        self.assertNotIn("SECRET", str(caught.exception))

    def test_lifespan_resets_last_trace_and_feature_flag(self):
        with tempfile.TemporaryDirectory() as folder:
            docs, db = Path(folder) / "docs", Path(folder) / "db"
            docs.mkdir(); db.mkdir()
            settings = RuntimeConfig(docs, db, enable_diagnostics=True)
            with patch("api.RUNTIME_CONFIG", settings), patch("backend_diagnostics.logger.info"), \
                 patch.object(api.app.state, "last_chat_trace", diagnostics.LastChatStore()), \
                 patch.object(api.app.state, "diagnostics_enabled", False):
                with TestClient(api.app):
                    trace = diagnostics.ChatDiagnosticTrace("old")
                    trace.finish(200)
                    api.app.state.last_chat_trace.publish(trace)
                with TestClient(api.app):
                    self.assertIsNone(api.app.state.last_chat_trace.read())

    def test_all_error_categories_are_available_and_do_not_use_message(self):
        cases = [("generation", URLError("SECRET"), None, "AI_UNAVAILABLE"),
                 ("http", None, "SERVICE_BUSY", "SERVICE_BUSY"), ("http", None, "INVALID_REQUEST", "INVALID_REQUEST"),
                 ("retrieval", ValueError(), None, "RETRIEVAL_FAILURE"), ("generation", ValueError(), None, "GENERATION_FAILURE"),
                 ("verification", ValueError(), None, "VERIFICATION_FAILURE"), ("evidence", ValueError(), None, "EVIDENCE_FAILURE"),
                 ("documents", ValueError(), "DOCUMENT_ERROR", "DOCUMENT_ERROR"), ("http", RuntimeError(), "INTERNAL_ERROR", "INTERNAL_ERROR")]
        for stage, error, code, expected in cases:
            self.assertEqual(diagnostics.classify_error(stage, error, code), expected)


if __name__ == "__main__":
    unittest.main()
