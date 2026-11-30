import hashlib
import io
import json
import tempfile
import secrets
import unittest
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import chromadb
from chromadb.config import Settings
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

import api
import document_ingestion
from document_admin import ADMIN_HEADER, DocumentAdminConfig
from chunker import chunk_halaman
from pdf_reader import baca_pdf
from vector_store import COLLECTION_NAME


def make_pdf(texts):
    """PDF kecil dengan teks asli, tanpa dependensi pembuat PDF tambahan."""
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })}),
        })
        stream = DecodedStreamObject()
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream.set_data(f"BT /F1 12 Tf 40 750 Td ({escaped}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


class DocumentUploadTests(unittest.TestCase):
    def setUp(self):
        # Semua perubahan memakai folder dan persistent ChromaDB sementara.
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "documents"
        self.folder.mkdir()
        self.db = chromadb.PersistentClient(path=str(self.root / "chroma_data"), settings=Settings(anonymized_telemetry=False))
        self.addCleanup(self.db.close)
        self.collection = self.db.create_collection(COLLECTION_NAME, embedding_function=None)
        self.collection.add(ids=["Lama.pdf|1|1"], documents=["Isi dokumen lama."], embeddings=[[0.1, 0.2, 0.3]],
                            metadatas=[{"source_file": "Lama.pdf", "page_number": 1, "chunk_number": 1}])
        self.old_pdf = make_pdf(["Isi dokumen lama."])
        (self.folder / "Lama.pdf").write_bytes(self.old_pdf)
        self.before = self.old_fingerprint()
        self.pdf = make_pdf(["Kebijakan untuk dokumen baru. " * 25, "Halaman kedua dokumen baru."])
        limiter = patch.object(api.app.state, "rate_limiter", api.InMemoryRateLimiter())
        limiter.start()
        self.addCleanup(limiter.stop)
        limits = patch.object(api.app.state, "security_settings", replace(api.app.state.security_settings, rate_limit_upload=1000, rate_limit_replace=1000, rate_limit_delete=1000))
        limits.start()
        self.addCleanup(limits.stop)
        # Existing ingestion/lifecycle tests exercise the authorized admin path.
        self.admin_token = secrets.token_urlsafe(32)
        admin = patch.object(api.app.state, "document_admin", DocumentAdminConfig(self.admin_token.encode("ascii")))
        admin.start()
        self.addCleanup(admin.stop)
        self.client = TestClient(api.app, headers={ADMIN_HEADER: self.admin_token})
        self.addCleanup(self.client.close)
        for target, value in (("document_ingestion.DOCUMENTS_FOLDER", self.folder),
                              ("document_ingestion.buka_collection", lambda: self.collection)):
            patcher = patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("document_ingestion.buat_embedding", return_value=[0.2, 0.4, 0.6])
        self.embed = patcher.start()
        self.addCleanup(patcher.stop)

    def old_fingerprint(self):
        data = self.collection.get(ids=["Lama.pdf|1|1"], include=["documents", "metadatas", "embeddings"])
        data["embeddings"] = data["embeddings"].tolist()
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def upload(self, filename="Baru.pdf", data=None, content_type="application/pdf"):
        return self.client.post("/documents/upload", files={"file": (filename, self.pdf if data is None else data, content_type)})

    def assert_clean(self):
        self.assertEqual(self.collection.count(), 1)
        self.assertEqual(self.old_fingerprint(), self.before)
        self.assertFalse((self.folder / "Baru.pdf").exists())

    def test_upload_pdf_valid_membuat_record_metadata_dan_daftar_dokumen(self):
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual((self.folder / "Baru.pdf").read_bytes(), self.pdf)
        chunks = []
        for number, text in enumerate(baca_pdf(self.folder / "Baru.pdf"), start=1):
            chunks.extend(chunk_halaman(text, "Baru.pdf", number))
        ids = [f"Baru.pdf|{chunk['nomor_halaman']}|{chunk['nomor_chunk']}" for chunk in chunks]
        self.assertEqual(response.json()["chunk_count"], len(ids))
        self.assertEqual(response.json()["page_count"], 2)
        self.assertEqual(self.embed.call_count, len(ids))
        saved = self.collection.get(ids=ids, include=["metadatas", "documents", "embeddings"])
        self.assertEqual(set(saved["ids"]), set(ids))
        self.assertTrue(all(len(vector) == 3 for vector in saved["embeddings"]))
        self.assertEqual(self.collection.count(), 1 + len(ids))
        expected_text = {record_id: chunk["teks"] for record_id, chunk in zip(ids, chunks)}
        for record_id, text, metadata in zip(saved["ids"], saved["documents"], saved["metadatas"]):
            self.assertEqual(text, expected_text[record_id])
            self.assertEqual(metadata["source_file"], "Baru.pdf")
            self.assertEqual(record_id, f"Baru.pdf|{metadata['page_number']}|{metadata['chunk_number']}")
        self.assertEqual(self.old_fingerprint(), self.before)
        self.assertEqual((self.folder / "Lama.pdf").read_bytes(), self.old_pdf)
        listing = self.client.get("/documents")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["total"], 2)
        self.assertIn({"source_file": "Baru.pdf", "page_count": 2, "chunk_count": len(ids)}, listing.json()["documents"])

    def test_non_pdf_dan_pdf_palsu_ditolak(self):
        for filename, content, mime in (("catatan.txt", b"catatan", "text/plain"),
                                         ("Baru.pdf", b"Bukan isi PDF", "application/pdf"),
                                         ("Baru.pdf", self.pdf, "text/html")):
            with self.subTest(filename=filename, mime=mime):
                self.assertEqual(self.upload(filename, content, mime).status_code, 415)
        self.embed.assert_not_called()
        self.assert_clean()

    def test_pdf_kosong_rusak_dan_tanpa_teks_ditolak(self):
        for content, status in ((b"", 400), (b"%PDF-1.7\nrusak", 422), (make_pdf([""]), 422)):
            with self.subTest(status=status):
                self.assertEqual(self.upload(data=content).status_code, status)
                self.assert_clean()
        self.embed.assert_not_called()

    def test_nama_tidak_aman_ditolak(self):
        for filename in ("../escape.pdf", "bad?.pdf", "NUL.pdf", "name:stream.pdf", "name .pdf"):
            with self.subTest(filename=filename):
                self.assertEqual(self.upload(filename).status_code, 400)
        self.embed.assert_not_called()
        self.assert_clean()

    def test_path_windows_ditolak_helper_dan_parser_http_hanya_meneruskan_basename(self):
        with self.assertRaises(document_ingestion.DocumentError):
            document_ingestion.validasi_nama("C:\\tmp\\escape.pdf")
        # Parser multipart menghapus path Windows sebelum endpoint dipanggil.
        response = self.upload("C:\\tmp\\escape.pdf")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["source_file"], "escape.pdf")
        self.assertTrue((self.folder / "escape.pdf").is_file())
        self.assertEqual(self.old_fingerprint(), self.before)

    def test_nama_duplikat_termasuk_perbedaan_huruf_besar_ditolak(self):
        for filename in ("Lama.pdf", "LAMA.PDF"):
            with self.subTest(filename=filename):
                response = self.upload(filename)
                self.assertEqual(response.status_code, 409)
                self.assertIn("sudah", response.json()["detail"])
        self.embed.assert_not_called()
        self.assert_clean()
        self.assertEqual((self.folder / "Lama.pdf").read_bytes(), self.old_pdf)

    def test_duplikat_di_knowledge_base_ditolak_meski_file_tidak_ada(self):
        (self.folder / "Lama.pdf").unlink()
        self.assertEqual(self.upload("Lama.pdf").status_code, 409)
        self.assertEqual(self.old_fingerprint(), self.before)
        self.embed.assert_not_called()

    def test_upload_ulang_tidak_menambah_record_atau_embedding(self):
        self.assertEqual(self.upload().status_code, 201)
        count, calls = self.collection.count(), self.embed.call_count
        self.assertEqual(self.upload().status_code, 409)
        self.assertEqual(self.collection.count(), count)
        self.assertEqual(self.embed.call_count, calls)

    def test_embedding_gagal_membersihkan_file_tanpa_record_parsial(self):
        self.embed.side_effect = [[0.2, 0.4, 0.6], URLError("offline")]
        response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Layanan AI sedang tidak tersedia.")
        self.assertEqual(response.json()["code"], "AI_UNAVAILABLE")
        self.assert_clean()
        self.assertEqual(self.client.get("/documents").json()["total"], 1)

    def test_embedding_kosong_atau_dimensi_berbeda_ditolak(self):
        for vector in ([], [0.5], [float("nan"), 0.2, 0.3]):
            with self.subTest(vector=vector):
                self.embed.return_value = vector
                self.assertGreaterEqual(self.upload().status_code, 400)
                self.assert_clean()

    def test_penulisan_chroma_parsial_dirollback_dan_bisa_dicoba_lagi(self):
        add = self.collection.add

        def partial_add(**kwargs):
            add(**{key: value[:1] for key, value in kwargs.items()})
            raise RuntimeError("Simulasi database gagal setelah satu record.")

        with patch.object(type(self.collection), "add", side_effect=partial_add):
            response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assert_clean()
        self.assertEqual(self.upload().status_code, 201)

    def test_gagal_verifikasi_record_juga_dirollback(self):
        get = self.collection.get

        def wrong_readback(**kwargs):
            data = get(**kwargs)
            if kwargs.get("where") == {"source_file": "Baru.pdf"} and data["ids"]:
                data["documents"][0] = "Baca kembali tidak sesuai."
            return data

        with patch.object(type(self.collection), "get", side_effect=wrong_readback):
            self.assertEqual(self.upload().status_code, 500)
        self.assert_clean()

    def test_gagal_batch_kedua_membersihkan_batch_pertama(self):
        add = self.collection.add
        calls = 0

        def fail_second_batch(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("Batch kedua gagal.")
            add(**kwargs)

        with patch("document_ingestion.CHROMA_BATCH_SIZE", 1), patch.object(type(self.collection), "add", side_effect=fail_second_batch):
            response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(calls, 2)
        self.assert_clean()

    def test_rollback_gagal_dilaporkan_sebagai_error_bukan_sukses(self):
        with patch.object(type(self.collection), "add", side_effect=RuntimeError("add gagal")), patch.object(type(self.collection), "delete", side_effect=RuntimeError("delete gagal")):
            response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assertIn("pemulihan belum lengkap", response.json()["detail"])
        self.assertEqual(response.json()["code"], "DOCUMENT_ROLLBACK_INCOMPLETE")
        self.assertFalse((self.folder / "Baru.pdf").exists())
        self.assertEqual(self.old_fingerprint(), self.before)

    def test_batas_ukuran_membersihkan_file(self):
        with patch("document_ingestion.MAX_PDF_BYTES", 50):
            self.assertEqual(self.upload().status_code, 413)
        self.assert_clean()

    def test_dua_upload_bersamaan_hanya_satu_berhasil(self):
        def upload():
            try:
                document_ingestion.ingest_pdf("Baru.pdf", io.BytesIO(self.pdf))
                return 201
            except document_ingestion.DocumentError as error:
                return error.status_code
        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(lambda _: upload(), range(2)))
        self.assertEqual(sorted(statuses), [201, 409])
        self.assertEqual(self.old_fingerprint(), self.before)

    def test_database_tidak_tersedia(self):
        with patch("document_ingestion.buka_collection", side_effect=FileNotFoundError("hilang")):
            self.assertEqual(self.upload().status_code, 503)
            self.assertEqual(self.client.get("/documents").status_code, 503)
        self.assert_clean()

    def test_file_belum_diindex_tidak_dilaporkan_sebagai_dokumen_tersedia(self):
        (self.folder / "Belum_index.pdf").write_bytes(self.pdf)
        listing = self.client.get("/documents").json()
        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["documents"][0]["source_file"], "Lama.pdf")


if __name__ == "__main__":
    unittest.main()
