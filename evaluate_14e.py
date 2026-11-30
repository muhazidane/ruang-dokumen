"""Observer 14E: jalankan rubric/dataset lama tanpa perubahan scoring.

python evaluate_14e.py [--debug]
"""
import argparse
import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import evaluate_14c
import evaluate_14d
import evaluate_hard_rag as evaluator
import rag_chat
from answer_verifier import REVISION_SYSTEM, VERIFIER_SYSTEM


ROOT = Path(__file__).resolve().parent
PREVIOUS = json.loads((ROOT / "evaluation_hard_result_14d.json").read_text(encoding="utf-8"))
PROTECTED_SHA256 = {
    **evaluate_14d.PROTECTED_SHA256,
    "evaluate_14d.py": "a4b458d9b91258dedbafb60dacfa8d359cb5b61e0d35f44dd9ae9eb033215036",
    "evaluation_hard_result_14d.json": "cddc1f5e0bf3f2428dbc2ba06004dda5d5adfc3a408c48cf5147a5d84de86831",
    # Seluruh fondasi runtime 14D dibekukan, kecuali integrasi di rag_chat.
    **{name: digest for name, digest in PREVIOUS["pipeline_sha256_after"].items() if name != "rag_chat.py"},
}


def protected_hashes():
    return {name: evaluator.sha256(ROOT / name) for name in PROTECTED_SHA256}


def observe_quality(run, case, collection, debug=False):
    """Observer pasif; tidak mengubah prompt, respons atau retrieval."""
    original_quality, original_open, original_answer = rag_chat.periksa_jawaban, rag_chat.urlopen, rag_chat.tanya_qwen
    quality = {}
    requests = []
    answer_trace = {"answer_prompt": None, "generation_context": None}

    def observe_answer(question, context):
        answer_trace.update(answer_prompt=question, generation_context=context)
        return original_answer(question, context)

    def observe_check(*args, **kwargs):
        result = original_quality(*args, **kwargs)
        quality.update(result)
        return result

    class ResponseObserver:
        def __init__(self, response, entry):
            self.response, self.entry = response, entry

        def __enter__(self):
            self.response.__enter__()
            return self

        def __exit__(self, *args):
            return self.response.__exit__(*args)

        def read(self):
            raw = self.response.read()
            data = json.loads(raw.decode("utf-8"))
            if isinstance(data, dict):
                self.entry.update({key: data.get(key) for key in ("model", "done_reason", "eval_count", "prompt_eval_count")})
            return raw

    def observe_open(request, **kwargs):
        payload = json.loads(request.data)
        purpose = {VERIFIER_SYSTEM: "verifier", REVISION_SYSTEM: "revision",
                   rag_chat.SYSTEM_PROMPT: "generation"}.get(payload["system"], "rewrite")
        entry = {"purpose": purpose, "requested_model": payload["model"],
                 "options": payload["options"], "think": payload["think"], "stream": payload["stream"], "format": payload.get("format")}
        if purpose in ("verifier", "revision"):
            entry["context_matches_generation"] = json.loads(payload["prompt"])["context"] == answer_trace["generation_context"]
        requests.append(entry)
        try:
            return ResponseObserver(original_open(request, **kwargs), entry)
        except OSError as error:
            entry["error"] = type(error).__name__
            raise

    with patch.object(rag_chat, "periksa_jawaban", observe_check), patch.object(rag_chat, "urlopen", observe_open), patch.object(rag_chat, "tanya_qwen", observe_answer):
        observed = evaluate_14c.observe_context(run, case, collection, debug=debug)
    # token_usage ditambahkan oleh caller setelah periksa_jawaban kembali.
    quality["token_usage"] = [{"phase": entry["purpose"], **entry} for entry in requests
                             if entry["purpose"] != "rewrite"]
    quality.setdefault("verification_required", False)
    quality.setdefault("verifier_verdict", "skipped")
    observed["quality_control"] = quality
    observed["generation_trace"] = {"requests": requests, **answer_trace}
    return observed


def summarize_verification(rows):
    counts = Counter()
    for row in rows:
        quality = row.get("quality_control", {})
        used = any(entry["purpose"] == "verifier" for entry in row["generation_trace"]["requests"])
        if not used:
            counts["without_verifier"] += 1
        elif quality.get("verifier_verdict") == "pass":
            counts["verifier_pass"] += 1
        elif quality.get("verifier_verdict") == "revise":
            counts["verifier_requested_revision"] += 1
        else:
            counts["verifier_invalid_or_failed"] += 1
        counts["revision_succeeded"] += bool(quality.get("revision_succeeded"))
    return {key: counts[key] for key in ("without_verifier", "verifier_pass", "verifier_requested_revision",
                                       "verifier_invalid_or_failed", "revision_succeeded")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_hard_result_14e.json")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    if args.output.suffix.casefold() != ".json" or args.output.resolve() in {(ROOT / name).resolve() for name in PROTECTED_SHA256}:
        print("Output harus JSON baru; dataset, rubric dan hasil 14A-D dilindungi.")
        return 2
    before = protected_hashes()
    if before != PROTECTED_SHA256:
        print("Snapshot fondasi/dataset/evaluator/hasil lama berbeda; evaluasi dibatalkan.")
        return 2
    original_run = evaluator.run_pipeline
    def observe(case, collection, debug=False):
        return observe_quality(original_run, case, collection, debug=debug)
    with patch.object(evaluator, "run_pipeline", observe):
        status = evaluator.main(["--output", str(args.output)] + (["--debug"] if args.debug else []))
    if status not in (0, 1):
        return status
    report = json.loads(args.output.read_text(encoding="utf-8"))
    rows = report["baseline"]["cases"] + report["hard"]["cases"]
    previous_rows = {row["id"]: row for group in ("baseline", "hard") for row in PREVIOUS[group]["cases"]}
    after = protected_hashes()
    report.update({
        "stage": "14E", "protected_files_before": before, "protected_files_after": after,
        "protected_files_unchanged": before == after == PROTECTED_SHA256,
        "knowledge_base_matches_14d": report["knowledge_base_before"] == PREVIOUS["knowledge_base_after"],
        "documents_match_14d": report["document_hashes_before"] == PREVIOUS["document_hashes_after"],
        "before_14e": {group: {key: PREVIOUS[group][key] for key in ("total", "passed", "failed")}
                       for group in ("baseline", "hard", "combined")},
        "verification_summary": summarize_verification(rows),
        "new_official_failures": [row["id"] for row in rows if not row["passed"] and previous_rows[row["id"]]["passed"]],
        "primary_ids_match_14d": all([entry["id"] for entry in row["retrieved_sources"]] ==
                                     [entry["id"] for entry in previous_rows[row["id"]]["retrieved_sources"]] for row in rows),
        "expanded_ids_match_14d": all(row["final_context_chunk_ids"] == previous_rows[row["id"]]["final_context_chunk_ids"] for row in rows),
        "stage_notes": [
            "Existing evaluators/rubric/datasets and 14A-D results unchanged; scores are original evaluator output.",
            "Only conditional post-draft verification + single revision integrated. No retrieval retries or second verification.",
            "quality_control holds actual draft, validated verdict, missing points, revision status and final answer.",
            "HTTP observations contain token metadata only, no hidden thinking; all retrieval metrics remain primary-only.",
            "Inherited grading_notes describe the historical 14B rubric, not restrictions on authorized 14E integration.",
        ],
    })
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Verification summary:", report["verification_summary"])
    if not all(report[key] for key in ("protected_files_unchanged", "knowledge_base_matches_14d", "documents_match_14d")):
        print("Integritas snapshot 14D tidak cocok.")
        return 2
    print("Verified: frozen foundation/evaluators/datasets/14A-D results and KB snapshot unchanged.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
