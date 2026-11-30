"""Sembilan smoke query 16A, bukan dataset/penilaian kualitas baseline V2.

Merekam hasil apa adanya melalui fungsi RAG produksi; tidak menulis ke ChromaDB.
python -u smoke_corpus_v2.py
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import corpus_migration as migration
import rag_chat
from knowledge_catalog import buat_catalog
from query_router import klasifikasi_query
from retriever import buka_collection


QUESTIONS = [
    ("Berapa hari hak cuti tahunan?", "single_topic", ["01"]),
    ("Bagaimana aturan perjalanan dinas internasional?", "single_topic", ["02"]),
    ("Apa informasi tentang gaji atau kompensasi?", "single_topic", ["07"]),
    ("Apa aturan penggunaan corporate card?", "single_topic", ["08"]),
    ("Apa aturan penggunaan perangkat pribadi saat remote work?", "single_topic", ["09"]),
    ("Apa yang dilakukan ketika karyawan keluar dari perusahaan?", "single_topic", ["10"]),
    ("Jelaskan promosi dan pelatihan.", "multi_topic", ["07", "04"]),
    ("Jelaskan remote work dan keamanan perangkat.", "multi_topic", ["09", "03"]),
    ("Topik apa saja yang bisa saya tanyakan?", "overview", []),
]


class ReadOnlyCollection:
    def __init__(self, collection):
        self.collection = collection
        self.queries = []

    def get(self, *args, **kwargs):
        return self.collection.get(*args, **kwargs)

    def query(self, *args, **kwargs):
        result = self.collection.query(*args, **kwargs)
        self.queries.append({key: result[key] for key in ("ids", "metadatas", "distances")})
        return result

    def count(self):
        return self.collection.count()


def main():
    token = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8]
    path = Path(__file__).resolve().parent / f"corpus_v2_smoke_16a_{token}.json"
    collection = ReadOnlyCollection(buka_collection())
    before = migration.snapshot(collection)
    pipeline_before, historical_before = migration.pipeline_hashes(), migration.historical_hashes()
    report = {"stage": "16A", "purpose": "smoke only; not Corpus V2 quality baseline",
              "generation_model": rag_chat.MODEL_JAWABAN,
              "embedding_model": rag_chat.MODEL_EMBEDDING,
              "top_k": rag_chat.TOP_K, "catalog": buat_catalog(collection), "results": []}

    def save():
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for number, (question, expected_route, expected_documents) in enumerate(QUESTIONS, 1):
        start = time.perf_counter()
        print(f"\n=== SMOKE {number}/9: {question} ===", flush=True)
        collection.queries = []
        row = {"question": question, "expected_route": expected_route, "expected_document_prefixes": expected_documents,
               "route_before_generation": klasifikasi_query(question)}
        try:
            # Tidak ada history supaya setiap smoke question diproses mandiri.
            result = rag_chat.jawab_pertanyaan(question, collection, debug=True)
            row["result"] = result
            row["routing_as_requested"] = result["routing"]["query_type"] == expected_route
            primary_files = sorted({record_id.split("|")[0] for record_id in result.get("primary_chunk_ids", [])})
            context_files = sorted({record_id.split("|")[0] for record_id in result.get("context_chunk_ids", [])})
            row.update(primary_files=primary_files, context_files=context_files,
                       expected_documents_in_primary=all(any(name.startswith(prefix + "_") for name in primary_files)
                                                         for prefix in expected_documents))
            print(f"ANSWER: {result['answer']}", flush=True)
            print(f"SOURCES: {result['sources']}", flush=True)
        except Exception as error:
            row["error"] = f"{type(error).__name__}: {error}"
            print(f"ERROR: {row['error']}", flush=True)
        row["elapsed_seconds"] = round(time.perf_counter() - start, 3)
        row["semantic_queries"] = collection.queries
        report["results"].append(row)
        save()
    report.update(database_unchanged=migration.snapshot(collection) == before,
                  pipeline_unchanged=migration.pipeline_hashes() == pipeline_before,
                  historical_files_unchanged=migration.historical_hashes() == historical_before,
                  finished_at=datetime.now(timezone.utc).isoformat())
    save()
    print(f"\nReport: {path}", flush=True)
    if not all(report[key] for key in ("database_unchanged", "pipeline_unchanged", "historical_files_unchanged")):
        raise RuntimeError("Data/engine berubah selama smoke test.")


if __name__ == "__main__":
    main()
