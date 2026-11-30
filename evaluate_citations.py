"""Evaluasi citation 15A melalui POST /chat, tanpa mengubah dataset/rubric lama.

python evaluate_citations.py [--debug]
"""
import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
import evaluate_14e
import evaluate_rag
import rag_chat
from evaluate_hard_rag import sha256


ROOT = Path(__file__).resolve().parent
PREVIOUS = json.loads((ROOT / "evaluation_hard_result_14e.json").read_text(encoding="utf-8"))
PROTECTED_SHA256 = {
    **{name: digest for name, digest in evaluate_14e.PROTECTED_SHA256.items() if name != "api.py"},
    **{name: digest for name, digest in PREVIOUS["pipeline_sha256_after"].items() if name not in ("api.py", "rag_chat.py")},
    "evaluate_14e.py": "1104381d5668d546e612f4b4fa818b647a610991beb0bc8c622e7e6b0c3ef2cf",
    "evaluation_hard_result_14e.json": "c9ee659e308f72f468054297a43a004e0458211d59034b71437b8f215e7cf150",
}
CUTI = "01_SOP_Cuti_dan_Kehadiran.pdf"
CLAIM = "02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf"
SECURITY = "03_SOP_Keamanan_Akses_dan_Perangkat.pdf"
# Gold khusus citation sesuai permintaan 15A; dataset evaluasi lama tidak diubah.
CASES = [
    {"id": "CIT01", "question": "Berapa hari cuti tahunan?", "facts": [(CUTI, r"(?:12|dua belas) hari kerja")]},
    {"id": "CIT02", "question": "Berapa lama batas klaim pengeluaran kantor?", "facts": [(CLAIM, r"(?:30|tiga puluh) hari kalender")]},
    {"id": "CIT03", "question": "Kalau laptop kantor hilang, berapa cepat saya harus melapor?", "facts": [(SECURITY, r"maksimal (?:1|satu) jam")]},
    {"id": "CIT04", "question": "Bagaimana aturan reimbursement dan cuti?", "facts": [
        (CLAIM, r"(?:30|tiga puluh) hari kalender"), (CUTI, r"(?:12|dua belas) hari kerja")]},
    {"id": "CIT05", "question": "Berapa bonus Lebaran setiap karyawan?", "facts": [], "not_found": True},
]


def protected_hashes():
    return {name: sha256(ROOT / name) for name in PROTECTED_SHA256}


def normalized(text):
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def score_citation(case, response, candidates):
    sources = response.get("sources", [])
    by_id = {row["id"]: row for row in candidates}
    required = {"source_file", "page_number", "chunk_number", "excerpt", "evidence_id"}
    shape = isinstance(sources, list) and all(isinstance(source, dict) and required <= set(source) for source in sources)
    valid_ids = shape and all(source["evidence_id"] in by_id for source in sources)
    grounded = valid_ids and all(
        all(source[key] == by_id[source["evidence_id"]][key] for key in ("source_file", "page_number", "chunk_number"))
        and bool(source["excerpt"]) and len(source["excerpt"]) <= 350
        and source["excerpt"] in by_id[source["evidence_id"]]["text"] for source in sources)
    checks = {"source_schema": shape, "ids_in_final_context": valid_ids, "original_excerpt_and_metadata": grounded,
              "no_duplicates": shape and len(sources) == len({(s["source_file"], s["page_number"], s["chunk_number"]) for s in sources})}
    if case.get("not_found"):
        checks["not_found_no_sources"] = response.get("answer", "").strip() == rag_chat.TIDAK_DITEMUKAN and sources == []
    else:
        checks["answer_contains_requested_facts"] = all(re.search(pattern, normalized(response.get("answer", ""))) for _, pattern in case["facts"])
        checks["evidence_covers_requested_facts"] = shape and all(any(
            source["source_file"] == filename and re.search(pattern, normalized(source["excerpt"]))
            for source in sources) for filename, pattern in case["facts"])
    return {"checks": checks, "passed": all(checks.values()), "failed_checks": [key for key, value in checks.items() if not value]}


def run_case(case, collection, debug=False):
    observed = {"candidate_chunks": [], "semantic_query_count": 0}
    original_select = rag_chat.pilih_evidence
    original_answer = api.jawab_pertanyaan

    class ReadOnlyCollection:
        def count(self):
            return collection.count()

        def get(self, *args, **kwargs):
            if observed.get("citation_started"):
                raise AssertionError("Citation tidak boleh membaca ulang database.")
            return collection.get(*args, **kwargs)

        def query(self, *args, **kwargs):
            if observed.get("citation_started"):
                raise AssertionError("Citation tidak boleh melakukan retrieval baru.")
            observed["semantic_query_count"] += 1
            return collection.query(*args, **kwargs)

    def observe_select(*args, **kwargs):
        observed["citation_started"] = True
        observed["answer_before_citation"] = args[1]
        context = args[2]
        observed["candidate_chunks"] = [{"id": record_id, **context["metadatas"][0][i],
                                         "text": context["documents"][0][i]} for i, record_id in enumerate(context["ids"][0])]
        result = original_select(*args, **kwargs)
        observed["citation"] = result[1]
        return result

    def observe_answer(*args, **kwargs):
        kwargs["debug"] = debug
        result = original_answer(*args, **kwargs)
        observed["primary_ids"] = result.get("primary_chunk_ids", [])
        observed["final_context_ids"] = result.get("context_chunk_ids", [])
        observed["routing"] = result["routing"]
        return result

    start = time.perf_counter()
    with TestClient(api.app) as client, patch.object(api, "buka_collection", return_value=ReadOnlyCollection()), \
         patch.object(api, "jawab_pertanyaan", observe_answer), patch.object(rag_chat, "pilih_evidence", observe_select):
        http = client.post("/chat", json={"question": case["question"]})
    response = http.json()
    row = {**case, **observed, "http_status": http.status_code, "response": response,
           "elapsed_seconds": round(time.perf_counter() - start, 3)}
    row.update(score_citation(case, response, observed["candidate_chunks"]))
    row["checks"]["http_ok"] = http.status_code == 200
    row["checks"]["answer_unchanged_by_citation"] = response.get("answer") == observed.get("answer_before_citation")
    expected_queries = len(observed.get("routing", {}).get("subqueries", []))
    row["checks"]["no_extra_semantic_query"] = observed["semantic_query_count"] == expected_queries
    row["passed"] = all(row["checks"].values())
    row["failed_checks"] = [key for key, value in row["checks"].items() if not value]
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_citation_result_15a.json")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    if args.output.suffix.casefold() != ".json" or args.output.resolve() in {(ROOT / name).resolve() for name in PROTECTED_SHA256}:
        print("Output harus JSON baru; dataset/evaluator/hasil lama dilindungi.")
        return 2
    before = protected_hashes()
    if before != PROTECTED_SHA256:
        print("Fondasi/dataset/evaluator/hasil lama berubah; evaluasi dibatalkan.")
        return 2
    collection = rag_chat.buka_collection()
    kb_before, pdf_before = evaluate_rag.knowledge_snapshot(collection), evaluate_rag.document_hashes()
    if kb_before != PREVIOUS["knowledge_base_after"] or pdf_before != PREVIOUS["document_hashes_after"]:
        print("Snapshot knowledge base tidak cocok dengan 14E.")
        return 2
    rows = []
    for case in CASES:
        print(f"[{case['id']}] {case['question']}", flush=True)
        row = run_case(case, collection, debug=args.debug)
        rows.append(row)
        print(f"  {'PASS' if row['passed'] else 'FAIL'} | sources={len(row['response'].get('sources', []))} | {row['failed_checks']}", flush=True)
    kb_after, pdf_after = evaluate_rag.knowledge_snapshot(collection), evaluate_rag.document_hashes()
    report = {"stage": "15A", "timestamp": datetime.now(timezone.utc).isoformat(), "total": len(rows),
              "passed": sum(row["passed"] for row in rows), "cases": rows,
              "protected_files_before": before, "protected_files_after": protected_hashes(),
              "protected_files_unchanged": before == protected_hashes() == PROTECTED_SHA256,
              "knowledge_base_before": kb_before, "knowledge_base_after": kb_after,
              "knowledge_base_unchanged": kb_before == kb_after,
              "document_hashes_before": pdf_before, "document_hashes_after": pdf_after,
              "documents_unchanged": pdf_before == pdf_after,
              "notes": ["Citation-specific checks only; original 14A-E datasets, evaluators and results are unchanged.",
                        "Real POST /chat requests; Ollama local and existing read-only ChromaDB.",
                        "Excerpts must be exact substrings of supplied context, with original metadata and supported requested facts.",
                        "No new get/query allowed after evidence selection begins; original final answer must remain unchanged."]}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Citation evaluation: {report['passed']}/{report['total']} | {args.output}")
    return (0 if report["passed"] == report["total"] else 1) if all(report[key] for key in
        ("protected_files_unchanged", "knowledge_base_unchanged", "documents_unchanged")) else 2


if __name__ == "__main__":
    raise SystemExit(main())
