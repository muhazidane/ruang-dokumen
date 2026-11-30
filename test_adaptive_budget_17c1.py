"""Answer-only budget mapping and scope; no network requests."""
import json
import unittest
from unittest.mock import MagicMock, patch

import answer_verifier
import evidence_selector
import generation_context
import llm_provider
import query_router
import rag_chat
from test_robustness_14c import collection_with, primary, record


class AdaptiveBudgetTests(unittest.TestCase):
    def test_mapping(self):
        cases = [
            ("Berapa jatah cuti tahunan?", 384),
            ("Siapa approver cuti?", 384),
            ("Jelaskan prosedur cuti.", 768),
            ("Jelaskan prosedur cuti secara lengkap.", 768),
            ("Jelaskan jatah cuti saya", 768),  # explanation, never complex for this alone
            ("Bagaimana tata cara reimbursement?", 768),
            ("Jelaskan ketentuan cuti.", 768),
            ("Bandingkan aturan cuti domestik dengan internasional.", 768),
            ("Apa pengecualian tenggat reimbursement?", 768),
            ("Benarkah saya mendapat cuti 50 hari?", 768),
            ("Bagaimana reimbursement dan cuti?", 1024),
            ("Bandingkan reimbursement dan corporate card.", 1024),
            ("Analisis kebijakan cuti lintas dokumen.", 1024),
            ("Jelaskan prosedur reimbursement dari awal sampai akhir termasuk tenggat dan approval.", 1024),
        ]
        for question, expected in cases:
            with self.subTest(question=question):
                route = query_router.klasifikasi_query(question)
                untouched = json.loads(json.dumps(route))
                actual, reason = generation_context.budget_generation(question, route)
                self.assertEqual(actual, expected)
                self.assertTrue(reason)
                self.assertEqual(route, untouched)

    def test_multiple_subqueries_use_complex_without_new_classifier(self):
        route = {"query_type": "single_topic", "subqueries": ["a", "b"]}
        self.assertEqual(generation_context.budget_generation("Pertanyaan", route)[0], 1024)

    def test_auxiliary_budgets_model_timeout_and_json_modes_stay_unchanged(self):
        row = record(text="Aturan cuti dan reimbursement.")
        outputs = ["Draft.", '{"verdict":"revise","missing_points":["detail"]}',
                   "Final.", '{"evidence_ids":["A.pdf|1|1"]}']
        responses = []
        for output in outputs:
            response = MagicMock()
            response.__enter__.return_value = response
            response.read.return_value = json.dumps({"done": True, "done_reason": "stop", "response": output}).encode()
            responses.append(response)
        with patch("query_router.cari_chunk", return_value=primary(row)), patch("rag_chat.urlopen", side_effect=responses) as http:
            result = rag_chat.jawab_pertanyaan("Jelaskan cuti dan reimbursement.", collection_with())
        payloads = [json.loads(c.args[0].data) for c in http.call_args_list]
        self.assertEqual([p["options"]["num_predict"] for p in payloads], [1024, 192, 1024, 256])
        self.assertEqual(result["answer"], "Final.")
        self.assertEqual(answer_verifier.VERIFIER_BUDGET, 192)
        self.assertEqual(evidence_selector.SELECTOR_BUDGET, 256)
        self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)  # rewrite/default scope
        self.assertIsNone(llm_provider.ACTIVE_GENERATOR.get())
        for payload, call in zip(payloads, http.call_args_list):
            self.assertEqual(payload["model"], "qwen3:4b-instruct")
            self.assertEqual(payload["options"]["temperature"], 0)
            self.assertIs(payload["think"], False)
            self.assertEqual(call.kwargs["timeout"], 300)
        self.assertEqual([p.get("format") for p in payloads], [None, "json", None, "json"])

    def test_rewriter_stays_256_and_local_by_default(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"done":true,"done_reason":"stop","response":"Berapa batas waktu pengajuan reimbursement?"}'
        with patch("rag_chat.urlopen", return_value=response) as http:
            result = rag_chat.siapkan_query("Kalau batas waktunya?", [{"role": "user", "content": "Bagaimana reimbursement?"}], rag_chat.minta_rewrite)
        self.assertTrue(result["rewriting_used"])
        payload = json.loads(http.call_args.args[0].data)
        self.assertEqual(payload["options"]["num_predict"], 256)
        self.assertEqual(payload["model"], "qwen3:4b-instruct")


if __name__ == "__main__":
    unittest.main()
