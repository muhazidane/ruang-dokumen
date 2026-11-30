import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import document_ingestion
import test_document_upload as fixtures
from test_document_upload import make_pdf


class DocumentFileTests(unittest.TestCase):
    # Folder + persistent registry sementara; PDF/ChromaDB asli tidak disentuh.
    setUp = fixtures.DocumentUploadTests.setUp
    old_fingerprint = fixtures.DocumentUploadTests.old_fingerprint
    upload = fixtures.DocumentUploadTests.upload

    def url(self, filename="Lama.pdf"):
        return f"/documents/file/{quote(filename, safe='')}"

    def test_pdf_aktif_inline_content_type_dan_bytes_asli(self):
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.old_pdf)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.headers["content-disposition"].startswith("inline;"))
        self.assertIn("Lama.pdf", response.headers["content-disposition"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        self.assertEqual(self.old_fingerprint(), self.before)
        self.embed.assert_not_called()

    def test_range_request_untuk_native_pdf_viewer(self):
        response = self.client.get(self.url(), headers={"Range": "bytes=0-4"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.content, b"%PDF-")
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_filename_tidak_ada_404(self):
        self.assertEqual(self.client.get(self.url("TidakAda.pdf")).status_code, 404)

    def test_non_pdf_ditolak_sebelum_registry_dibuka(self):
        (self.folder / "rahasia.txt").write_text("bukan PDF", encoding="utf-8")
        with patch("document_ingestion.buka_collection") as opened:
            for name in ("rahasia.txt", "main.py", "file.pdf.exe"):
                with self.subTest(name=name):
                    self.assertEqual(self.client.get(self.url(name)).status_code, 415)
        opened.assert_not_called()

    def test_path_traversal_dan_nama_windows_aneh_ditolak(self):
        secret = self.root / "Rahasia.pdf"
        secret.write_bytes(make_pdf(["Rahasia di luar documents."]))
        names = ("../Rahasia.pdf", "../../Rahasia.pdf", "..\\Rahasia.pdf", "C:\\Rahasia.pdf",
                 "NUL.pdf", "CON.pdf", "A:stream.pdf", "nama .pdf", "bad\x00.pdf", "x?.pdf", "x#.pdf")
        with patch("document_ingestion.buka_collection") as opened:
            for name in names:
                with self.subTest(name=name):
                    response = self.client.get(self.url(name))
                    self.assertIn(response.status_code, (400, 404, 415))
                    self.assertNotEqual(response.content, secret.read_bytes())
            for path in ("/documents/file/%252e%252e%252fRahasia.pdf", "/documents/file/%2e%2e%2fRahasia.pdf"):
                with self.subTest(path=path):
                    self.assertIn(self.client.get(path).status_code, (400, 404))
        opened.assert_not_called()

    def test_pdf_di_folder_tanpa_registry_tidak_aktif(self):
        (self.folder / "Orphan.pdf").write_bytes(self.pdf)
        self.assertEqual(self.client.get(self.url("Orphan.pdf")).status_code, 404)

    def test_registry_tanpa_file_tidak_bisa_dibuka(self):
        (self.folder / "Lama.pdf").unlink()
        self.assertEqual(self.client.get(self.url()).status_code, 404)

    def test_file_pdf_terdaftar_tetapi_content_non_pdf_ditolak(self):
        (self.folder / "Lama.pdf").write_bytes(b"<html>Ini bukan PDF</html>")
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 415)
        self.assertEqual(response.headers["content-type"], "application/json")

    def test_symbolic_link_ditolak_tanpa_membaca_target(self):
        # Mock deteksi symlink agar tes juga berjalan pada Windows tanpa hak
        # membuat symlink. Containment nyata diuji terpisah oleh helper lifecycle.
        original = Path.is_symlink
        target = self.folder / "Lama.pdf"
        with patch.object(Path, "is_symlink", lambda path: path == target or original(path)):
            self.assertEqual(self.client.get(self.url()).status_code, 400)

    def test_upload_langsung_dapat_dibuka_dengan_filename_terencode(self):
        name = "Kebijakan Cuti (Baru).pdf"
        self.assertEqual(self.upload(name).status_code, 201)
        response = self.client.get(self.url(name))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.pdf)
        self.assertEqual(self.old_fingerprint(), self.before)

    def test_filename_unicode_dan_case_insensitive_mengikuti_lifecycle(self):
        name = "Kebijakan Café.pdf"
        self.assertEqual(self.upload(name).status_code, 201)
        response = self.client.get(self.url("KEBIJAKAN CAFÉ.PDF"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, self.pdf)
        self.assertIn("filename*=utf-8''", response.headers["content-disposition"])

    def test_delete_membuat_url_lama_404(self):
        url = self.url()
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.delete("/documents/Lama.pdf").status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertFalse((self.folder / "Lama.pdf").exists())

    def test_replace_url_sama_pdf_terbaru_tanpa_copy_atau_cache(self):
        url = self.url()
        old = self.client.get(url)
        updated = make_pdf(["Versi PDF terbaru setelah replace."])
        replacement = self.client.put("/documents/Lama.pdf", files={"file": ("Nama pengganti.pdf", updated, "application/pdf")})
        self.assertEqual(replacement.status_code, 200, replacement.text)
        latest = self.client.get(url)
        self.assertEqual(latest.status_code, 200)
        self.assertEqual(latest.content, updated)
        self.assertNotEqual(old.content, latest.content)
        self.assertEqual(latest.headers["cache-control"], "no-store")
        self.assertEqual({path.name for path in self.folder.iterdir()}, {"Lama.pdf"})
        self.assertEqual(self.client.get(self.url("Nama pengganti.pdf")).status_code, 404)

    def test_registry_tidak_tersedia_503_tidak_melayani_file_fisik(self):
        with patch("document_ingestion.buka_collection", side_effect=FileNotFoundError("DB hilang")):
            self.assertEqual(self.client.get(self.url()).status_code, 503)


if __name__ == "__main__":
    unittest.main()
