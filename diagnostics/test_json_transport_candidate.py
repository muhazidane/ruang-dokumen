"""Mock-only review of a proposed compatibility patch; frozen engine is untouched."""
import difflib
import hashlib
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_llm_provider import response, PLACEHOLDER
from evidence_selector import SELECTOR_SYSTEM
from answer_verifier import VERIFIER_SYSTEM

archive = ROOT / "diagnostics" / "16e_failed_transport_20261021"
source = (archive / "llm_provider.py").read_text(encoding="utf-8") if archive.exists() else (ROOT / "llm_provider.py").read_text(encoding="utf-8")
old = '''                options = {}
                if purpose in ("verifier", "evidence"):
                    # Ekuivalen format=json Ollama, tanpa prompt/schema baru.
                    options["text"] = {"format": {"type": "json_object"}}
                response = self.client.responses.create(
                    model=ALLOWED_MODEL, instructions=system, input=prompt,
'''
new = '''                options = {"instructions": system, "input": prompt}
                if purpose in ("verifier", "evidence"):
                    # JSON mode requires 'json' in input messages. Keep the
                    # existing system/user text exactly, without duplication.
                    options = {"input": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}],
                               "text": {"format": {"type": "json_object"}}}
                response = self.client.responses.create(
                    model=ALLOWED_MODEL,
'''
assert source.count(old) == 1
candidate = source.replace(old, new)
patch_text = "".join(difflib.unified_diff(source.splitlines(True), candidate.splitlines(True),
                                       fromfile="a/llm_provider.py", tofile="b/llm_provider.py"))
(ROOT / "diagnostics" / "json_transport_16e_proposed.patch").write_text(patch_text, encoding="utf-8")
adapter = types.ModuleType("json_transport_candidate")
sys.modules[adapter.__name__] = adapter
exec(compile(candidate, "<candidate-only>", "exec"), adapter.__dict__)


class CandidateTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"OPENAI_MODEL": "gpt-6-luna", "OPENAI_API_KEY": PLACEHOLDER})
        env.start()
        self.addCleanup(env.stop)
        self.client = Mock()
        self.client.responses.create.return_value = response('{"ok":true}')
        self.provider = adapter.OpenAIProvider(adapter.OpenAISettings.from_environment(), self.client, mode=adapter.FULL_LUNA)

    def test_json_components_keep_exact_text_once_in_input(self):
        for phase, system, budget in (("verifier", VERIFIER_SYSTEM, 192), ("evidence", SELECTOR_SYSTEM, 256)):
            prompt = '{"original_question":"Berapa hari cuti?"}'
            self.provider.generate(system, prompt, budget, phase)
            sent = self.client.responses.create.call_args.kwargs
            self.assertNotIn("instructions", sent)
            self.assertEqual(sent["input"], [{"role": "system", "content": system}, {"role": "user", "content": prompt}])
            self.assertIn("json", json.dumps(sent["input"]).lower())
            self.assertEqual(sent["text"], {"format": {"type": "json_object"}})
            self.assertEqual(sent["max_output_tokens"], budget)

    def test_non_json_payloads_unchanged(self):
        for phase in ("preflight", "rewriter", "rewriter_retry", "generation", "revision"):
            self.provider.generate("system unchanged", "prompt unchanged", 256, phase)
            self.assertEqual(self.client.responses.create.call_args.kwargs,
                {"model": "gpt-6-luna", "instructions": "system unchanged", "input": "prompt unchanged",
                 "max_output_tokens": 256, "temperature": 0, "reasoning": {"effort": "none"}, "stream": False, "store": False})

    def test_prompt_hashes_and_options_unchanged(self):
        self.provider.generate(SELECTOR_SYSTEM, "candidate chunks", 256, "evidence")
        row = self.provider.requests[-1]
        self.assertEqual(row["system_sha256"], hashlib.sha256(SELECTOR_SYSTEM.encode()).hexdigest())
        self.assertEqual(row["prompt_sha256"], hashlib.sha256(b"candidate chunks").hexdigest())
        sent = self.client.responses.create.call_args.kwargs
        self.assertEqual((sent["model"], sent["temperature"], sent["reasoning"], sent["store"], sent["stream"]),
                         ("gpt-6-luna", 0, {"effort": "none"}, False, False))

    def test_authorized_patch_matches_candidate_exactly(self):
        frozen = json.loads((archive / "corpus_full_luna_evaluation_manifest_16e.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256((archive / "llm_provider.py").read_bytes()).hexdigest(), frozen["foundation_sha256"]["llm_provider.py"])
        self.assertEqual((ROOT / "llm_provider.py").read_text(encoding="utf-8"), candidate)

    def test_other_models_rejected_before_sdk(self):
        os.environ["OPENAI_MODEL"] = "gpt-6-astra"
        with self.assertRaises(adapter.ProviderFatalError):
            self.provider.generate(SELECTOR_SYSTEM, "prompt", 256, "evidence")
        self.client.responses.create.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
