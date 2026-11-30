"""Migrasi Corpus V2 offline: backup, fresh staging, verify, lalu switch.

python corpus_migration.py
Hentikan server API selama migrasi. Worker ChromaDB berjalan di proses terpisah
agar seluruh file handle ditutup sebelum folder Windows dipindahkan.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import chromadb
from chromadb.config import Settings

import document_ingestion as ingestion
from chunker import CHUNK_OVERLAP, CHUNK_SIZE, chunk_halaman, metadata_chunk
from embedder import MODEL
from knowledge_catalog import buat_catalog
from pdf_reader import DOCUMENTS_FOLDER, baca_pdf
from vector_store import COLLECTION_NAME, buat_id


ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def historical_hashes(root=ROOT):
    """Dataset, evaluator dan semua hasil lama adalah arsip, bukan gold V2."""
    paths = list(root.glob("evaluation*.json")) + list(root.glob("evaluate*.py"))
    paths += list(root.glob("example_chat_response*.json"))
    return {path.name: digest(path) for path in sorted(paths)}


def pipeline_hashes(root=ROOT):
    return {path.name: digest(path) for path in sorted(root.glob("*.py"))
            if not path.name.startswith(("test_", "evaluate", "corpus_", "smoke_"))}


def owned_directory(root, path):
    """Wajib diperiksa sebelum rename/delete rekursif; hanya child workspace."""
    path = Path(path)
    if path.is_symlink() or path.resolve().parent != Path(root).resolve():
        raise ValueError(f"Direktori bukan child workspace yang aman: {path}")
    return path


def scan_documents(folder, expected_count=10):
    folder = Path(folder)
    paths = sorted((path for path in folder.iterdir() if path.suffix.lower() == ".pdf"),
                   key=lambda path: path.name.casefold())
    if len(paths) != expected_count or len({path.name.casefold() for path in paths}) != len(paths):
        raise ValueError(f"Harus ada {expected_count} PDF aktif dengan nama unik; ditemukan {len(paths)}.")
    files, records = {}, {}
    for path in paths:
        ingestion.target_aman(folder, path.name)
        if not path.is_file():
            raise ValueError(f"Bukan PDF file biasa: {path.name}")
        pages = baca_pdf(path)
        count = 0
        for page, text in enumerate(pages, 1):
            if not text.strip():
                continue
            for chunk in chunk_halaman(text, path.name, page):
                metadata = metadata_chunk(chunk)
                record_id = buat_id(metadata)
                if record_id in records:
                    raise ValueError("Duplicate deterministic ID pada PDF aktif.")
                records[record_id] = {"text": chunk["teks"], "metadata": metadata}
                count += 1
        if not count:
            raise ValueError(f"PDF tidak menghasilkan teks/chunk: {path.name}")
        files[path.name] = {"sha256": digest(path), "pages": len(pages), "chunks": count}
    return files, records


def snapshot(collection, expected=None):
    data = collection.get(include=["documents", "metadatas", "embeddings"])
    ids, vectors = data["ids"], data["embeddings"]
    if len(ids) != len(set(ids)) or len(ids) != collection.count() or vectors is None or len(vectors) != len(ids):
        raise ValueError("Jumlah ID/embedding tidak valid atau duplikat.")
    if expected is not None and set(ids) != set(expected):
        raise ValueError("ID collection berbeda dari seluruh chunk PDF aktif; ada stale/missing record.")
    dimensions, rows, sources = set(), [], Counter()
    for i, record_id in enumerate(ids):
        metadata, text = data["metadatas"][i], data["documents"][i]
        vector = [float(number) for number in vectors[i]]
        if not metadata or any(key not in metadata for key in ("source_file", "page_number", "chunk_number")):
            raise ValueError("Metadata record tidak lengkap.")
        ingestion.validasi_nama(metadata["source_file"])
        if any(type(metadata[key]) is not int or metadata[key] < 1 for key in ("page_number", "chunk_number")):
            raise ValueError("Metadata page/chunk tidak valid.")
        if record_id != buat_id(metadata) or not isinstance(text, str) or not text.strip():
            raise ValueError("ID atau teks record tidak valid.")
        if not vector or any(not math.isfinite(number) for number in vector):
            raise ValueError("Embedding kosong/tidak valid.")
        if expected is not None and (metadata != expected[record_id]["metadata"] or text != expected[record_id]["text"]):
            raise ValueError(f"Teks/metadata stale atau berbeda dari PDF aktif: {record_id}")
        dimensions.add(len(vector))
        sources[metadata["source_file"]] += 1
        rows.append((record_id, text, metadata, vector))
    if len(dimensions) != 1:
        raise ValueError("Embedding tidak memiliki dimensi yang konsisten.")
    return {"record_count": len(ids), "embedding_count": len(vectors), "dimensions": dimensions.pop(),
            "sources": dict(sorted(sources.items())), "unique_ids": len(set(ids)),
            "sha256": hashlib.sha256(json.dumps(sorted(rows), ensure_ascii=False, sort_keys=True).encode()).hexdigest(),
            "exact_fresh_chunks_match": expected is not None}


def worker(mode, db_folder, documents_folder, output, expected_count):
    client = chromadb.PersistentClient(path=str(db_folder), settings=Settings(anonymized_telemetry=False))
    try:
        if mode == "build":
            # create_collection sengaja bukan get_or_create/upsert: staging harus bersih.
            collection = client.create_collection(COLLECTION_NAME, embedding_function=None)
            files, expected = scan_documents(documents_folder, expected_count)
            for index, filename in enumerate(files, 1):
                print(f"[ingest {index}/{len(files)}] {filename} | {files[filename]['chunks']} chunks", flush=True)
                with tempfile.TemporaryDirectory(prefix=".corpus-v2-pdf-", dir=db_folder.parent) as temporary:
                    workdir = owned_directory(db_folder.parent, Path(temporary))
                    with (documents_folder / filename).open("rb") as stream:
                        prepared = ingestion.prepare_pdf(filename, stream, "application/pdf", collection, workdir)
                    if prepared["pdf_digest"] != files[filename]["sha256"]:
                        raise ValueError("PDF berubah selama ingestion; staging dibatalkan.")
                    ingestion.write_records(collection, prepared)
                    ingestion.verify_records(collection, filename, prepared)
            result = snapshot(collection, expected)
            result.update(document_files=files, catalog=buat_catalog(collection))
        else:
            collection = client.get_collection(COLLECTION_NAME, embedding_function=None)
            if mode == "verify":
                files, expected = scan_documents(documents_folder, expected_count)
                result = snapshot(collection, expected)
                result.update(document_files=files, catalog=buat_catalog(collection))
            else:
                result = snapshot(collection)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    finally:
        client.close()


def run_worker(mode, folder, documents, output, expected_count):
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", mode,
                    "--database", str(folder), "--documents", str(documents), "--report", str(output),
                    "--expected-count", str(expected_count)], check=True, env={**os.environ, "PYTHONUTF8": "1"})
    return json.loads(output.read_text(encoding="utf-8"))


def tree_hashes(folder):
    if any(path.is_symlink() for path in folder.rglob("*")):
        raise ValueError("Backup tidak menerima symlink.")
    return {str(path.relative_to(folder)): digest(path) for path in sorted(folder.rglob("*")) if path.is_file()}


def backup_database(root, active, backup):
    owned_directory(root, active)
    owned_directory(root, backup)
    before = tree_hashes(active)
    shutil.copytree(active, backup)  # gagal jika backup sudah ada; tidak overwrite.
    if before != tree_hashes(active) or before != tree_hashes(backup):
        raise ValueError("Isi backup berbeda dari database lama.")


def activate_database(root, active, staging, rollback, validate):
    for path in (active, staging, rollback):
        owned_directory(root, path)
    if rollback.exists():
        raise FileExistsError(rollback)
    active.rename(rollback)
    try:
        staging.rename(active)
        result = validate()
    except BaseException:
        if active.exists():
            owned_directory(root, active).rename(staging)
        rollback.rename(active)
        raise
    # Backup sudah lengkap dan active sudah lolos validasi proses baru.
    # Cleanup gagal tidak membatalkan switch yang sudah lolos verifikasi.
    # Folder rollback tambahan aman dibiarkan; backup unik tetap disimpan.
    try:
        shutil.rmtree(owned_directory(root, rollback))
    except OSError as error:
        print(f"Peringatan: folder rollback masih tersimpan: {rollback}: {error}", flush=True)
    return result


def migrate(root=ROOT, expected_count=10):
    root = Path(root).resolve()
    active, documents = root / "chroma_data", root / "documents"
    for path in (active, documents):
        owned_directory(root, path)
    if not (active / "chroma.sqlite3").is_file():
        raise ValueError("Database lama tidak ditemukan; tidak ada yang dapat dibackup.")
    token = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:8]
    backup = root / f"chroma_data_backup_corpus_v1_{token}"
    staging = root / f"chroma_data_corpus_v2_staging_{token}"
    rollback = root / f"chroma_data_v1_rollback_{token}"
    report_path = root / f"corpus_v2_migration_16a_{token}.json"
    historical = historical_hashes(root)
    pipeline = pipeline_hashes(root)
    files, expected = scan_documents(documents, expected_count)
    report = {"stage": "16A", "status": "preparing", "started_at": datetime.now(timezone.utc).isoformat(),
              "active_database": str(active), "backup": str(backup), "staging": str(staging),
              "embedding_model": MODEL, "chunk_size": CHUNK_SIZE, "chunk_overlap": CHUNK_OVERLAP,
              "collection": COLLECTION_NAME, "document_files": files,
              "historical_corpus_v1_files": historical, "pipeline_before": pipeline}

    def save():
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    save()
    try:
        report["old_database"] = run_worker("snapshot", active, documents, root / f".corpus_old_{token}.json", expected_count)
        backup_database(root, active, backup)
        report.update(status="backup_complete", backup_byte_verified=True)
        save()
        print(f"Backup verified: {backup}", flush=True)
        report["staging_validation"] = run_worker("build", staging, documents, root / f".corpus_build_{token}.json", expected_count)
        fresh = run_worker("verify", staging, documents, root / f".corpus_verify_{token}.json", expected_count)
        if fresh != report["staging_validation"] or scan_documents(documents, expected_count)[0] != files:
            raise ValueError("Staging/PDF berubah atau gagal persisten sebelum switch.")
        if historical_hashes(root) != historical or pipeline_hashes(root) != pipeline:
            raise ValueError("Arsip/fondasi berubah selama migration; switch dibatalkan.")

        def verify_active():
            result = run_worker("verify", active, documents, root / f".corpus_active_{token}.json", expected_count)
            if result != fresh:
                raise ValueError("Database aktif berbeda dari staging terverifikasi.")
            return result

        report["active_validation"] = activate_database(root, active, staging, rollback, verify_active)
        report.update(status="complete", persistence_verified_new_process=True,
                      stale_records_absent=True, expected_chunk_count=len(expected),
                      historical_files_unchanged=historical_hashes(root) == historical,
                      pipeline_unchanged=pipeline_hashes(root) == pipeline,
                      finished_at=datetime.now(timezone.utc).isoformat())
    except BaseException as error:
        report.update(status="failed", error=f"{type(error).__name__}: {error}")
        # Worker sudah keluar/menutup handle. Hapus staging parsial hanya jika
        # database aktif masih tersedia dan tidak ada rollback yang tertahan.
        # Backup historis tidak pernah menjadi target cleanup.
        if staging.exists() and active.exists() and not rollback.exists():
            try:
                shutil.rmtree(owned_directory(root, staging))
                report["failed_staging_removed"] = True
            except OSError as cleanup_error:
                report["cleanup_error"] = str(cleanup_error)
        save()
        raise
    save()
    print(f"Migration complete: {report['active_validation']['record_count']} records | {report_path}", flush=True)
    return report_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("snapshot", "build", "verify"))
    parser.add_argument("--database", type=Path)
    parser.add_argument("--documents", type=Path, default=DOCUMENTS_FOLDER)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--expected-count", type=int, default=10)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker, args.database.resolve(), args.documents.resolve(), args.report.resolve(), args.expected_count)
    else:
        migrate(expected_count=args.expected_count)


if __name__ == "__main__":
    main()
