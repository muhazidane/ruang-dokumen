"""Inspeksi lalu fresh re-index 16C, memakai backup char index yang terverifikasi.

python corpus_smart_index_16c.py --inspect
python -u corpus_smart_index_16c.py --rebuild
Server API harus berhenti selama pergantian folder database.
"""
import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from uuid import uuid4

import corpus_migration as migration
from chunker import CHUNK_SIZE, CHUNK_OVERLAP, MIN_CHUNK_SIZE, SOFT_MAX


ROOT = Path(__file__).resolve().parent
PREFLIGHT = ROOT / "corpus_smart_preflight_16c.json"
INSPECTION = ROOT / "corpus_smart_inspection_16c.json"
REPORT = ROOT / "corpus_smart_reindex_16c.json"
ALLOWED = {"chunker.py", "document_ingestion.py", "embedder.py", "vector_store.py", "corpus_migration.py"}


def dump(path, data, exclusive=False):
    with path.open("x" if exclusive else "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def protected_hashes(preflight):
    return {name: migration.digest(ROOT / name) for name in preflight["protected"]}


def chunk_digest(records):
    return hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def stats(texts):
    lengths = [len(text) for text in texts]
    return {"total_chunks": len(lengths), "average_characters": round(mean(lengths), 2),
            "min_characters": min(lengths), "max_characters": max(lengths)}


def inspect_chunks():
    preflight = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    files, records = migration.scan_documents(ROOT / "documents", 10)
    pipeline = migration.pipeline_hashes()
    if {k: v for k, v in pipeline.items() if k not in ALLOWED} != {k: v for k, v in preflight["pipeline_before"].items() if k not in ALLOWED}:
        raise ValueError("Ada quality logic di luar izin smart chunking yang berubah.")
    if protected_hashes(preflight) != preflight["protected"]:
        raise ValueError("Arsip/evaluator/baseline berubah.")
    old = preflight["old_records"]
    old_examples = [{"id": key, "metadata": old["metadatas"][i], "text": old["documents"][i]}
                    for i, key in enumerate(old["ids"]) if old["documents"][i] and old["documents"][i][0].islower()][:3]
    choices = [("02", "2.2"), ("06", "2.2"), ("09", "2.2"), ("10", "2.3"), ("05", "2.3")]
    examples = []
    for prefix, section in choices:
        key, row = next((key, row) for key, row in records.items()
                        if row["metadata"]["source_file"].startswith(prefix + "_") and row["metadata"]["page_number"] == 2
                        and row["metadata"]["section_title"].startswith(section))
        examples.append({"id": key, **row})
    report = {"stage": "16C", "created_before_evaluation": True, "created_at": datetime.now(timezone.utc).isoformat(),
              "strategy": {"target": CHUNK_SIZE, "soft_maximum": SOFT_MAX, "tail_merge_minimum": MIN_CHUNK_SIZE,
                           "natural_overlap_maximum": CHUNK_OVERLAP, "page_policy": "per-page; no heading inheritance",
                           "size_reason": "Section operasional sekitar 300-800 karakter dan tabel aturan/exception sekitar 900-1100; batas lunak mengutamakan paragraph/kalimat.",
                           "heading_policy": "Numbered heading batas kuat; subjudul tanpa nomor tetap di dalam section induk; fallback kosong.",
                           "long_sentence_fallback": "Batas kata hanya bila satu kalimat sendiri > soft maximum; token tunggal patologis dapat melampauinya."},
              "old": stats(old["documents"]), "new": stats([row["text"] for row in records.values()]),
              "section_metadata_count": sum(bool(row["metadata"]["section_title"]) for row in records.values()),
              "document_files": files, "old_truncated_examples": old_examples, "new_representative_examples": examples,
              "new_chunks_sha256": chunk_digest(records), "pipeline_after": pipeline,
              "only_allowed_code_changes": sorted(k for k in pipeline if preflight["pipeline_before"].get(k) != pipeline[k]),
              "protected_sha256": preflight["protected"], "backup": preflight["backup"]}
    dump(INSPECTION, report, exclusive=True)
    lines = ["# Inspeksi chunking 16C sebelum evaluation", "", "Strategi dibekukan pada inspeksi ini; belum ada evaluation AFTER.", "",
             "| Index | Chunk | Rata-rata karakter | Minimum | Maximum |", "| --- | ---: | ---: | ---: | ---: |"]
    for name in ("old", "new"):
        entry = report[name]
        lines.append(f"| {name} | {entry['total_chunks']} | {entry['average_characters']} | {entry['min_characters']} | {entry['max_characters']} |")
    lines += ["", f"Section metadata: {report['section_metadata_count']}/{report['new']['total_chunks']}.",
              "Target 900; soft max 1200; gabungkan tail <250 dalam section; overlap satu kalimat utuh <=160 karakter, hanya bila muat.",
              "Semua konten dipertahankan dan chunk tetap per halaman. Header/preface digabung ke section pertama, bukan dibuang.", "", "## Contoh lama yang dimulai di tengah kalimat/kata"]
    for row in old_examples:
        lines += ["", f"### {row['id']}", "", "```text", row["text"], "```"]
    lines += ["", "## Lima contoh baru: aturan/exception, prosedur, lintas dokumen"]
    for row in examples:
        lines += ["", f"### {row['id']} — {row['metadata']['section_title']}", "", "```text", row["text"], "```"]
    (ROOT / "CORPUS_SMART_CHUNKS_16C.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Inspection frozen: {report['old']} -> {report['new']} | {INSPECTION}", flush=True)
    return report


def rebuild():
    if REPORT.exists():
        raise FileExistsError("Laporan rebuild 16C sudah ada; jangan menimpa/mengulang index yang sudah diukur.")
    inspection = json.loads(INSPECTION.read_text(encoding="utf-8"))
    preflight = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    files, records = migration.scan_documents(ROOT / "documents", 10)
    if (chunk_digest(records) != inspection["new_chunks_sha256"] or migration.pipeline_hashes() != inspection["pipeline_after"]
            or protected_hashes(preflight) != preflight["protected"]):
        raise ValueError("Input/engine berubah sejak inspeksi; rebuild dibatalkan.")
    if {name: row["sha256"] for name, row in files.items()} != preflight["pdf_hashes"]:
        raise ValueError("PDF Corpus V2 berubah.")
    backup = migration.owned_directory(ROOT, Path(preflight["backup"]))
    if not preflight["backup_byte_verified"] or not (backup / "chroma.sqlite3").is_file():
        raise ValueError("Backup char index belum tersedia/terverifikasi.")
    token = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8]
    active = ROOT / "chroma_data"
    staging = ROOT / f"chroma_data_smart_staging_{token}"
    rollback = ROOT / f"chroma_data_char_rollback_{token}"
    report = {"stage": "16C", "status": "building", "backup": str(backup), "staging": str(staging),
              "before": preflight["before"], "inspection_sha256": migration.digest(INSPECTION)}
    dump(REPORT, report, exclusive=True)
    def worker(mode, folder, label):
        return migration.run_worker(mode, folder, ROOT / "documents", ROOT / f".corpus_16c_{label}.json", 10)
    try:
        if worker("snapshot", active, "before") != preflight["before"]:
            raise ValueError("Char index aktif berubah sejak backup.")
        built = worker("build", staging, "built")
        fresh = worker("verify", staging, "fresh")
        if built != fresh or fresh["record_count"] != len(records) or fresh["dimensions"] != 1024:
            raise ValueError("Validasi staging/process baru gagal.")
        if migration.pipeline_hashes() != inspection["pipeline_after"] or protected_hashes(preflight) != preflight["protected"]:
            raise ValueError("Engine/baseline berubah saat rebuild.")
        def validate():
            result = worker("verify", active, "active")
            if result != fresh:
                raise ValueError("Active berbeda dari staging.")
            return result
        report.update(after=migration.activate_database(ROOT, active, staging, rollback, validate),
                      status="complete", persistence_new_process=True, fresh_chunks_exact=True,
                      historical_baselines_unchanged=protected_hashes(preflight) == preflight["protected"])
    except BaseException as error:
        report.update(status="failed", error=f"{type(error).__name__}: {error}")
        if staging.exists() and active.exists() and not rollback.exists():
            shutil.rmtree(migration.owned_directory(ROOT, staging))
        dump(REPORT, report)
        raise
    dump(REPORT, report)
    print(f"Smart index active: {report['after']['record_count']} | dimension=1024", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    if args.inspect:
        inspect_chunks()
    elif args.rebuild:
        rebuild()
    else:
        parser.error("Pilih --inspect atau --rebuild.")
