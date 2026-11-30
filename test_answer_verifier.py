import contextlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

import answer_verifier as verifier
import evaluate_14e
import query_router
import rag_chat
from test_robustness_14c import collection_with, primary, record


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.question = "Jelaskan laptop hilang dan perjalanan dinas internasional."
        self.route = query_router.klasifikasi_query(self.question)
        self.context = "Kehilangan perangkat dilaporkan maksimal 1 jam setelah diketahui. Perjalanan internasional diajukan minimal 10 hari kerja sebelumnya."
        self.draft = "Perjalanan internasional diajukan minimal 10 hari kerja sebelumnya."

    def check(self, generate, question=None, context=None, draft=None, standalone=None, debug=False):
        question = question or self.question
        return verifier.periksa_jawaban(question, standalone, query_router.klasifikasi_query(question),
            context if context is not None else self.context, draft if draft is not None else self.draft, generate, debug=debug)

    def test_single_sederhana_tidak_memakai_verifier(self):
        generate = MagicMock()
        result = self.check(generate, question="Berapa hari cuti tahunan?")
        self.assertFalse(result["verification_required"])
        self.assertEqual(result["final_answer"], self.draft)
        generate.assert_not_called()

    def test_multi_topic_verifier_pass_tanpa_revision(self):
        generate = MagicMock(return_value='{"verdict":"pass"}')
        result = self.check(generate)
        generate.assert_called_once()
        self.assertTrue(result["verification_required"])
        self.assertEqual(result["verifier_verdict"], "pass")
        self.assertFalse(result["revision_used"])
        self.assertEqual(result["final_answer"], self.draft)

    def test_false_premise_dan_beberapa_permintaan_perlu_verification(self):
        for question in ("Karena cuti tahunan 50 hari kerja, bagaimana cara mengajukannya?",
                         "Benarkah reimbursement boleh setahun?",
                         "Jelaskan syarat dan prosedur cuti.",
                         "Jelaskan jadwal rapat dan format email.",
                         "Bagaimana pengajuan cuti dan siapa yang menyetujuinya?",
                         "Berapa hari cuti? Bagaimana pengajuannya?"):
            with self.subTest(question=question):
                result = self.check(MagicMock(return_value='{"verdict":"pass"}'), question=question)
                self.assertTrue(result["verification_required"])

    def test_revise_tepat_satu_revision_tanpa_verification_kedua(self):
        points = ["aturan kehilangan laptop belum dijawab"]
        revised = "Laporkan perangkat hilang maksimal 1 jam setelah diketahui. Dinas internasional diajukan minimal 10 hari kerja sebelumnya."
        generate = MagicMock(side_effect=[json.dumps({"verdict": "revise", "missing_points": points}), revised])
        result = self.check(generate)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual([call.args[2] for call in generate.call_args_list], ["verifier", "revision"])
        self.assertEqual(result["missing_points"], points)
        self.assertEqual(result["final_answer"], revised)
        self.assertTrue(result["revision_succeeded"])
        self.assertIn("setiap topik", generate.call_args_list[0].args[0])

    def test_false_premise_koreksi_saja_diteruskan_ke_verifier_dan_revisi(self):
        question = "Karena cuti tahunan 50 hari kerja, bagaimana cara mengajukannya?"
        context = "Hak cuti 14 hari kerja. Pengajuan minimal 4 hari kerja sebelumnya."
        draft = "Tidak. Hak cuti 14 hari kerja."
        final = "Tidak. Hak cuti 14 hari kerja. Ajukan minimal 4 hari kerja sebelumnya."
        generate = MagicMock(side_effect=['{"verdict":"revise","missing_points":["prosedur pengajuan belum dijawab"]}', final])
        result = self.check(generate, question, context, draft)
        system, prompt, phase = generate.call_args_list[0].args
        data = json.loads(prompt)
        self.assertEqual(data["draft_answer"], draft)
        self.assertEqual(data["context"], context)
        self.assertIn("Koreksi saja tidak cukup", system)
        self.assertTrue(result["revision_used"])
        self.assertEqual(result["final_answer"], final)

    def test_revision_hanya_menerima_context_asli_dan_data_pertanyaan(self):
        standalone = "Jelaskan ketentuan perangkat hilang dan perjalanan dinas internasional."
        generate = MagicMock(side_effect=['{"verdict":"revise","missing_points":["aturan kehilangan laptop belum dijawab"]}', "Final."])
        self.check(generate, standalone=standalone)
        first = json.loads(generate.call_args_list[0].args[1])
        second = json.loads(generate.call_args_list[1].args[1])
        for data in (first, second):
            self.assertEqual(data["original_question"], self.question)
            self.assertEqual(data["standalone_query"], standalone)
            self.assertEqual(data["context"], self.context)
            self.assertEqual(data["draft_answer"], self.draft)
            self.assertEqual(data["detected_topics"], self.route["topics"])
        self.assertEqual(set(second) - set(first), {"missing_points"})
        self.assertIn("SATU-SATUNYA sumber fakta", generate.call_args.args[0])
        self.assertIn("Pertahankan koreksi premis", generate.call_args.args[0])

    def test_verifier_invalid_json_fallback_tanpa_revision(self):
        for raw in ("bukan JSON", "```json\n{}\n```", "[]", 'null', '{}',
                    '{"verdict":"maybe"}', '{"verdict":"revise"}',
                    '{"verdict":"revise","missing_points":"masalah"}',
                    '{"verdict":"pass","missing_points":["ada masalah"]}',
                    '{"verdict":"pass","reasoning":"teks"}',
                    json.dumps({"verdict": "revise", "missing_points": ["x" * 161]}), None):
            with self.subTest(raw=raw):
                generate = MagicMock(return_value=raw)
                result = self.check(generate)
                self.assertEqual(result["verifier_verdict"], "invalid")
                self.assertFalse(result["revision_used"])
                self.assertEqual(result["final_answer"], self.draft)
                generate.assert_called_once()

    def test_not_found_yang_benar_tidak_dipaksa_revision(self):
        question = "Benarkah ada bonus hari raya, dan berapa besar bonusnya?"
        draft = rag_chat.TIDAK_DITEMUKAN
        generate = MagicMock(return_value='{"verdict":"pass"}')
        result = self.check(generate, question, "Dokumen hanya membahas jadwal rapat.", draft)
        self.assertTrue(result["verification_required"])
        self.assertEqual(result["final_answer"], draft)
        generate.assert_called_once()
        self.assertIn("Jawaban 'Informasi tidak ditemukan", generate.call_args.args[0])
        self.assertIn("Jangan menuntut informasi yang memang tidak tersedia", generate.call_args.args[0])

    def test_verifier_timeout_atau_length_fallback_ke_draft(self):
        for error in (ValueError("done_reason=length"), URLError("offline"), TimeoutError()):
            with self.subTest(error=error):
                generate = MagicMock(side_effect=error)
                result = self.check(generate)
                self.assertEqual(result["final_answer"], self.draft)
                self.assertEqual(result["verifier_verdict"], "invalid")
                generate.assert_called_once()

    def test_revision_gagal_tidak_mengirim_jawaban_parsial_atau_loop(self):
        for revised in ("", None, ValueError("done_reason=length"), URLError("offline")):
            with self.subTest(revised=revised):
                generate = MagicMock(side_effect=['{"verdict":"revise","missing_points":["topik hilang"]}', revised])
                result = self.check(generate)
                self.assertTrue(result["revision_used"])
                self.assertFalse(result["revision_succeeded"])
                self.assertEqual(result["final_answer"], self.draft)
                self.assertEqual(generate.call_count, 2)

    def test_debug_tanpa_menampilkan_output_invalid_atau_hidden_thinking(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.check(MagicMock(return_value="RAHASIA REASONING tidak boleh dicetak"), debug=True)
        for text in ("verification_required: true", "draft answer:", "verifier verdict: invalid", "missing_points:", "revision used:", "final answer:"):
            self.assertIn(text, output.getvalue())
        self.assertNotIn("RAHASIA REASONING", output.getvalue())


class PipelineVerificationTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}')
        patcher.start()
        self.addCleanup(patcher.stop)

    def response(self, answer, count, reason="stop"):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({"model": rag_chat.MODEL_JAWABAN, "done": True,
            "done_reason": reason, "response": answer, "eval_count": count, "thinking": "JANGAN DICETAK"}).encode()
        return response

    def test_pipeline_3_request_tanpa_retrieval_ulang_dengan_budget_dan_usage(self):
        question = "Jelaskan laptop hilang dan perjalanan dinas internasional."
        a = record("A.pdf", text="Aturan laptop hilang.")
        b = record("B.pdf", text="Aturan dinas internasional.")
        output = io.StringIO()
        with patch("query_router.cari_chunk", side_effect=[primary(a), primary(b)]) as retrieve, \
             patch("rag_chat.urlopen", side_effect=[self.response("Draft.", 10),
                 self.response('{"verdict":"revise","missing_points":["aturan laptop belum dijawab"]}', 25),
                 self.response("Final lengkap.", 35)]) as http, contextlib.redirect_stdout(output):
            result = rag_chat.jawab_pertanyaan(question, collection_with(), debug=True)
        self.assertEqual(retrieve.call_count, 2)  # satu per topik, hanya primary
        self.assertEqual(http.call_count, 3)
        payloads = [json.loads(call.args[0].data) for call in http.call_args_list]
        self.assertEqual([p["options"]["num_predict"] for p in payloads], [1024, verifier.VERIFIER_BUDGET, 1024])
        self.assertEqual(payloads[1]["format"], "json")
        self.assertNotIn("format", payloads[0])
        self.assertNotIn("format", payloads[2])
        for payload in payloads:
            self.assertEqual(payload["model"], "qwen3:4b-instruct")
            self.assertEqual(payload["options"]["temperature"], 0)
            self.assertFalse(payload["stream"])
        v, revision = [json.loads(payload["prompt"]) for payload in payloads[1:]]
        self.assertEqual(v["context"], revision["context"])
        self.assertIn(v["context"], payloads[0]["prompt"])
        self.assertEqual(result["answer"], "Final lengkap.")
        self.assertEqual([u["eval_count"] for u in result["verification"]["token_usage"]], [10, 25, 35])
        for phase in ("generation", "verifier", "revision"):
            self.assertIn(f"token usage {phase}", output.getvalue())
        self.assertNotIn("JANGAN DICETAK", output.getvalue())
        self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)
        self.assertEqual(rag_chat.GENERATION_PHASE.get(), "generation")
        self.assertIsNone(rag_chat.GENERATION_USAGE.get())

    def test_invalid_verifier_dan_revision_length_tidak_menggagalkan_pipeline(self):
        for responses in ([self.response("Draft aman.", 10), self.response("invalid", 20)],
                          [self.response("Draft aman.", 10), self.response('{"verdict":"revise","missing_points":["bagian belum dijawab"]}', 20), self.response("Parsial.", 512, "length")]):
            with self.subTest(count=len(responses)), patch("query_router.cari_chunk", return_value=primary(record())), patch("rag_chat.urlopen", side_effect=responses):
                result = rag_chat.jawab_pertanyaan("Jelaskan reimbursement dan cuti.", collection_with())
                self.assertEqual(result["answer"], "Draft aman.")
                self.assertIsNotNone(result["verification"]["error"])
                self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)
                self.assertIsNone(rag_chat.GENERATION_USAGE.get())


class EvaluationObserverTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_frozen_14d_foundation_evaluator_dataset_reports_intact(self):
        # Schema API 15A dan alias router 16A memang boleh berkembang.
        # Evaluator/hasil V1 tetap beku; quality engine diverifikasi terpisah
        # terhadap snapshot sebelum migrasi dalam test_corpus_migration.
        changed_by_later_stages = {"api.py", "query_router.py", "chunker.py", "document_ingestion.py", "embedder.py", "vector_store.py", "rag_chat.py"}
        from test_twohop_expansion import assert_authorized_context_delta
        assert_authorized_context_delta(self, {k: v for k, v in evaluate_14e.protected_hashes().items() if k not in changed_by_later_stages},
                         {k: v for k, v in evaluate_14e.PROTECTED_SHA256.items() if k not in changed_by_later_stages})

    def test_old_artifacts_cannot_be_overwritten(self):
        for name in evaluate_14e.PROTECTED_SHA256:
            with self.subTest(name=name), patch("evaluate_14e.evaluator.main") as run, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluate_14e.main(["--output", str(evaluate_14e.ROOT / name)]), 2)
                run.assert_not_called()

    def test_observer_captures_verification_without_changing_primary_or_scores(self):
        response = MagicMock()
        response.__enter__.return_value = response
        responses = ["Draft.", '{"verdict":"revise","missing_points":["bagian belum dijawab"]}', "Final."]
        response.read.side_effect = [json.dumps({"model": rag_chat.MODEL_JAWABAN, "done": True,
            "done_reason": "stop", "response": text, "eval_count": 10}).encode() for text in responses]
        case = {"id": "observer_unit", "category": "single_topic", "question": "Benarkah cuti saya setahun?"}
        seed = record()
        with patch("query_router.cari_chunk", return_value=primary(seed)) as retrieve, patch("rag_chat.urlopen", return_value=response) as http:
            observed = evaluate_14e.observe_quality(evaluate_14e.evaluator.run_pipeline, case, collection_with())
        retrieve.assert_called_once()
        self.assertEqual(http.call_count, 3)
        self.assertEqual(observed["answer"], "Final.")
        self.assertEqual([entry["id"] for entry in observed["retrieved_sources"]], [seed["id"]])
        self.assertEqual(observed["quality_control"]["verifier_verdict"], "revise")
        entries = observed["generation_trace"]["requests"]
        self.assertEqual([entry["purpose"] for entry in entries], ["generation", "verifier", "revision"])
        self.assertTrue(all(entry["context_matches_generation"] for entry in entries[1:]))

    def test_counts_include_overview_invalid_pass_and_revise(self):
        rows = []
        for verdict in ("skipped", "pass", "revise", "invalid"):
            rows.append({"quality_control": {"verifier_verdict": verdict, "revision_succeeded": verdict == "revise"},
                         "generation_trace": {"requests": [] if verdict == "skipped" else [{"purpose": "verifier"}]}})
        self.assertEqual(evaluate_14e.summarize_verification(rows), {
            "without_verifier": 1, "verifier_pass": 1, "verifier_requested_revision": 1,
            "verifier_invalid_or_failed": 1, "revision_succeeded": 1})


if __name__ == "__main__":
    unittest.main()
