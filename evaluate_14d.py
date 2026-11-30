"""Observer 14D: jalankan evaluator lama tanpa mengubah scoring/rubric.

python evaluate_14d.py [--debug]
"""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

import evaluate_14c
import evaluate_hard_rag as evaluator
import rag_chat


ROOT = Path(__file__).resolve().parent
PROTECTED_SHA256 = {
    **evaluate_14c.PROTECTED_SHA256,
    "evaluation_hard_result_14c.json": "439c5ceecc34ad0ec4d392d884161758e4ffedfed35d3bf4aa218b3002140a55",
    "evaluation_hard_result_14c_initial.json": "ef61bcec9eb53c9bb1f3e42a6fcc02a508bbe5c274d0c90d91d794b4726b5494",
    "evaluate_14c.py": "43cccefecb238069135469ef3da4d33fb147c0f1af28943a14a9245d8af0a178",
    "context_expansion.py": "46dd9aa34d5dbf3994bf1cab958d8d5072c8207f9ae7eb435364a2b726a0f553",
}


def protected_hashes():
    return {name: evaluator.sha256(ROOT / name) for name in PROTECTED_SHA256}


def observe_generation(run, case, collection, debug=False):
    """Pass-through: simpan prompt final dan metadata respons HTTP asli."""
    original_answer, original_open = rag_chat.tanya_qwen, rag_chat.urlopen
    trace = {"requests": [], "answer_prompt": None, "generation_context": None}

    def answer(question, context):
        trace.update(answer_prompt=question, generation_context=context,
                     generation_budget=rag_chat.GENERATION_BUDGET.get())
        return original_answer(question, context)

    class ResponseObserver:
        def __init__(self, response, payload):
            self.response, self.payload = response, payload

        def __enter__(self):
            self.response.__enter__()
            return self

        def __exit__(self, *args):
            return self.response.__exit__(*args)

        def read(self):
            raw = self.response.read()
            data = json.loads(raw.decode("utf-8"))
            trace["requests"].append({
                "purpose": "answer" if self.payload["system"] == rag_chat.SYSTEM_PROMPT else "rewrite",
                "requested_model": self.payload["model"], "options": self.payload["options"],
                "think": self.payload["think"], "stream": self.payload["stream"],
                **{key: data.get(key) for key in ("model", "done", "done_reason", "eval_count", "prompt_eval_count")},
            })
            return raw

    def open_response(request, **kwargs):
        return ResponseObserver(original_open(request, **kwargs), json.loads(request.data))

    with patch.object(rag_chat, "tanya_qwen", answer), patch.object(rag_chat, "urlopen", open_response):
        observed = evaluate_14c.observe_context(run, case, collection, debug=debug)
    observed["generation_trace"] = trace
    return observed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_hard_result_14d.json")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    protected_paths = {(ROOT / name).resolve() for name in PROTECTED_SHA256}
    if args.output.resolve() in protected_paths or args.output.suffix.casefold() != ".json":
        print("Output harus JSON baru; dataset, evaluator, hasil 14A/B/C dilindungi.")
        return 2
    before = protected_hashes()
    if before != PROTECTED_SHA256:
        print("Snapshot dataset/evaluator/hasil lama/expansion berbeda; dibatalkan.")
        return 2
    previous = json.loads((ROOT / "evaluation_hard_result_14c.json").read_text(encoding="utf-8"))
    original_run = evaluator.run_pipeline
    def observe(case, collection, debug=False):
        return observe_generation(original_run, case, collection, debug=debug)
    with patch.object(evaluator, "run_pipeline", observe):
        status = evaluator.main(["--output", str(args.output)] + (["--debug"] if args.debug else []))
    if status not in (0, 1):
        return status
    report = json.loads(args.output.read_text(encoding="utf-8"))
    after = protected_hashes()
    report.update({
        "stage": "14D", "protected_files_before": before, "protected_files_after": after,
        "protected_files_unchanged": before == after == PROTECTED_SHA256,
        "knowledge_base_matches_14c": report["knowledge_base_before"] == previous["knowledge_base_after"],
        "documents_match_14c": report["document_hashes_before"] == previous["document_hashes_after"],
        "before_14d": {group: {key: previous[group][key] for key in ("total", "passed", "failed")}
                       for group in ("baseline", "hard", "combined")},
        "stage_notes": [
            "14D changes generation budget/context presentation and rewrite retry/fallback only.",
            "Frozen original evaluators score all 25+32 cases; no rubric/data changes.",
            "Primary retrieval metrics remain primary-only; expansion and actual answer context are recorded separately.",
            "generation_trace is passive observation of original requests/responses, without generation retries.",
            "Inherited grading_notes describe the historical 14B rubric, not restrictions on authorized 14D changes.",
        ],
    })
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not all(report[key] for key in ("protected_files_unchanged", "knowledge_base_matches_14c", "documents_match_14c")):
        print("Integritas snapshot 14C tidak cocok.")
        return 2
    print("Verified: frozen evaluators/datasets/14A-C results/expansion unchanged; KB 42 records, 6 PDFs unchanged.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
