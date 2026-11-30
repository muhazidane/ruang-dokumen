import contextlib
import io
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import httpx2
from openai import APIConnectionError, AuthenticationError, BadRequestError, NotFoundError, RateLimitError
from openai.types.responses import Response

import evaluate_16d as benchmark
import llm_provider as provider
import rag_chat
from test_answer_verifier import collection_with, primary, record


# Placeholder noncredential; bukan key nyata dan tidak pernah digunakan live.
PLACEHOLDER = "unit-placeholder-not-a-credential"


def response(text="OK", status="completed", model=provider.ALLOWED_MODEL, reason=None):
    blocks = [NS(type="reasoning", summary=[]), NS(type="message", content=[
        NS(type="output_text", text=text)])]
    return Response.model_construct(status=status, model=model, output=blocks,
        incomplete_details=NS(reason=reason), usage=NS(input_tokens=100, output_tokens=12,
        input_tokens_details=NS(cached_tokens=20), output_tokens_details=NS(reasoning_tokens=0)))


def api_error(cls, status):
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    return cls(PLACEHOLDER, response=httpx2.Response(status, request=request), body=None)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"OPENAI_API_KEY": PLACEHOLDER, "OPENAI_MODEL": provider.ALLOWED_MODEL}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.client = Mock()
        self.client.responses.create.return_value = response()
        self.sleep = Mock()
        self.provider = provider.OpenAIProvider(provider.OpenAISettings.from_environment(), self.client, self.sleep)

    def test_default_ollama_selection_ignores_openai_environment(self):
        fallback = Mock(return_value="Qwen")
        self.assertEqual(provider.generate_text("s", "p", 256, "generation", fallback), "Qwen")
        fallback.assert_called_once_with("s", "p")
        self.client.responses.create.assert_not_called()

    def test_explicit_selection_resets_even_after_exception(self):
        with self.assertRaises(RuntimeError):
            with provider.generation_provider(self.provider):
                self.assertEqual(provider.generate_text("s", "p", 384, "generation", Mock()), "OK")
                raise RuntimeError("fixture")
        self.assertIsNone(provider.ACTIVE_GENERATOR.get())
        with self.assertRaises(ValueError):
            with provider.generation_provider("unknown"):
                pass

    def test_allowlist_missing_or_invalid_model_before_sdk(self):
        for model in (None, "", "gpt-6-astra", "gpt-6-sol", "chat-latest", "gpt-6-luna ", "GPT-6-LUNA"):
            with self.subTest(model=model), patch.dict(os.environ, {}, clear=True), patch("openai.OpenAI") as sdk:
                os.environ["OPENAI_API_KEY"] = PLACEHOLDER
                if model is not None:
                    os.environ["OPENAI_MODEL"] = model
                with self.assertRaisesRegex(provider.ProviderFatalError, "only gpt-6-luna"):
                    provider.OpenAISettings.from_environment()
                sdk.assert_not_called()

    def test_missing_api_key_stops_before_sdk(self):
        del os.environ["OPENAI_API_KEY"]
        with self.assertRaisesRegex(provider.ProviderFatalError, "OPENAI_API_KEY"):
            provider.OpenAISettings.from_environment()

    def test_guard_rechecked_each_request(self):
        os.environ["OPENAI_MODEL"] = "gpt-6-sol"
        with self.assertRaises(provider.ProviderFatalError):
            self.provider.generate("s", "p", 256)
        self.client.responses.create.assert_not_called()

    def test_native_responses_parsing_and_exact_payload(self):
        self.assertEqual(self.provider.generate("system unchanged", "prompt unchanged", 256), "OK")
        self.client.responses.create.assert_called_once_with(model="gpt-6-luna",
            instructions="system unchanged", input="prompt unchanged", max_output_tokens=256,
            temperature=0, reasoning={"effort": "none"}, stream=False, store=False)
        self.assertEqual(self.provider.requests[0]["response_model"], "gpt-6-luna")
        self.assertEqual(self.provider.requests[0]["done_reason"], "stop")

    def test_sdk_client_timeout_no_implicit_retries_official_endpoint(self):
        with patch("openai.OpenAI") as sdk:
            provider.OpenAIProvider(provider.OpenAISettings.from_environment())
        self.assertEqual(sdk.call_args.kwargs["timeout"], 120)
        self.assertEqual(sdk.call_args.kwargs["max_retries"], 0)
        self.assertEqual(sdk.call_args.kwargs["base_url"], "https://api.openai.com/v1")

    def test_wrong_response_model_stops_no_fallback(self):
        self.client.responses.create.return_value = response(model="gpt-6-astra")
        with self.assertRaises(provider.ProviderFatalError):
            self.provider.generate("s", "p", 256)
        self.assertEqual(self.client.responses.create.call_count, 1)
        self.sleep.assert_not_called()

    def test_auth_model_access_and_bad_request_fail_immediately_without_credentials(self):
        for cls, status in ((AuthenticationError, 401), (NotFoundError, 404), (BadRequestError, 400)):
            with self.subTest(status=status):
                self.client.responses.create.reset_mock()
                self.client.responses.create.side_effect = api_error(cls, status)
                with self.assertRaises(provider.ProviderFatalError) as caught:
                    self.provider.generate("s", "p", 256)
                self.assertNotIn(PLACEHOLDER, str(caught.exception))
                self.assertNotIn(PLACEHOLDER, json.dumps(self.provider.requests))
                self.assertEqual(self.client.responses.create.call_count, 1)
        self.sleep.assert_not_called()

    def test_rate_limit_backoff_three_attempts_and_usage(self):
        error = api_error(RateLimitError, 429)
        self.client.responses.create.side_effect = [error, error, response()]
        self.assertEqual(self.provider.generate("s", "p", 512), "OK")
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [1, 2])
        usage = provider.aggregate_usage(self.provider.requests)
        self.assertEqual(usage, dict(total_requests=3, responses_with_usage=1, usage_missing_requests=2,
            input_tokens=100, cached_input_tokens=20, output_tokens=12, reasoning_tokens=0))

    def test_connection_retry_bounded(self):
        self.client.responses.create.side_effect = APIConnectionError(request=httpx2.Request("POST", "https://api.openai.com/v1/responses"))
        with self.assertRaises(provider.ProviderFatalError):
            self.provider.generate("s", "p", 256)
        self.assertEqual(self.client.responses.create.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_truncation_never_returns_partial_answer_and_tracks_usage(self):
        self.client.responses.create.return_value = response("Parsial", "incomplete", reason="max_output_tokens")
        with self.assertRaisesRegex(ValueError, "done_reason=length"):
            self.provider.generate("s", "p", 256)
        self.assertEqual(self.provider.requests[0]["output_tokens"], 12)
        self.assertNotIn("output", self.provider.requests[0])

    def test_empty_output_is_rejected(self):
        self.client.responses.create.return_value = response("")
        with self.assertRaisesRegex(ValueError, "teks jawaban"):
            self.provider.generate("s", "p", 256)

    def test_auxiliary_components_and_oversized_budget_rejected(self):
        for purpose, budget in (("verifier", 192), ("evidence", 256), ("rewriting", 256), ("generation", 1024)):
            with self.assertRaises(provider.ProviderFatalError):
                self.provider.generate("s", "p", budget, purpose)
        self.client.responses.create.assert_not_called()

    def test_preflight_exactly_one_small_request(self):
        result = benchmark.model_preflight(self.provider)
        self.assertTrue(result["passed"])
        self.assertEqual(len(self.provider.requests), 1)
        self.assertEqual(self.provider.requests[0]["max_output_tokens"], 32)
        self.assertEqual(self.provider.requests[0]["phase"], "preflight")

    def test_failed_preflight_no_evaluation_and_no_live_without_flag(self):
        self.client.responses.create.side_effect = api_error(NotFoundError, 404)
        with self.assertRaises(provider.ProviderFatalError):
            benchmark.model_preflight(self.provider)
        with patch.object(benchmark, "OpenAIProvider") as live, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(benchmark.main([]), 2)
        live.assert_not_called()

    def test_artifact_and_settings_do_not_expose_credential(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "safe.json"
            benchmark.write_report(target, {"error": PLACEHOLDER, "nested": [PLACEHOLDER]}, PLACEHOLDER)
            self.assertNotIn(PLACEHOLDER, target.read_text())
        self.assertNotIn(PLACEHOLDER, repr(provider.OpenAISettings.from_environment()))

    def test_api_thread_uses_luna_for_draft_revision_and_qwen_for_verifier(self):
        self.client.responses.create.side_effect = [response("Draft."), response("Final lengkap.")]
        http = Mock()
        http.__enter__ = Mock(return_value=http)
        http.__exit__ = Mock(return_value=False)
        http.read.return_value = json.dumps({"done": True, "done_reason": "stop", "model": rag_chat.MODEL_JAWABAN,
            "response": '{"verdict":"revise","missing_points":["prosedur lengkap"]}'}).encode()
        case = {"question": "Jelaskan reimbursement dan cuti.", "history": []}
        with provider.generation_provider(self.provider), \
             patch("rag_chat.budget_generation", return_value=(512, "historical Luna fixture")), \
             patch("query_router.cari_chunk", return_value=primary(record())), \
             patch("rag_chat.urlopen", return_value=http) as ollama, \
             patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}'):
            trace = benchmark.baseline.run_case(case, collection_with())
        self.assertEqual(trace["http_status"], 200)
        self.assertEqual(trace["response"]["answer"], "Final lengkap.")
        self.assertEqual([r["phase"] for r in self.provider.requests], ["generation", "revision"])
        self.assertEqual([r["max_output_tokens"] for r in self.provider.requests], [512, 512])
        self.assertEqual(ollama.call_count, 1)
        payload = json.loads(ollama.call_args.args[0].data)
        self.assertEqual(payload["model"], "qwen3:4b-instruct")
        self.assertEqual(payload["options"]["num_predict"], 192)
        self.assertIsNone(provider.ACTIVE_GENERATOR.get())

    def test_rewriter_stays_qwen_with_luna_selected(self):
        http = Mock()
        http.__enter__ = Mock(return_value=http)
        http.__exit__ = Mock(return_value=False)
        http.read.return_value = json.dumps({"done": True, "response": "Berapa batas waktu pengajuan reimbursement?"}).encode()
        history = [{"role": "user", "content": "Bagaimana cara reimbursement?"}]
        with provider.generation_provider(self.provider), patch("rag_chat.urlopen", return_value=http) as ollama:
            result = rag_chat.siapkan_query("Kalau batas waktunya?", history, rag_chat.minta_generation)
        self.assertTrue(result["rewriting_used"])
        ollama.assert_called_once()
        self.client.responses.create.assert_not_called()

    def test_16c_pipeline_prompt_and_all_historical_artifacts_unchanged(self):
        before = json.loads(benchmark.PREFLIGHT.read_text(encoding="utf-8"))
        from test_twohop_expansion import assert_historical_pipeline_with_twohop
        assert_historical_pipeline_with_twohop(self, before)
        self.assertFalse(benchmark.pipeline_compatible(before))  # old live guard still rejects changed expansion
        self.assertEqual(benchmark.protected_hashes(before), before["protected"])
        qwen = json.loads((benchmark.ROOT / "evaluation_v2_result_16c.json").read_text(encoding="utf-8"))
        previous = next(row for row in qwen["cases"] if row["id"] == "SF02")
        original_sha = previous["trace"]["generation_calls"][0]["system_sha256"]
        self.assertEqual(hashlib.sha256(rag_chat.SYSTEM_PROMPT.encode()).hexdigest(), original_sha)
        self.assertEqual(rag_chat.MODEL_JAWABAN, "qwen3:4b-instruct")


if __name__ == "__main__":
    unittest.main()
