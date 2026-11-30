import hashlib
import math
import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path
from threading import RLock
from urllib.error import HTTPError, URLError

from chromadb.errors import ChromaError

from chunker import chunk_halaman, metadata_chunk
from embedder import MODEL, buat_embedding
from pdf_reader import DOCUMENTS_FOLDER, baca_pdf
from retriever import buka_collection
from vector_store import COLLECTION_NAME, buat_id


MAX_PDF_BYTES = 10 * 1024 * 1024
CHROMA_BATCH_SIZE = 128
# Semua operasi dokumen dan pembacaan catalog memakai lock yang sama.
# Ini untuk server lokal satu proses; chat tidak memakai lock ini.
UPLOAD_LOCK = RLock()
RECORD_FIELDS = ("ids", "documents", "embeddings", "metadatas")


class DocumentError(Exception):
    def __init__(self, status_code, detail, code=None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code


def validasi_nama(filename):
    if not filename or Path(filename).suffix.lower() != ".pdf":
        raise DocumentError(415, "Hanya file berformat PDF yang dapat di-upload.")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10))
    if (len(filename) > 180 or not re.fullmatch(r"[\w][\w .()-]*\.pdf", filename, re.I)
            or Path(filename).stem.endswith((".", " "))
            or unicodedata.normalize("NFKC", filename.split(".")[0]).upper() in reserved):
        raise DocumentError(400, "Nama file tidak aman. Gunakan nama PDF sederhana tanpa path atau karakter khusus.")
    return filename


def collection_tersedia():
    try:
        return buka_collection()
    except (ChromaError, OSError, ValueError) as error:
        raise DocumentError(503, "Layanan dokumen sedang tidak tersedia.", "KNOWLEDGE_BASE_UNAVAILABLE") from error


def daftar_dokumen(collection=None):
    collection = collection if collection is not None else collection_tersedia()
    try:
        with UPLOAD_LOCK:
            data = collection.get(include=["metadatas"])
        dokumen = {}
        for metadata in data["metadatas"]:
            nama = metadata["source_file"]
            info = dokumen.setdefault(nama, {"chunk_count": 0, "pages": set()})
            info["chunk_count"] += 1
            info["pages"].add(metadata["page_number"])
        return {"documents": [
            {"source_file": nama, "chunk_count": info["chunk_count"], "page_count": len(info["pages"])}
            for nama, info in sorted(dokumen.items(), key=lambda item: item[0].casefold())
        ], "total": len(dokumen)}
    except (ChromaError, OSError, ValueError, KeyError, TypeError) as error:
        raise DocumentError(503, "Daftar dokumen dari ChromaDB gagal dibaca.") from error


def target_aman(folder, filename):
    target = folder / validasi_nama(filename)
    if target.is_symlink() or target.resolve().parent != folder.resolve():
        raise DocumentError(400, "Nama file harus berada di dalam folder documents dan bukan symbolic link.")
    return target


def error_dokumen(error, tahap):
    if isinstance(error, DocumentError):
        return error
    if isinstance(error, FileExistsError):
        return DocumentError(409, "File sudah tersedia. Data lama tidak ditimpa.", "DOCUMENT_EXISTS")
    if isinstance(error, HTTPError):
        return DocumentError(503 if error.code == 404 else 502, "Layanan AI sedang tidak tersedia.", "AI_UNAVAILABLE")
    if isinstance(error, URLError):
        return DocumentError(503, "Layanan AI sedang tidak tersedia.", "AI_UNAVAILABLE")
    if isinstance(error, TimeoutError):
        return DocumentError(504, "Layanan AI sedang tidak tersedia.", "AI_UNAVAILABLE")
    return DocumentError(503 if isinstance(error, ChromaError) else 500,
                         "Dokumen belum dapat diproses. Silakan coba lagi.")


def prepare_pdf(filename, stream, content_type, collection, workdir):
    """Persiapan upload/replace di folder sementara; dokumen aktif belum berubah."""
    if content_type not in (None, "application/pdf", "application/octet-stream"):
        raise DocumentError(415, "Hanya file PDF yang dapat di-upload.")
    header = stream.read(5)
    stream.seek(0)
    if not header:
        raise DocumentError(400, "File PDF kosong.")
    if header != b"%PDF-":
        raise DocumentError(415, "Isi file bukan PDF yang valid, meskipun namanya berakhiran .pdf.")
    path = target_aman(workdir, filename)
    with path.open("xb") as output:
        size = 0
        while block := stream.read(64 * 1024):
            size += len(block)
            if size > MAX_PDF_BYTES:
                raise DocumentError(413, "Ukuran file melebihi batas yang diizinkan.", "PDF_TOO_LARGE")
            output.write(block)
    try:
        halaman = baca_pdf(path)
    except Exception as error:
        raise DocumentError(422, "PDF tidak dapat dibaca. Pastikan file tidak rusak atau dilindungi password.", "PDF_UNREADABLE") from error
    chunks = []
    for nomor, teks in enumerate(halaman, start=1):
        if teks.strip():
            chunks.extend(chunk_halaman(teks, filename, nomor))
    if not chunks:
        raise DocumentError(422, "PDF tidak memiliki teks yang dapat diproses.", "PDF_NO_TEXT")
    existing = collection.get(limit=1, include=["embeddings"])["embeddings"]
    dimensi = len(existing[0]) if existing is not None and len(existing) else None
    prepared = {key: [] for key in RECORD_FIELDS}
    for chunk in chunks:
        vector = buat_embedding(chunk["teks"])
        if (not isinstance(vector, list) or not vector
                or any(type(number) not in (int, float) or not math.isfinite(number) for number in vector)):
            raise ValueError("Embedding kosong atau tidak valid.")
        if dimensi is None:
            dimensi = len(vector)
        if len(vector) != dimensi:
            raise ValueError("Dimensi embedding tidak sesuai dengan collection.")
        metadata = metadata_chunk(chunk)
        prepared["ids"].append(buat_id(metadata))
        prepared["documents"].append(chunk["teks"])
        prepared["embeddings"].append(vector)
        prepared["metadatas"].append(metadata)
    prepared.update(path=path, page_count=len(halaman), pdf_digest=hashlib.sha256(path.read_bytes()).hexdigest())
    return prepared


def read_records(collection, filename):
    data = collection.get(where={"source_file": filename}, include=["documents", "metadatas", "embeddings"])
    # Salinan Python biasa dapat ditulis kembali tanpa membuat embedding ulang.
    vectors = data["embeddings"]
    if data["ids"] and (vectors is None or len(vectors) != len(data["ids"])):
        raise ValueError("Snapshot embedding dokumen tidak lengkap.")
    return {"ids": list(data["ids"]), "documents": list(data["documents"]),
            "metadatas": [dict(item) for item in data["metadatas"]],
            "embeddings": [list(map(float, vector)) for vector in vectors] if vectors is not None else []}


def write_records(collection, records, restore=False):
    method = collection.upsert if restore else collection.add
    for start in range(0, len(records["ids"]), CHROMA_BATCH_SIZE):
        method(**{key: records[key][start:start + CHROMA_BATCH_SIZE] for key in RECORD_FIELDS})


def delete_records(collection, ids):
    for start in range(0, len(ids), CHROMA_BATCH_SIZE):
        collection.delete(ids=ids[start:start + CHROMA_BATCH_SIZE])


def verify_records(collection, filename, expected):
    saved = read_records(collection, filename)
    if set(saved["ids"]) != set(expected["ids"]):
        raise ValueError("ID/jumlah chunk tersimpan tidak sesuai; mungkin masih ada chunk lama atau chunk belum lengkap.")
    posisi = {record_id: index for index, record_id in enumerate(expected["ids"])}
    for index, record_id in enumerate(saved["ids"]):
        awal = posisi[record_id]
        a, b = saved["embeddings"][index], expected["embeddings"][awal]
        if (saved["documents"][index] != expected["documents"][awal]
                or saved["metadatas"][index] != expected["metadatas"][awal]
                or not a or len(a) != len(b)
                or any(not math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-7) for x, y in zip(a, b))):
            raise ValueError("Validasi teks, metadata, atau embedding tersimpan gagal.")


def active_document(folder, collection, filename):
    validasi_nama(filename)
    names = [item["source_file"] for item in daftar_dokumen(collection)["documents"]
             if item["source_file"].casefold() == filename.casefold()]
    files = [path.name for path in folder.iterdir() if path.name.casefold() == filename.casefold()]
    if len(names) > 1 or len(files) > 1:
        raise DocumentError(409, "Nama dokumen ambigu karena ada beberapa variasi huruf besar/kecil.")
    if not names and not files:
        raise DocumentError(404, f"Dokumen {filename} tidak ditemukan.")
    canonical = names[0] if names else files[0]
    return canonical, target_aman(folder, files[0] if files else canonical)


def snapshot_document(collection, filename, target):
    return {"file": target.read_bytes() if target.exists() else None,
            "records": read_records(collection, filename)}


def rollback_document(collection, filename, target, old, planned_ids, workdir, file_changed, records_changed):
    """Pulihkan snapshot RAM. Selalu coba pemulihan file dan database secara terpisah."""
    errors = []
    if records_changed:
        # Menghapus union ID penting saat versi baru mempunyai lebih banyak chunk.
        ids = list(dict.fromkeys(old["records"]["ids"] + planned_ids))
        for start in range(0, len(ids), CHROMA_BATCH_SIZE):
            try:
                collection.delete(ids=ids[start:start + CHROMA_BATCH_SIZE])
            except Exception as error:
                errors.append(f"Rollback ChromaDB gagal: {error}")
        try:
            write_records(collection, old["records"], restore=True)
            verify_records(collection, filename, old["records"])
        except Exception as error:
            errors.append(f"Restore record lama gagal: {error}")
    if file_changed:
        try:
            if old["file"] is None:
                target.unlink(missing_ok=True)
                if target.exists():
                    raise ValueError("PDF baru masih tersisa.")
            else:
                if not target.exists() or target.read_bytes() != old["file"]:
                    recovery = workdir / "rollback.bin"
                    recovery.write_bytes(old["file"])
                    os.replace(recovery, target)
                if target.read_bytes() != old["file"]:
                    raise ValueError("PDF lama belum kembali utuh.")
        except Exception as error:
            errors.append(f"Restore/pembersihan PDF gagal: {error}")
    return errors


def commit_ingestion(collection, filename, target, prepared, workdir, old=None):
    replacing = old is not None
    old = old or {"file": None, "records": {key: [] for key in RECORD_FIELDS}}
    collisions = set(collection.get(ids=prepared["ids"], include=[])["ids"]) - set(old["records"]["ids"])
    if collisions:
        raise DocumentError(409, "ID chunk sudah dimiliki data lain; data lama tidak ditimpa.")
    file_changed = records_changed = False
    try:
        if replacing:
            file_changed = True
            os.replace(prepared["path"], target)
            records_changed = True
            delete_records(collection, old["records"]["ids"])
        else:
            # Tetap eksklusif: tidak menimpa file yang muncul setelah validasi.
            with target.open("xb") as output:
                file_changed = True
                with prepared["path"].open("rb") as source:
                    shutil.copyfileobj(source, output)
        records_changed = True
        write_records(collection, prepared)
        verify_records(collection, filename, prepared)
        if hashlib.sha256(target.read_bytes()).hexdigest() != prepared["pdf_digest"]:
            raise ValueError("PDF aktif tidak sesuai dengan PDF yang dipersiapkan.")
    except Exception as error:
        errors = rollback_document(collection, filename, target, old, prepared["ids"], workdir,
                                   file_changed, records_changed)
        if errors:
            raise DocumentError(500, "Operasi gagal dan pemulihan belum lengkap. Periksa daftar dokumen sebelum mencoba lagi.", "DOCUMENT_ROLLBACK_INCOMPLETE") from error
        raise error_dokumen(error, "commit dokumen; kondisi sebelum operasi telah dipulihkan") from error


def lingkungan(folder, collection):
    folder = Path(folder) if folder is not None else DOCUMENTS_FOLDER
    collection = collection if collection is not None else collection_tersedia()
    folder.mkdir(parents=True, exist_ok=True)
    return folder, collection


def ingest_pdf(filename, stream, content_type=None, folder=None, collection=None):
    filename = validasi_nama(filename)
    with UPLOAD_LOCK:
        try:
            folder, collection = lingkungan(folder, collection)
            target = target_aman(folder, filename)
            if (any(path.name.casefold() == filename.casefold() for path in folder.iterdir())
                    or any(item["source_file"].casefold() == filename.casefold()
                           for item in daftar_dokumen(collection)["documents"])):
                raise DocumentError(409, f"File {filename} sudah tersedia. Upload dengan nama yang sama ditolak.", "DOCUMENT_EXISTS")
            with tempfile.TemporaryDirectory(prefix=".ingest-", dir=folder) as temporary:
                workdir = Path(temporary)
                assert workdir.resolve().parent == folder.resolve()
                prepared = prepare_pdf(filename, stream, content_type, collection, workdir)
                commit_ingestion(collection, filename, target, prepared, workdir)
                return {"message": "PDF berhasil ditambahkan ke knowledge base.", "source_file": filename,
                        "page_count": prepared["page_count"], "chunk_count": len(prepared["ids"]), "collection": COLLECTION_NAME}
        except DocumentError:
            raise
        except Exception as error:
            raise error_dokumen(error, "upload PDF") from error


def replace_document(filename, uploaded_filename, stream, content_type=None, folder=None, collection=None):
    validasi_nama(filename)
    validasi_nama(uploaded_filename)
    with UPLOAD_LOCK:
        try:
            folder, collection = lingkungan(folder, collection)
            filename, target = active_document(folder, collection, filename)
            with tempfile.TemporaryDirectory(prefix=".replace-", dir=folder) as temporary:
                workdir = Path(temporary)
                assert workdir.resolve().parent == folder.resolve()
                prepared = prepare_pdf(filename, stream, content_type, collection, workdir)
                # Snapshot diambil setelah SEMUA embedding pengganti berhasil.
                old = snapshot_document(collection, filename, target)
                commit_ingestion(collection, filename, target, prepared, workdir, old=old)
                return {"message": "Dokumen berhasil diganti.", "filename": filename,
                        "old_chunk_count": len(old["records"]["ids"]), "new_chunk_count": len(prepared["ids"])}
        except DocumentError:
            raise
        except Exception as error:
            raise error_dokumen(error, "replace PDF") from error


def delete_document(filename, folder=None, collection=None):
    validasi_nama(filename)
    with UPLOAD_LOCK:
        try:
            folder, collection = lingkungan(folder, collection)
            filename, target = active_document(folder, collection, filename)
            old = snapshot_document(collection, filename, target)
            empty = {key: [] for key in RECORD_FIELDS}
            with tempfile.TemporaryDirectory(prefix=".delete-", dir=folder) as temporary:
                workdir = Path(temporary)
                assert workdir.resolve().parent == folder.resolve()
                file_changed = records_changed = False
                try:
                    records_changed = True
                    delete_records(collection, old["records"]["ids"])
                    verify_records(collection, filename, empty)
                    file_changed = True
                    target.unlink(missing_ok=True)
                    if target.exists():
                        raise ValueError("PDF belum terhapus.")
                    verify_records(collection, filename, empty)
                except Exception as error:
                    errors = rollback_document(collection, filename, target, old, [], workdir,
                                               file_changed, records_changed)
                    if errors:
                        raise DocumentError(500, "Penghapusan gagal dan pemulihan belum lengkap. Periksa daftar dokumen sebelum mencoba lagi.", "DOCUMENT_ROLLBACK_INCOMPLETE") from error
                    raise error_dokumen(error, "delete dokumen; kondisi lama telah dipulihkan") from error
            return {"message": "Dokumen berhasil dihapus.", "filename": filename,
                    "deleted_chunk_count": len(old["records"]["ids"])}
        except DocumentError:
            raise
        except Exception as error:
            raise error_dokumen(error, "delete PDF") from error
