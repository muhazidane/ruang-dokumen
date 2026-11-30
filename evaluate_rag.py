"""Evaluasi pipeline saat ini, tanpa ingestion atau perubahan algoritma RAG."""
import argparse
import hashlib
import json
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import rag_chat
from pdf_reader import DOCUMENTS_FOLDER
from vector_store import CHROMA_FOLDER, COLLECTION_NAME


ROOT = Path(__file__).resolve().parent
CATEGORIES = {"single_topic", "multi_topic", "not_found", "overview", "conversation_followup"}
RETRIEVAL_CATEGORIES = {"single_topic", "multi_topic", "conversation_followup"}
METRIC_DEFINITIONS = {
    "retrieval_hit_at_1": "Any expected file at rank 1; excludes overview/not_found.",
    "retrieval_hit_at_3": "Any expected file in first 3 context chunks; excludes overview/not_found.",
    "answer_correctness": "All expected term groups match factual/multi/follow-up answers; nested groups are OR alternatives.",
    "not_found_correctness": "Normalized answer equals the pipeline's information-not-found message, without extra claims.",
    "multi_topic_source_coverage": "ALL required sources appear in the full merged context, after pipeline deduplication/limit.",
    "multi_topic_correctness": "Source coverage, answer terms, routing and execution all pass.",
    "overview_correctness": "Expected labels/sources match and returned source files equal ALL active indexed files.",
    "conversation_followup_correctness": "Retrieval, answer, expected rewriting flag and standalone-query terms all pass.",
    "case_pass": "All applicable required checks pass. Hit@1 is diagnostic; single/follow-up require Hit@3; multi requires full-context source coverage.",
}


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", text).split())


def term_matches(text, term):
    text, term = normalize(text), normalize(term)
    return bool(term) and f" {term} " in f" {text} "


def match_terms(text, groups):
    missing = [group for group in groups
               if not any(term_matches(text, term) for term in (group if isinstance(group, list) else [group]))]
    return {"passed": not missing, "missing": missing}


def source_matches(expected, actual):
    expected = {"source_file": expected} if isinstance(expected, str) else expected
    return (expected["source_file"].casefold() == actual["source_file"].casefold()
            and ("page_number" not in expected or expected["page_number"] == actual.get("page_number")))


def match_sources(expected, retrieved, require_all=False):
    if not expected:
        return False  # Tidak ada gold source bukan berarti hit otomatis.
    found = [any(source_matches(source, actual) for actual in retrieved) for source in expected]
    return all(found) if require_all else any(found)


def is_not_found(answer):
    return normalize(answer) == normalize(rag_chat.TIDAK_DITEMUKAN)


def load_cases(path):
    dataset = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = dataset.get("cases") if isinstance(dataset, dict) else None
    if not isinstance(cases, list) or not cases:
        raise ValueError("Dataset harus memiliki daftar cases yang tidak kosong.")
    seen = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Setiap case harus berupa objek JSON.")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not case_id.strip() or case_id in seen:
            raise ValueError("Setiap case harus memiliki ID unik dan tidak kosong.")
        seen.add(case_id)
        if case.get("category") not in CATEGORIES or not isinstance(case.get("question"), str) or not case["question"].strip():
            raise ValueError(f"Kategori/pertanyaan tidak valid: {case_id}.")
        sources = case.get("expected_sources", [])
        if not isinstance(sources, list) or any(
            not (isinstance(source, str) and source.strip()
                 or isinstance(source, dict) and isinstance(source.get("source_file"), str) and source["source_file"].strip())
            for source in sources
        ):
            raise ValueError(f"Expected sources tidak valid: {case_id}.")
        if case["category"] in RETRIEVAL_CATEGORIES and not sources:
            raise ValueError(f"Expected sources wajib diisi untuk {case_id}.")
        if any(isinstance(source, dict) and "page_number" in source
               and (type(source["page_number"]) is not int or source["page_number"] < 1) for source in sources):
            raise ValueError(f"Expected page number tidak valid: {case_id}.")
        for key in ("expected_answer_terms", "expected_query_terms"):
            groups = case.get(key, [])
            if not isinstance(groups, list) or any(
                not (isinstance(group, str) and normalize(group)
                     or isinstance(group, list) and group and all(isinstance(term, str) and normalize(term) for term in group))
                for group in groups
            ):
                raise ValueError(f"{key} tidak valid: {case_id}.")
        if case["category"] == "not_found" and case.get("expected_not_found") is not True:
            raise ValueError(f"expected_not_found harus true untuk {case_id}.")
        if case["category"] in RETRIEVAL_CATEGORIES | {"overview"} and not case.get("expected_answer_terms"):
            raise ValueError(f"Expected answer terms wajib diisi untuk {case_id}.")
        history = case.get("history", [])
        if not isinstance(history, list) or any(not isinstance(message, dict)
            or message.get("role") not in ("user", "assistant")
            or not isinstance(message.get("content"), str) or not message["content"].strip() for message in history):
            raise ValueError(f"History tidak valid: {case_id}.")
        if case["category"] == "conversation_followup" and (
            not history or type(case.get("expected_rewriting")) is not bool or not case.get("expected_query_terms")
        ):
            raise ValueError(f"History/expected rewriting/query terms wajib diisi untuk {case_id}.")
    return cases


class ReadOnlyCollection:
    """Pipeline evaluasi hanya mendapatkan operasi baca; tidak ada add/delete/upsert."""
    def __init__(self, collection):
        self._collection = collection

    def get(self, *args, **kwargs):
        return self._collection.get(*args, **kwargs)

    def query(self, *args, **kwargs):
        return self._collection.query(*args, **kwargs)

    def count(self):
        return self._collection.count()


def retrieval_records(result):
    records = []
    for index, record_id in enumerate(result["ids"][0]):
        records.append({"rank": index + 1, "id": record_id,
                        **result["metadatas"][0][index],
                        "distance": float(result["distances"][0][index])})
    return records


def run_pipeline(case, collection, debug=False):
    """Observer memanggil fungsi ASLI sekali dan mengembalikan hasil tanpa perubahan.

    Pengamatan retrieval sebelum generation membuat hit tetap terukur jika
    generation gagal (misalnya done_reason=length). Tidak ada semantic query kedua.
    """
    observed = {"retrieved_sources": [], "routing": None, "query_context": None}
    original_retrieval, original_query = rag_chat.ambil_retrieval, rag_chat.siapkan_query

    def observe_retrieval(*args, **kwargs):
        observed["routing"] = args[1]
        result = original_retrieval(*args, **kwargs)
        observed["retrieved_sources"] = retrieval_records(result)
        return result

    def observe_query(*args, **kwargs):
        result = original_query(*args, **kwargs)
        observed["query_context"] = result
        return result

    start = time.perf_counter()
    try:
        with patch.object(rag_chat, "ambil_retrieval", observe_retrieval), patch.object(rag_chat, "siapkan_query", observe_query):
            result = rag_chat.jawab_pertanyaan(case["question"], ReadOnlyCollection(collection),
                                              history=case.get("history"), debug=debug)
        observed.update(answer=result["answer"], answer_sources=result["sources"],
                        routing=result["routing"], query_context=result["query_context"], error=None)
    except Exception as error:
        observed.update(answer=None, answer_sources=[], error=f"{type(error).__name__}: {error}")
    observed["elapsed_seconds"] = round(time.perf_counter() - start, 3)
    return observed


def score_case(case, observed, active_sources):
    category, expected = case["category"], case.get("expected_sources", [])
    retrieved, answer = observed["retrieved_sources"], observed.get("answer") or ""
    checks = {"execution": observed.get("error") is None}
    hits = {"hit_at_1": None, "hit_at_3": None}
    if category in RETRIEVAL_CATEGORIES:
        hits = {"hit_at_1": match_sources(expected, retrieved[:1]),
                "hit_at_3": match_sources(expected, retrieved[:3])}
        checks["retrieval_sources"] = match_sources(expected, retrieved, require_all=True) if category == "multi_topic" else hits["hit_at_3"]
    terms = match_terms(answer, case.get("expected_answer_terms", []))
    if category != "not_found":
        checks["answer_terms"] = terms["passed"]
    if case.get("expected_not_found") is True:
        checks["not_found"] = is_not_found(answer)
    if category == "overview":
        sources = observed.get("answer_sources", [])
        checks["overview_sources"] = match_sources(expected, sources, require_all=True)
        checks["overview_active_sources"] = {source["source_file"] for source in sources} == set(active_sources)
    expected_route = category if category in ("single_topic", "multi_topic", "overview") else None
    if expected_route:
        checks["routing"] = (observed.get("routing") or {}).get("query_type") == expected_route
    query_context = observed.get("query_context") or {}
    query_terms = match_terms(query_context.get("standalone_query", ""), case.get("expected_query_terms", []))
    if category == "conversation_followup":
        checks["rewriting"] = query_context.get("rewriting_used") is case["expected_rewriting"]
        checks["standalone_query_terms"] = query_terms["passed"]
    return {**case, **observed, **hits, "checks": checks, "missing_answer_terms": terms["missing"],
            "missing_query_terms": query_terms["missing"], "passed": all(checks.values()),
            "failed_checks": [name for name, passed in checks.items() if not passed]}


def metric(values):
    values = list(values)
    passed, total = sum(bool(value) for value in values), len(values)
    return {"passed": passed, "total": total, "rate": passed / total if total else None,
            "percentage": round(100 * passed / total, 2) if total else None}


def calculate_metrics(results):
    return {
        "retrieval_hit_at_1": metric(row["hit_at_1"] for row in results if row["hit_at_1"] is not None),
        "retrieval_hit_at_3": metric(row["hit_at_3"] for row in results if row["hit_at_3"] is not None),
        "answer_correctness": metric(row["checks"]["answer_terms"] for row in results if row["category"] in RETRIEVAL_CATEGORIES),
        "not_found_correctness": metric(row["checks"]["not_found"] for row in results if row["category"] == "not_found"),
        "multi_topic_source_coverage": metric(row["checks"]["retrieval_sources"] for row in results if row["category"] == "multi_topic"),
        "multi_topic_correctness": metric(row["passed"] for row in results if row["category"] == "multi_topic"),
        "overview_correctness": metric(row["passed"] for row in results if row["category"] == "overview"),
        "conversation_followup_correctness": metric(row["passed"] for row in results if row["category"] == "conversation_followup"),
    }


def knowledge_snapshot(collection):
    data = collection.get(include=["documents", "metadatas", "embeddings"])
    vectors = data["embeddings"]
    rows = sorted((record_id, data["documents"][index], data["metadatas"][index],
                   [float(number) for number in vectors[index]]) for index, record_id in enumerate(data["ids"]))
    return {"record_count": len(rows), "sources": sorted({row[2]["source_file"] for row in rows}),
            "sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()}


def document_hashes():
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(DOCUMENTS_FOLDER.iterdir()) if path.is_file() and path.suffix.casefold() == ".pdf"}


def print_report(report):
    print("\nRAG EVALUATION REPORT")
    for key in ("total_cases", "passed", "failed"):
        print(f"{key.replace('_', ' ').title()}: {report[key]}")
    print("Categories:", report["categories"])
    for name, value in report["metrics"].items():
        score = f"{value['percentage']:.2f}% ({value['passed']}/{value['total']})" if value["total"] else "N/A (0 eligible cases)"
        print(f"{name}: {score}")
    print("Hit dihitung pada nama file; overview/not_found tidak masuk denominator Hit@K.")
    print("Multi-topic dinilai dari SEMUA sumber dalam context gabungan; Hit@1 hanya diagnostik.")
    for row in report["cases"]:
        if row["passed"]:
            continue
        print(f"\nFAILED {row['id']} | {row['category']}\nQuestion: {row['question']}")
        for key in ("expected_sources", "retrieved_sources", "expected_answer_terms", "missing_answer_terms", "query_context", "failed_checks", "error"):
            print(f"{key}: {json.dumps(row.get(key), ensure_ascii=False)}")
        print("Actual answer:", row.get("answer") or "[Pipeline tidak menghasilkan jawaban.]")
    print("\nKnowledge base/documents unchanged:", report["knowledge_base_unchanged"], report["documents_unchanged"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "evaluation_cases.json")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_result.json")
    parser.add_argument("--debug", action="store_true", help="Tampilkan debug pipeline asli.")
    args = parser.parse_args(argv)
    try:
        if args.cases.resolve() == args.output.resolve():
            raise ValueError("File hasil tidak boleh menimpa dataset.")
        cases = load_cases(args.cases)
        collection = rag_chat.buka_collection()
        before, files_before = knowledge_snapshot(collection), document_hashes()
        timestamp = datetime.now(timezone.utc).isoformat()
        results = []
        for index, case in enumerate(cases, 1):
            print(f"[{index}/{len(cases)}] {case['id']} | {case['category']} | {case['question']}", flush=True)
            observed = run_pipeline(case, collection, debug=args.debug)
            result = score_case(case, observed, before["sources"])
            results.append(result)
            print(f"  {'PASS' if result['passed'] else 'FAIL'} | {result['elapsed_seconds']}s | {result['failed_checks']}", flush=True)
        after, files_after = knowledge_snapshot(collection), document_hashes()
        expected_files = {source if isinstance(source, str) else source["source_file"]
                          for case in cases for source in case.get("expected_sources", [])}
        report = {
            "timestamp": timestamp, "finished_at": datetime.now(timezone.utc).isoformat(),
            "total_cases": len(results), "passed": sum(row["passed"] for row in results),
            "failed": sum(not row["passed"] for row in results), "categories": dict(Counter(case["category"] for case in cases)),
            "metrics": calculate_metrics(results), "metric_definitions": METRIC_DEFINITIONS,
            "dataset": str(args.cases.resolve()), "dataset_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
            "configuration": {"embedding_model": rag_chat.MODEL_EMBEDDING, "generation_model": rag_chat.MODEL_JAWABAN,
                              "top_k": rag_chat.TOP_K, "collection": COLLECTION_NAME, "chroma_path": str(CHROMA_FOLDER)},
            "pipeline_sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                for path in sorted(ROOT.glob("*.py")) if not path.name.startswith(("test_", "evaluate_", "."))},
            "knowledge_base_before": before, "knowledge_base_after": after, "knowledge_base_unchanged": before == after,
            "document_hashes_before": files_before, "document_hashes_after": files_after,
            "documents_unchanged": files_before == files_after,
            "dataset_missing_sources": sorted(expected_files - set(before["sources"])), "cases": results,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print_report(report)
        print("Result:", args.output.resolve())
        if not report["knowledge_base_unchanged"] or not report["documents_unchanged"]:
            print("Baseline tidak konsisten: data berubah selama evaluasi.")
            return 2
        if report["dataset_missing_sources"]:
            print("Expected sources tidak tersedia:", report["dataset_missing_sources"])
        return 1 if report["failed"] else 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Evaluation gagal: {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
