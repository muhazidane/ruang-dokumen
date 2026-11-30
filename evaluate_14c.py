"""Jalankan evaluator 14B tanpa perubahan rubric, tambahkan jejak context 14C.

Jalankan: python evaluate_14c.py [--debug]
Semua metrik retrieval tetap memakai PRIMARY; neighbor tidak diberi ranking.
"""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

import evaluate_hard_rag as evaluator
import rag_chat


ROOT = Path(__file__).resolve().parent
PROTECTED_SHA256 = {
    "evaluation_cases.json": "ef7eab17138368a7aacb8f98aa52d320625580d0a746596d8d9fb7021fbb4a6f",
    "evaluation_hard_cases.json": "22079d98e87a9768f1e3220ef2df73e95a2157927a53904b51f9c7db7844644f",
    "evaluation_result.json": "248584c55fa5365b0c012d02d09dbb747c48483ba3871900195fbc1280f36298",
    "evaluation_hard_result.json": "a6dc60a281ffd860b3f7bc520b1fb0575fbf3104308ad08f8be248452b1738fa",
    "evaluation_hard_result_initial.json": "19f704fb182be285a352f03f32ff171c2cb809df512350b2e099ba78eac9e71b",
    "evaluate_rag.py": "b476583c740c3cc829dbd405047c8e915de08546947449992509f4a07b893ce5",
    "evaluate_hard_rag.py": "4b718e05e0f52055e5d244276669dd0cce7b731b6b615197b1017b35d8c8bf1d",
}


def protected_hashes():
    return {name: evaluator.sha256(ROOT / name) for name in PROTECTED_SHA256}


def observe_context(run, case, collection, debug=False):
    """Observer saja: return original tidak diubah, tidak ada query tambahan."""
    original = rag_chat.perluas_context
    expanded_records = []
    def observe(*args, **kwargs):
        result = original(*args, **kwargs)
        primary_ranks = {record_id: index + 1 for index, record_id in enumerate(args[1]["ids"][0])}
        for index, record_id in enumerate(result["ids"][0]):
            expanded_records.append({"id": record_id, **result["metadatas"][0][index],
                "text": result["documents"][0][index], "origin": result["origins"][0][index],
                "primary_rank": primary_ranks.get(record_id), "distance": result["distances"][0][index],
                "parent_ids": result["parent_ids"][0][index]})
        return result
    with patch.object(rag_chat, "perluas_context", observe):
        observed = run(case, collection, debug=debug)
    observed["primary_retrieval"] = observed["retrieved_sources"]
    observed["expanded_context"] = expanded_records
    observed["adjacent_context"] = [row for row in expanded_records if row["origin"] == "adjacent"]
    observed["final_context_chunk_ids"] = [row["id"] for row in expanded_records]
    return observed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_hard_result_14c.json")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    if args.output.resolve() in {(ROOT / name).resolve() for name in PROTECTED_SHA256} or args.output.suffix.casefold() != ".json":
        print("Output harus JSON baru; jangan menimpa dataset, evaluator atau hasil 14A/14B.")
        return 2
    before = protected_hashes()
    if before != PROTECTED_SHA256:
        print("File dataset/evaluator/hasil lama berubah; evaluasi dibatalkan.")
        return 2
    original_run = evaluator.run_pipeline
    def with_context(case, collection, debug=False):
        return observe_context(original_run, case, collection, debug)
    with patch.object(evaluator, "run_pipeline", with_context):
        status = evaluator.main(["--output", str(args.output)] + (["--debug"] if args.debug else []))
    if status not in (0, 1):
        return status
    report = json.loads(args.output.read_text(encoding="utf-8"))
    previous = json.loads((ROOT / "evaluation_hard_result.json").read_text(encoding="utf-8"))
    after = protected_hashes()
    report.update({
        "stage": "14C", "protected_files_before": before, "protected_files_after": after,
        "protected_files_unchanged": before == after == PROTECTED_SHA256,
        "knowledge_base_matches_14b": report["knowledge_base_before"] == previous["knowledge_base_after"],
        "documents_match_14b": report["document_hashes_before"] == previous["document_hashes_after"],
        "before_14b": {name: {key: previous[name][key] for key in ("total", "passed", "failed", "metrics")}
                       for name in ("baseline", "hard")},
        "stage_notes": ["Evaluator, rubric, datasets and historical results are unchanged; only authorized 14C pipeline fixes applied.",
            "All retrieval metrics and retrieved_context refer to PRIMARY, preserving 14B scoring. Neighbors have no similarity ranking.",
            "expanded_context/final_context_chunk_ids record actual generation context, including adjacent chunks.",
            "Inherited grading_notes describe the existing 14B rubric/history, not a claim that pipeline code stayed identical to 14B."]
    })
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not all(report[key] for key in ("protected_files_unchanged", "knowledge_base_matches_14b", "documents_match_14b")):
        print("Integritas data/rubric/hasil lama tidak cocok dengan snapshot 14B.")
        return 2
    print("Verified: dataset, rubric, historical results, 42 records and 6 PDFs unchanged.")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
