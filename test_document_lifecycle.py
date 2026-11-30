import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

import document_ingestion as ingestion
import test_document_upload as fixtures
from knowledge_catalog import buat_catalog, label_dokumen
from query_router import buat_overview


class DocumentLifecycleTests(unittest.TestCase):
    # Pakai fixture PDF + persistent ChromaDB sementara dari Tahap 13A.
    setUp = fixtures.DocumentUploadTests.setUp
    old_fingerprint = fixtures.DocumentUploadTests.old_fingerprint
    upload = fixtures.DocumentUploadTests.upload

    def capture(self, filename="Lama.pdf"):
        data = self.collection.get(where={"source_file": filename}, include=["documents", "metadatas", "embeddings"])
        rows = sorted(zip(data["ids"], data["documents"], data["metadatas"], data["embeddings"].tolist()))
        file = self.folder / filename
        return file.read_bytes() if file.exists() else None, json.dumps(rows, sort_keys=True)

    def replace(self, data=None, filename="Lama.pdf", uploaded="Pengganti.pdf"):
        return self.client.put(f"/documents/{filename}", files={"file": (uploaded, self.pdf if data is None else data, "application/pdf")})

    def test_delete_file_dan_seluruh_chunk_tanpa_mengubah_dokumen_lain(self):
        self.assertEqual(self.upload().status_code, 201)
        other = self.capture()
        count = len(self.collection.get(where={"source_file": "Baru.pdf"}, include=[])["ids"])
        response = self.client.delete("/documents/Baru.pdf")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["filename"], "Baru.pdf")
        self.assertEqual(response.json()["deleted_chunk_count"], count)
        self.assertFalse((self.folder / "Baru.pdf").exists())
        self.assertEqual(self.collection.get(where={"source_file": "Baru.pdf"}, include=[])["ids"], [])
        self.assertEqual(self.capture(), other)
        self.assertEqual(self.client.get("/documents").json()["total"], 1)

    def test_delete_tidak_ada_dan_nama_unsafe_ditolak(self):
        before = self.capture()
        for filename, status in (("Tidak_ada.pdf", 404), ("NUL.pdf", 400), ("bad:name.pdf", 400)):
            self.assertEqual(self.client.delete(f"/documents/{filename}").status_code, status)
        self.assertEqual(self.capture(), before)
        self.embed.assert_not_called()

    def test_delete_case_insensitive_dan_catalog_kosong(self):
        response = self.client.delete("/documents/LAMA.PDF")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["filename"], "Lama.pdf")
        self.assertFalse((self.folder / "Lama.pdf").exists())
        self.assertEqual(self.collection.count(), 0)
        self.assertEqual(buat_catalog(self.collection), [])
        answer, sources = buat_overview(self.collection)
        self.assertIn("Belum ada dokumen", answer)
        self.assertEqual(sources, [])

    def test_delete_membersihkan_record_meski_pdf_sudah_tidak_ada(self):
        (self.folder / "Lama.pdf").unlink()
        self.assertEqual(self.client.delete("/documents/Lama.pdf").status_code, 200)
        self.assertEqual(self.collection.count(), 0)

    def test_delete_gagal_setelah_hapus_sebagian_record_restore_snapshot(self):
        before = self.capture()
        delete = self.collection.delete
        failed = False

        def fail_once(**kwargs):
            nonlocal failed
            delete(**kwargs)
            if not failed:
                failed = True
                raise RuntimeError("Gagal setelah delete record.")

        with patch.object(type(self.collection), "delete", side_effect=fail_once):
            response = self.client.delete("/documents/Lama.pdf")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.capture(), before)
        self.embed.assert_not_called()

    def test_delete_file_gagal_restore_record_lama(self):
        before = self.capture()
        unlink = Path.unlink

        def fail_target(path, *args, **kwargs):
            if path == self.folder / "Lama.pdf":
                raise OSError("Simulasi file terkunci.")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", fail_target):
            response = self.client.delete("/documents/Lama.pdf")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.capture(), before)

    def test_delete_gagal_setelah_file_hilang_restore_file_dan_record(self):
        before = self.capture()
        verify = ingestion.verify_records
        calls = 0

        def fail_second(*args):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("Verifikasi setelah unlink gagal.")
            return verify(*args)

        with patch("document_ingestion.verify_records", side_effect=fail_second):
            response = self.client.delete("/documents/Lama.pdf")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.capture(), before)

    def test_replace_valid_mempertahankan_identitas_dan_dokumen_lain(self):
        self.assertEqual(self.upload().status_code, 201)
        other = self.capture("Baru.pdf")
        # PDF pengganti identik dengan fixture Baru.pdf; jumlahnya tidak lagi
        # dikunci ke tiga chunk character-only 16B.
        expected_count = len(self.collection.get(where={"source_file": "Baru.pdf"}, include=[])["ids"])
        response = self.replace()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["filename"], "Lama.pdf")
        self.assertEqual(response.json()["old_chunk_count"], 1)
        self.assertEqual(response.json()["new_chunk_count"], expected_count)
        self.assertEqual((self.folder / "Lama.pdf").read_bytes(), self.pdf)
        self.assertFalse((self.folder / "Pengganti.pdf").exists())
        new = self.collection.get(where={"source_file": "Lama.pdf"}, include=["documents", "metadatas"])
        self.assertEqual(len(new["ids"]), expected_count)
        self.assertTrue(all(record_id.startswith("Lama.pdf|") for record_id in new["ids"]))
        self.assertNotIn("Isi dokumen lama.", new["documents"])
        self.assertEqual(self.capture("Baru.pdf"), other)

    def test_replace_lebih_pendek_menghapus_chunk_ekor_lama(self):
        self.assertEqual(self.replace().status_code, 200)
        old_count = len(self.collection.get(where={"source_file": "Lama.pdf"}, include=[])["ids"])
        self.assertGreater(old_count, 1)
        response = self.replace(fixtures.make_pdf(["Pengganti pendek."]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.json()["old_chunk_count"], response.json()["new_chunk_count"]), (old_count, 1))
        self.assertEqual(self.collection.get(where={"source_file": "Lama.pdf"}, include=[])["ids"], ["Lama.pdf|1|1"])
        self.assertEqual(len(buat_catalog(self.collection)), 1)

    def test_replace_invalid_tidak_merusak_file_record_atau_catalog(self):
        before = self.capture()
        for content, uploaded, status in ((b"teks", "x.txt", 415), (b"teks", "x.pdf", 415),
                                          (b"", "x.pdf", 400), (fixtures.make_pdf([""]), "x.pdf", 422)):
            with self.subTest(status=status):
                response = self.replace(content, uploaded=uploaded)
                self.assertEqual(response.status_code, status)
                self.assertEqual(self.capture(), before)
                self.assertEqual(len(buat_catalog(self.collection)), 1)
        self.embed.assert_not_called()
        self.assertFalse(any(path.name.startswith(".replace-") for path in self.folder.iterdir()))

    def test_replace_tidak_ada_ditolak_sebelum_embedding(self):
        self.assertEqual(self.replace(filename="Tidak_ada.pdf").status_code, 404)
        self.embed.assert_not_called()

    def test_replace_embedding_gagal_tidak_menyentuh_data_aktif(self):
        before = self.capture()
        self.embed.side_effect = [[0.2, 0.4, 0.6], URLError("offline")]
        response = self.replace()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.capture(), before)

    def test_replace_commit_parsial_restore_file_teks_metadata_dan_embedding(self):
        self.assertEqual(self.upload().status_code, 201)
        before, other = self.capture(), self.capture("Baru.pdf")
        add = self.collection.add

        def fail_after_write(**kwargs):
            add(**{key: value[:1] for key, value in kwargs.items()})
            raise RuntimeError("Gagal setelah satu chunk baru tersimpan.")

        calls = self.embed.call_count
        expected_embeddings = len(self.collection.get(where={"source_file": "Baru.pdf"}, include=[])["ids"])
        with patch.object(type(self.collection), "add", side_effect=fail_after_write):
            response = self.replace()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.capture(), before)
        self.assertEqual(self.capture("Baru.pdf"), other)
        self.assertEqual(self.embed.call_count - calls, expected_embeddings)  # Restore memakai snapshot, tanpa embedding baru.

    def test_replace_file_commit_gagal_tidak_menghapus_data_lama(self):
        before = self.capture()
        with patch("document_ingestion.os.replace", side_effect=OSError("Simulasi file terkunci.")):
            response = self.replace()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.capture(), before)

    def test_replace_gagal_batch_kedua_restore_tanpa_campuran_chunk(self):
        before = self.capture()
        add, calls = self.collection.add, 0

        def fail_second(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise RuntimeError("Batch kedua gagal.")
            add(**kwargs)

        with patch("document_ingestion.CHROMA_BATCH_SIZE", 1), patch.object(type(self.collection), "add", side_effect=fail_second):
            response = self.replace()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.capture(), before)

    def test_replace_rollback_db_gagal_tetap_mencoba_restore_file(self):
        before_file = (self.folder / "Lama.pdf").read_bytes()
        with patch.object(type(self.collection), "add", side_effect=RuntimeError("commit gagal")), patch.object(type(self.collection), "upsert", side_effect=RuntimeError("restore DB gagal")):
            response = self.replace()
        self.assertEqual(response.status_code, 500)
        self.assertIn("belum lengkap", response.json()["detail"])
        self.assertEqual((self.folder / "Lama.pdf").read_bytes(), before_file)

    def test_dynamic_catalog_upload_replace_delete_melalui_chat(self):
        name = "06_SOP_Pengadaan_dan_Vendor.pdf"
        question = {"question": "Topik apa saja yang bisa saya tanyakan?"}
        with patch("api.buka_collection", return_value=self.collection):
            self.assertNotIn("Pengadaan dan Vendor", self.client.post("/chat", json=question).json()["answer"])
            self.assertEqual(self.upload(name).status_code, 201)
            response = self.client.post("/chat", json=question)
            self.assertEqual(response.status_code, 200)
            self.assertIn("Pengadaan dan Vendor", response.json()["answer"])
            self.assertEqual(len(response.json()["sources"]), 2)
            response = self.replace(fixtures.make_pdf(["Kebijakan vendor baru."]), filename=name)
            self.assertEqual(response.status_code, 200)
            overview = self.client.post("/chat", json=question).json()
            self.assertEqual(overview["answer"].count("Pengadaan dan Vendor"), 1)
            self.assertEqual(len(overview["sources"]), 2)
            self.assertEqual(self.client.delete(f"/documents/{name}").status_code, 200)
            overview = self.client.post("/chat", json=question).json()
            self.assertNotIn("Pengadaan dan Vendor", overview["answer"])
            self.assertEqual(len(overview["sources"]), 1)

    def test_label_catalog_dinamis_tanpa_daftar_topik_manual(self):
        self.assertEqual(label_dokumen("01_SOP_Cuti_dan_Kehadiran.pdf"), "Cuti dan Kehadiran")
        self.assertEqual(label_dokumen("06_sop_pengadaan_dan_vendor.pdf"), "Pengadaan dan Vendor")
        self.assertEqual(label_dokumen("WFH_dan_VPN.PDF"), "WFH dan VPN")
        self.assertEqual(label_dokumen("Kebijakan_Baru.pdf"), "Kebijakan Baru")


if __name__ == "__main__":
    unittest.main()
