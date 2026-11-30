import contextlib
import copy
import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

import evaluate_14d
import generation_context
import query_rewriter
import query_router
import rag_chat
from context_expansion import perluas_context
from test_robustness_14c import collection_with, primary, record


class RewriteRetryTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            {"role": "user", "content": "Saya mau perjalanan dinas ke luar negeri."},
            {"role": "assistant", "content": "Fakta assistant tidak boleh masuk fallback: 999 hari."},
        ]
        self.question = "Siapa yang menyetujuinya?"
        self.valid = "Siapa yang menyetujui perjalanan dinas ke luar negeri?"
        self.invalid = "Berapa jumlah persetujuan perjalanan dinas ke luar negeri?"

    def test_valid_langsung_dipakai_tanpa_retry(self):
        generate = MagicMock(return_value=self.valid)
        result = query_rewriter.siapkan_query(self.question, self.history, generate)
        generate.assert_called_once()
        self.assertEqual(result["standalone_query"], self.valid)
        self.assertFalse(result["rewrite_retry_used"])
        self.assertFalse(result["rewrite_fallback_used"])
        self.assertTrue(result["rewrite_attempts"][0]["valid"])

    def test_invalid_memicu_satu_retry_dengan_instruksi_lebih_ketat(self):
        generate = MagicMock(side_effect=[self.invalid, self.valid])
        result = query_rewriter.siapkan_query(self.question, self.history, generate)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(generate.call_args_list[0].args[0], query_rewriter.REWRITE_SYSTEM)
        self.assertEqual(generate.call_args_list[1].args[0], query_rewriter.REWRITE_RETRY_SYSTEM)
        self.assertIn("siapa tetap siapa", generate.call_args.args[0])
        self.assertEqual(json.loads(generate.call_args.args[1])["question"], self.question)
        self.assertEqual(result["standalone_query"], self.valid)
        self.assertEqual([item["valid"] for item in result["rewrite_attempts"]], [False, True])
        self.assertFalse(result["rewrite_fallback_used"])

    def test_dua_invalid_fallback_mempertahankan_siapa_dan_subject_user(self):
        generate = MagicMock(return_value=self.invalid)
        result = query_rewriter.siapkan_query(self.question, self.history, generate)
        self.assertEqual(generate.call_count, 2)
        self.assertTrue(result["rewrite_fallback_used"])
        fallback = result["standalone_query"]
        self.assertIn(self.question, fallback)
        self.assertIn(self.history[0]["content"], fallback)
        self.assertNotIn("Berapa", fallback)
        self.assertNotIn("999", fallback)
        self.assertEqual(query_router.klasifikasi_query(fallback)["topics"], ["perjalanan dinas"])

    def test_validator_siapa_tidak_dilonggarkan_menjadi_berapa(self):
        with self.assertRaisesRegex(ValueError, "maksud utama"):
            query_rewriter.validasi_rewrite(self.invalid, self.question, self.history)

    def test_fallback_menjaga_kata_tanya_dan_detail_terbaru(self):
        for question in ("Kapan saya mengajukannya?", "Berapa lama prosesnya?", "Bagaimana dengan yang domestik?"):
            with self.subTest(question=question):
                result = query_rewriter.siapkan_query(question, self.history, MagicMock(return_value=""))
                self.assertIn(question, result["standalone_query"])
                self.assertTrue(result["rewrite_fallback_used"])

    def test_fallback_memilih_user_subject_terbaru_bukan_assistant(self):
        history = self.history + [{"role": "user", "content": "Bagaimana reimbursement?"},
                                  {"role": "assistant", "content": "Cuti 999 hari."},
                                  {"role": "user", "content": "Siapa yang menyetujuinya?"}]
        fallback = query_rewriter.fallback_query("Kalau batas waktunya?", history)
        self.assertIn("reimbursement", fallback)
        self.assertNotIn("perjalanan", fallback)
        self.assertNotIn("999", fallback)

    def test_output_generation_malformed_juga_bisa_fallback(self):
        generate = MagicMock(side_effect=ValueError("done_reason=length"))
        result = query_rewriter.siapkan_query(self.question, self.history, generate)
        self.assertEqual(generate.call_count, 2)
        self.assertTrue(result["rewrite_fallback_used"])

    def test_koneksi_gagal_tetap_ditangani_api_tanpa_retry(self):
        generate = MagicMock(side_effect=URLError("offline"))
        with self.assertRaises(URLError):
            query_rewriter.siapkan_query(self.question, self.history, generate)
        generate.assert_called_once()

    def test_debug_attempt_validation_retry_fallback(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            query_rewriter.siapkan_query(self.question, self.history, MagicMock(return_value=self.invalid), debug=True)
        for text in ("attempt 1", "attempt 2 (retry)", "'valid': False", "deterministic fallback", self.question):
            self.assertIn(text, output.getvalue())


class GenerationReliabilityTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_budget_single_dan_multi_adaptif(self):
        for question, expected in (("Berapa hari cuti tahunan?", 384),
                                   ("Bagaimana reimbursement dan cuti?", 1024),
                                   ("Benarkah cuti saya 50 hari, bagaimana pengajuannya?", 768)):
            with self.subTest(question=question):
                budget, reason = generation_context.budget_generation(question, query_router.klasifikasi_query(question))
                self.assertEqual(budget, expected)
                self.assertTrue(reason)

    def test_payload_budget_sebenarnya_dan_scope_tidak_bocor(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"done": True, "done_reason": "stop", "response": "Jawaban."}).encode()
        for question, expected in (("Bagaimana reimbursement dan cuti?", 1024), ("Berapa cuti tahunan?", 384)):
            with self.subTest(question=question), patch("query_router.cari_chunk", return_value=primary(record())), patch("rag_chat.urlopen", return_value=response) as http:
                result = rag_chat.jawab_pertanyaan(question, collection_with())
                # Request pertama tetap generation 14D; verifier adalah fase terpisah.
                payload = json.loads(http.call_args_list[0].args[0].data)
                self.assertEqual(payload["options"], {"temperature": 0, "num_predict": expected})
                self.assertFalse(payload["stream"])
                self.assertFalse(payload["think"])
                self.assertEqual(payload["model"], "qwen3:4b-instruct")
                self.assertEqual(result["generation_budget"], expected)
                self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)

    def test_length_tetap_error_dan_budget_direset(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"done":true,"done_reason":"length","response":"terpotong"}'
        with patch("query_router.cari_chunk", return_value=primary(record())), patch("rag_chat.urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "done_reason=length, num_predict=1024"):
                rag_chat.jawab_pertanyaan("Bagaimana cuti dan reimbursement?", collection_with())
        self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)

    def test_multitopik_berlabel_dengan_neighbor_dan_chunk_bersama_dedup(self):
        a, b, shared = record("A.pdf", chunk=2), record("B.pdf", chunk=2), record("Shared.pdf")
        neighbor = record("A.pdf", chunk=3, text="Kalimat neighbor penting.")
        route = query_router.klasifikasi_query("Bagaimana cuti dan reimbursement?")
        trace = []
        with patch("query_router.cari_chunk", side_effect=[primary(a, shared), primary(b, shared)]):
            merged = query_router.ambil_retrieval(collection_with(), route, trace=trace)
        # Urutan round-robin primary tetap seperti 14C.
        self.assertEqual(merged["ids"][0], [a["id"], b["id"], shared["id"]])
        untouched = copy.deepcopy(merged)
        expanded = perluas_context(collection_with(neighbor), merged)
        text, groups = generation_context.context_bertopik(expanded, route, trace, "Bagaimana cuti dan reimbursement?")
        self.assertEqual(merged, untouched)
        self.assertEqual([group["topic"] for group in groups], ["cuti", "reimbursement"])
        self.assertIn("TOPIK 1: cuti", text)
        self.assertIn("TOPIK 2: reimbursement", text)
        self.assertIn(neighbor["id"], groups[0]["chunk_ids"])
        self.assertNotIn(neighbor["id"], groups[1]["chunk_ids"])
        for row in (a, b, shared, neighbor):
            self.assertEqual(text.count(row["text"]), 1)
        self.assertIn("Context bersama", text)
        checklist = generation_context.checklist_jawaban(groups)
        self.assertIn("cuti", checklist)
        self.assertIn("reimbursement", checklist)

    def test_fokus_user_lebih_spesifik_dari_subquery_router(self):
        question = "Kalau laptop saya hilang dan perjalanan dinas bagaimana?"
        focus = generation_context.fokus_topik(question, "keamanan akun")
        self.assertIn("laptop saya hilang", focus)
        self.assertNotIn("perjalanan dinas", focus)

    def test_semua_chunk_tetap_ada_jika_trace_tidak_tersedia(self):
        data = primary(record(), record("B.pdf"))
        route = query_router.klasifikasi_query("Bagaimana cuti dan reimbursement?")
        text, groups = generation_context.context_bertopik(data, route, [], "Bagaimana cuti dan reimbursement?")
        self.assertEqual(len(groups), 2)
        for document in data["documents"][0]:
            self.assertIn(document, text)

    def test_debug_budget_generation(self):
        output = io.StringIO()
        with patch("query_router.cari_chunk", return_value=primary(record())), patch("rag_chat.tanya_qwen", return_value="Jawaban."), patch("rag_chat.minta_generation", return_value='{"verdict":"pass"}'), contextlib.redirect_stdout(output):
            rag_chat.jawab_pertanyaan("Bagaimana cuti dan reimbursement?", collection_with(), debug=True)
        self.assertIn("num_predict=1024", output.getvalue())
        self.assertIn("context groups:", output.getvalue())


class FrozenEvaluationTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_observer_menyimpan_respons_asli_tanpa_mengubah_scoring_primary(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"model": "qwen3:4b-instruct", "done": True,
            "done_reason": "stop", "eval_count": 20, "response": "Jawaban dari dokumen."}).encode()
        case = {"id": "observer_unit", "category": "single_topic", "question": "Bagaimana cuti?"}
        seed, neighbor = record(chunk=1), record(chunk=2)
        with patch("query_router.cari_chunk", return_value=primary(seed)), patch("rag_chat.urlopen", return_value=response) as http:
            result = evaluate_14d.observe_generation(evaluate_14d.evaluator.run_pipeline, case, collection_with(neighbor))
        http.assert_called_once()
        response.read.assert_called_once()
        self.assertEqual(result["answer"], "Jawaban dari dokumen.")
        self.assertEqual([row["id"] for row in result["retrieved_sources"]], [seed["id"]])
        self.assertIn(neighbor["text"], result["generation_trace"]["generation_context"])
        request = result["generation_trace"]["requests"][0]
        self.assertEqual(request["done_reason"], "stop")
        self.assertEqual(request["eval_count"], 20)
        self.assertEqual(request["options"]["num_predict"], 768)

    def test_frozen_artifacts_tetap_utuh(self):
        from test_twohop_expansion import assert_authorized_context_delta
        assert_authorized_context_delta(self, evaluate_14d.protected_hashes(), evaluate_14d.PROTECTED_SHA256)

    def test_laporan_lama_tidak_boleh_ditimpa(self):
        for name in evaluate_14d.PROTECTED_SHA256:
            with self.subTest(name=name), patch("evaluate_14d.evaluator.main") as run, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluate_14d.main(["--output", str(evaluate_14d.ROOT / name)]), 2)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
