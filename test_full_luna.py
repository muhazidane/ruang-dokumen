import contextlib
import io
import json
import os
import unittest
from unittest.mock import Mock, patch

from openai import AuthenticationError

import answer_verifier
import evaluate_16e as benchmark
import evidence_selector
import llm_provider as adapter
import query_rewriter
import rag_chat
import retriever
import test_llm_provider as fixtures
from test_robustness_14c import collection_with, primary, record


class FullLunaTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"OPENAI_MODEL": adapter.ALLOWED_MODEL,
                                     "OPENAI_API_KEY": fixtures.PLACEHOLDER}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.client = Mock()
        self.provider = adapter.OpenAIProvider(adapter.OpenAISettings.from_environment(),
                                              self.client, Mock(), mode=adapter.FULL_LUNA)
        self.row = record("A.pdf", text="Batas klaim maksimal 30 hari kalender setelah transaksi.")
        self.answer = self.row["text"]

    def run_api(self, outputs):
        self.client.responses.create.side_effect = outputs
        with adapter.generation_provider(self.provider), \
             patch("rag_chat.budget_generation", return_value=(512, "historical Luna fixture")), \
             patch("query_router.cari_chunk", return_value=primary(self.row)) as retrieve, \
             patch("rag_chat.urlopen") as ollama:
            trace = benchmark.baseline.run_case({"question": "Jelaskan reimbursement dan cuti."}, collection_with())
        ollama.assert_not_called()
        self.assertEqual(retrieve.call_count, 2)  # primary satu per topik; tidak retrieval ulang
        self.assertEqual(trace["http_status"], 200)
        return trace

    def test_api_scope_routes_generator_verifier_revision_selector_and_same_prompts(self):
        result = self.run_api([fixtures.response("Draft."), fixtures.response('{"verdict":"revise","missing_points":["batas klaim"]}'),
                               fixtures.response(self.answer), fixtures.response('{"evidence_ids":["A.pdf|1|1"]}')])
        self.assertEqual(result["response"]["answer"], self.answer)
        self.assertEqual([r["phase"] for r in self.provider.requests], ["generation", "verifier", "revision", "evidence"])
        self.assertEqual([r["max_output_tokens"] for r in self.provider.requests], [512, 192, 512, 256])
        calls = [call.kwargs for call in self.client.responses.create.call_args_list]
        self.assertEqual([call["input"][0]["content"] if isinstance(call["input"], list) else call["instructions"] for call in calls],
            [rag_chat.SYSTEM_PROMPT, answer_verifier.VERIFIER_SYSTEM, answer_verifier.REVISION_SYSTEM, evidence_selector.SELECTOR_SYSTEM])
        for index in (1, 3):
            self.assertEqual(calls[index]["text"], {"format": {"type": "json_object"}})
            self.assertNotIn("instructions", calls[index])
            self.assertEqual([item["role"] for item in calls[index]["input"]], ["system", "user"])
            self.assertIn("json", json.dumps(calls[index]["input"]).casefold())
        for index in (0, 2):
            self.assertNotIn("text", calls[index])
        for call in calls:
            self.assertEqual(call["model"], "gpt-6-luna")
            self.assertEqual(call["temperature"], 0)
            self.assertEqual(call["reasoning"], {"effort": "none"})
            self.assertFalse(call["store"])
        self.assertIsNone(adapter.ACTIVE_GENERATOR.get())
        self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)
        self.assertEqual(result["response"]["sources"][0]["evidence_id"], "A.pdf|1|1")

    def test_json_transport_preserves_exact_system_user_text_and_budget(self):
        for phase, system, budget in (("verifier", answer_verifier.VERIFIER_SYSTEM, 192),
                                      ("evidence", evidence_selector.SELECTOR_SYSTEM, 256)):
            self.client.responses.create.return_value = fixtures.response('{"ok":true}')
            prompt = '{"original_question":"Berapa hari cuti?","text":"Data asli."}'
            self.provider.generate(system, prompt, budget, phase)
            sent = self.client.responses.create.call_args.kwargs
            self.assertEqual(sent, {"model": "gpt-6-luna",
                "input": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "text": {"format": {"type": "json_object"}}, "max_output_tokens": budget,
                "temperature": 0, "reasoning": {"effort": "none"}, "stream": False, "store": False})

    def rewrite(self, outputs, question="Kalau batas waktunya?"):
        self.client.responses.create.side_effect = [fixtures.response(text) for text in outputs]
        history = [{"role": "user", "content": "Bagaimana cara reimbursement?"}]
        with adapter.generation_provider(self.provider), patch("rag_chat.urlopen") as ollama:
            result = rag_chat.siapkan_query(question, history, rag_chat.minta_rewrite)
        ollama.assert_not_called()
        return result

    def test_rewriter_uses_luna_only_when_heuristic_requires_it(self):
        result = self.rewrite(["Berapa batas waktu pengajuan reimbursement?"])
        self.assertTrue(result["rewriting_used"])
        self.assertEqual(result["standalone_query"], "Berapa batas waktu pengajuan reimbursement?")
        self.assertEqual(self.provider.requests[0]["phase"], "rewriter")
        self.assertEqual(self.provider.requests[0]["max_output_tokens"], 256)
        self.assertEqual(self.client.responses.create.call_args.kwargs["instructions"], query_rewriter.REWRITE_SYSTEM)

    def test_http_followup_routes_rewritten_query_before_retrieval(self):
        standalone = "Berapa batas waktu pengajuan reimbursement?"
        self.client.responses.create.side_effect = [fixtures.response(standalone), fixtures.response(self.answer),
                                                    fixtures.response('{"evidence_ids":["A.pdf|1|1"]}')]
        case = {"question": "Kalau batas waktunya?", "history": [{"role": "user", "content": "Bagaimana reimbursement?"}]}
        with adapter.generation_provider(self.provider), patch("query_router.cari_chunk", return_value=primary(self.row)) as retrieve, patch("rag_chat.urlopen") as ollama:
            trace = benchmark.baseline.run_case(case, collection_with())
        ollama.assert_not_called()
        self.assertEqual(trace["http_status"], 200)
        self.assertEqual(trace["query_context"]["standalone_query"], standalone)
        self.assertEqual(retrieve.call_args.args[1], standalone)
        self.assertEqual([r["phase"] for r in self.provider.requests], ["rewriter", "generation", "evidence"])

    def test_rewriter_retry_and_validation_unchanged(self):
        result = self.rewrite(["Bukan pertanyaan.", "Berapa batas waktu pengajuan reimbursement?"])
        self.assertEqual([r["phase"] for r in self.provider.requests], ["rewriter", "rewriter_retry"])
        self.assertTrue(result["rewrite_retry_used"])
        self.assertFalse(result["rewrite_fallback_used"])
        self.assertEqual(self.client.responses.create.call_args.kwargs["instructions"], query_rewriter.REWRITE_RETRY_SYSTEM)

    def test_two_invalid_rewrites_keep_deterministic_fallback_no_third_request(self):
        result = self.rewrite(["Tidak valid.", "Juga tidak valid."])
        self.assertTrue(result["rewrite_fallback_used"])
        self.assertEqual(len(self.provider.requests), 2)
        self.assertIn("Pertanyaan terbaru (utamakan detail ini):", result["standalone_query"])

    def test_standalone_and_topic_switch_do_not_rewrite(self):
        for question in ("Berapa hari cuti tahunan?", "Kalau laptop kantor hilang harus bagaimana?"):
            result = self.rewrite([], question)
            self.assertFalse(result["rewriting_used"])
            self.assertEqual(result["standalone_query"], question)
        self.client.responses.create.assert_not_called()

    def test_invalid_verifier_keeps_draft_without_second_verification(self):
        trace = self.run_api([fixtures.response(self.answer), fixtures.response('{"invalid":true}'),
                              fixtures.response('{"evidence_ids":["A.pdf|1|1"]}')])
        self.assertEqual(trace["response"]["answer"], self.answer)
        self.assertEqual(trace["verification"]["verifier_verdict"], "invalid")
        self.assertEqual([r["phase"] for r in self.provider.requests], ["generation", "verifier", "evidence"])

    def test_selector_unknown_id_uses_existing_fallback_no_extra_retrieval(self):
        trace = self.run_api([fixtures.response(self.answer), fixtures.response('{"verdict":"pass"}'),
                              fixtures.response('{"evidence_ids":["outside-context"]}')])
        citation = trace["pipeline_result"]["citation"]
        self.assertTrue(citation["fallback_used"])
        self.assertTrue(set(citation["selected_ids"]) <= set(citation["candidate_ids"]))
        self.assertEqual(trace["response"]["sources"][0]["evidence_id"], "A.pdf|1|1")
        self.assertLessEqual(len(trace["response"]["sources"][0]["excerpt"]), 350)

    def test_selector_length_uses_existing_fallback(self):
        trace = self.run_api([fixtures.response(self.answer), fixtures.response('{"verdict":"pass"}'),
                              fixtures.response("partial", "incomplete", reason="max_output_tokens")])
        self.assertTrue(trace["pipeline_result"]["citation"]["fallback_used"])
        self.assertEqual(self.provider.requests[-1]["done_reason"], "length")
        self.assertEqual(len(self.provider.requests), 3)

    def test_default_runtime_and_scope_reset_on_error(self):
        with self.assertRaises(RuntimeError):
            with adapter.generation_provider(self.provider):
                raise RuntimeError("fixture")
        fallback = Mock(return_value="Qwen")
        self.assertEqual(adapter.auxiliary_text("s", "p", 192, "verifier", fallback), "Qwen")
        fallback.assert_called_once_with("s", "p")
        self.assertEqual(rag_chat.MODEL_JAWABAN, "qwen3:4b-instruct")
        self.client.responses.create.assert_not_called()

    def test_embeddings_stay_local_and_top_k_unchanged(self):
        collection = Mock()
        with adapter.generation_provider(self.provider), patch("retriever.buat_embedding", return_value=[0.1, 0.2]) as embed:
            retriever.cari_chunk(collection, "Berapa hari cuti?")
        embed.assert_called_once_with("Berapa hari cuti?")
        self.assertEqual(collection.query.call_args.kwargs["query_embeddings"], [[0.1, 0.2]])
        self.assertEqual(collection.query.call_args.kwargs["n_results"], 3)
        self.assertEqual(retriever.MODEL, "qwen3-embedding:0.6b")
        self.client.responses.create.assert_not_called()

    def test_fatal_auth_latches_even_if_legacy_rewriter_catches_value_error(self):
        self.client.responses.create.side_effect = fixtures.api_error(AuthenticationError, 401)
        with adapter.generation_provider(self.provider), contextlib.redirect_stdout(io.StringIO()) as stdout:
            rag_chat.siapkan_query("Kalau batas waktunya?", [{"role": "user", "content": "Bagaimana reimbursement?"}], rag_chat.minta_rewrite)
            with self.assertRaises(adapter.ProviderFatalError) as caught:
                self.provider.generate("s", "p", 256)
        self.assertEqual(self.client.responses.create.call_count, 1)
        self.assertNotIn(fixtures.PLACEHOLDER, str(caught.exception))
        self.assertNotIn(fixtures.PLACEHOLDER, stdout.getvalue())
        self.assertNotIn(fixtures.PLACEHOLDER, json.dumps(self.provider.requests))

    def test_full_luna_exact_request_and_returned_model_guard(self):
        os.environ["OPENAI_MODEL"] = "gpt-6-astra"
        with self.assertRaises(adapter.ProviderFatalError):
            self.provider.generate("s", "p", 256)
        self.client.responses.create.assert_not_called()
        os.environ["OPENAI_MODEL"] = adapter.ALLOWED_MODEL
        fresh = adapter.OpenAIProvider(adapter.OpenAISettings.from_environment(), self.client, mode=adapter.FULL_LUNA)
        self.client.responses.create.return_value = fixtures.response(model="gpt-6-luna-2026-01-01")
        with self.assertRaises(adapter.ProviderFatalError):
            fresh.generate("s", "p", 256)

    def test_component_usage_includes_rewriter_retry_separately(self):
        rows = [{"phase": phase, "input_tokens": 10, "cached_input_tokens": 2,
                 "output_tokens": 3, "reasoning_tokens": 0} for phase in benchmark.COMPONENTS.values()]
        usage = benchmark.component_usage(rows)
        self.assertEqual(len(usage), 7)
        self.assertTrue(all(row["total_requests"] == 1 and row["input_tokens"] == 10 for row in usage.values()))
        self.assertEqual(sum(row["total_requests"] for row in usage.values()), 7)
        self.assertEqual(benchmark.component_usage([])["rewriter_retry"]["total_requests"], 0)

    def test_preflight_requires_usage_and_one_request_no_automatic_live(self):
        value = fixtures.response()
        value.usage = None
        self.client.responses.create.return_value = value
        with self.assertRaisesRegex(adapter.ProviderFatalError, "usage"):
            benchmark.model_preflight(self.provider)
        self.assertEqual(self.client.responses.create.call_count, 1)
        with patch.object(benchmark, "OpenAIProvider") as live, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(benchmark.main([]), 2)
        live.assert_not_called()

    def test_all_non_llm_code_prompts_and_old_artifacts_unchanged(self):
        before = json.loads(benchmark.PREFLIGHT.read_text(encoding="utf-8"))
        from test_twohop_expansion import assert_historical_pipeline_with_twohop
        assert_historical_pipeline_with_twohop(self, before)
        self.assertFalse(benchmark.previous.pipeline_compatible(before))  # no weakening of the historical guard
        self.assertEqual(benchmark.previous.protected_hashes(before), before["protected"])
        self.assertEqual({name: benchmark.migration.digest(benchmark.ROOT / name) for name in before["historical_reports"]}, before["historical_reports"])
        self.assertEqual(benchmark.migration.digest(benchmark.ROOT / ".env"), before["local_env_digest"])


if __name__ == "__main__":
    unittest.main()
