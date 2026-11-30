import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chromadb
from chromadb.config import Settings

import chunker
import document_ingestion as ingestion
import evidence_selector
import corpus_migration
from context_expansion import perluas_context
from pdf_reader import baca_pdf, cari_pdf
from vector_store import COLLECTION_NAME, buat_id
import test_document_upload as fixtures


class SmartChunkTests(unittest.TestCase):
    def test_sebelum_after_hanya_chunking_metadata_yang_berubah(self):
        root = Path(__file__).resolve().parent
        before = json.loads((root / "corpus_smart_preflight_16c.json").read_text(encoding="utf-8"))
        # 16D hanya menambahkan adapter generator; algoritma 16C tetap dibekukan.
        allowed = {"chunker.py", "document_ingestion.py", "embedder.py", "vector_store.py", "corpus_migration.py", "rag_chat.py", "llm_provider.py"}
        actual = corpus_migration.pipeline_hashes()
        from test_twohop_expansion import assert_authorized_context_delta
        assert_authorized_context_delta(self, {k: v for k, v in actual.items() if k not in allowed},
                         {k: v for k, v in before["pipeline_before"].items() if k not in allowed})
        self.assertEqual({name: corpus_migration.digest(root / name) for name in before["protected"]}, before["protected"])

    def chunks(self, text, **kwargs):
        return chunker.chunk_halaman(text, "Uji.pdf", 2, **kwargs)

    def test_kalimat_utuh_dan_tidak_ada_kata_terpotong(self):
        text = " ".join(f"Kalimat nomor {i} mempunyai beberapa kata yang tetap utuh." for i in range(30))
        chunks = self.chunks(text, chunk_size=150, chunk_overlap=60)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(row["teks"].endswith(".") for row in chunks))
        self.assertTrue(all(row["teks"].startswith("Kalimat") for row in chunks))

    def test_paragraf_pendek_dalam_section_yang_sama_bergabung(self):
        chunks = self.chunks("1. Ketentuan\nParagraf pertama menjelaskan aturan.\n\nParagraf kedua menjelaskan syarat.")
        self.assertEqual(len(chunks), 1)
        self.assertIn("Paragraf pertama", chunks[0]["teks"])
        self.assertIn("Paragraf kedua", chunks[0]["teks"])

    def test_paragraf_besar_dipecah_pada_sentence_boundary(self):
        text = " ".join("Kalimat ini berisi penjelasan lengkap dan dapat dipisahkan." for _ in range(60))
        chunks = self.chunks(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(row["teks"]) <= chunker.SOFT_MAX for row in chunks))
        self.assertTrue(all(row["teks"].endswith("dipisahkan.") for row in chunks))

    def test_heading_memiliki_section_title(self):
        chunks = self.chunks("2.1 Perjalanan Dinas\nAjukan perjalanan sesuai ketentuan.\n2.2 Pembayaran\nLampirkan bukti transaksi.")
        self.assertEqual([row["section_title"] for row in chunks], ["2.1 Perjalanan Dinas", "2.2 Pembayaran"])

    def test_parent_heading_tanpa_isi_tidak_membuat_chunk_header_sendiri(self):
        chunks = self.chunks("Header dokumen\nHalaman 2\n2. Ketentuan Operasional\n2.1 Prosedur\nGunakan prosedur yang ditentukan.")
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["section_title"], "2.1 Prosedur")
        self.assertIn("Header dokumen", chunks[0]["teks"])

    def test_aturan_dan_exception_langsung_dipertahankan(self):
        text = "1. Aturan\nBatas normal pengajuan adalah sepuluh hari kerja.\n\nPengecualian berlaku untuk keadaan darurat dengan approval tertulis."
        chunks = self.chunks(text)
        self.assertEqual(len(chunks), 1)
        self.assertIn("Batas normal", chunks[0]["teks"])
        self.assertIn("Pengecualian", chunks[0]["teks"])

    def test_rule_exception_dapat_dipindah_bersama_saat_overflow(self):
        paragraphs = ["Latar belakang singkat menjelaskan kebijakan bagi seluruh pegawai.",
                      "Aturan normal berlaku selama sepuluh hari.",
                      "Kecuali ada izin tertulis untuk kondisi khusus."]
        chunks = chunker._pack(paragraphs, 80, 110, 0)
        self.assertTrue(any(paragraphs[1] in text and paragraphs[2] in text for text in chunks))

    def test_overlap_satu_kalimat_utuh_bukan_slice(self):
        sentences = [f"Kalimat {i} menjelaskan satu aturan yang utuh." for i in range(14)]
        chunks = self.chunks(" ".join(sentences), chunk_size=120, chunk_overlap=60)
        self.assertTrue(any(first["teks"].split("\n\n")[-1] == second["teks"].split("\n\n")[0]
                            for first, second in zip(chunks, chunks[1:])))
        self.assertTrue(all(row["teks"].startswith("Kalimat") for row in chunks))

    def test_overlap_tidak_menyalin_lintas_section(self):
        chunks = self.chunks("1. Satu\nAturan pertama berlaku.\n2. Dua\nAturan kedua berlaku.")
        self.assertNotIn("Aturan pertama", chunks[1]["teks"])

    def test_tanpa_heading_memakai_fallback_kosong(self):
        self.assertEqual(self.chunks("Isi paragraf tanpa heading.")[0]["section_title"], "")

    def test_heading_tidak_diwariskan_ke_halaman_lain(self):
        self.chunks("1. Aturan\nKebijakan yang dijelaskan.")
        next_page = chunker.chunk_halaman("Lanjutan paragraf tanpa judul.", "Uji.pdf", 3)
        self.assertEqual(next_page[0]["section_title"], "")
        self.assertEqual(next_page[0]["nomor_halaman"], 3)

    def test_id_deterministik_unik_dan_page_provenance(self):
        text = "2.1 Syarat\n" + "Syarat lengkap harus dipenuhi. " * 80
        chunks = self.chunks(text)
        self.assertEqual(chunks, self.chunks(text))
        ids = [buat_id(chunker.metadata_chunk(row)) for row in chunks]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual([row["nomor_chunk"] for row in chunks], list(range(1, len(chunks) + 1)))
        self.assertTrue(all(row["nomor_halaman"] == 2 for row in chunks))

    def test_kalimat_tunggal_tidak_wajar_pakai_batas_kata(self):
        chunks = self.chunks("panjang " * 1000)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(set(row["teks"].split()) == {"panjang"} for row in chunks))
        self.assertTrue(all(len(row["teks"]) <= chunker.SOFT_MAX for row in chunks))

    def test_tabel_pendek_dengan_rule_exception_tidak_dipecah(self):
        table = "3. Aturan dan Pengecualian\nTopik\nAturan Utama\nPengecualian / Catatan\nPengajuan\nMinimal 10 hari kerja.\nDarurat perlu alasan tertulis dan Director."
        chunks = self.chunks(table)
        self.assertEqual(len(chunks), 1)
        self.assertIn("Minimal 10 hari kerja.", chunks[0]["teks"])
        self.assertIn("Director.", chunks[0]["teks"])

    def test_kosong_dan_konfigurasi_tidak_valid(self):
        self.assertEqual(self.chunks("   \n"), [])
        with self.assertRaises(ValueError):
            self.chunks("teks", chunk_size=0)
        with self.assertRaises(ValueError):
            self.chunks("teks", chunk_overlap=900)

    def test_seluruh_token_pdf_v2_tetap_tersedia_dalam_urutan(self):
        for path in cari_pdf():
            for page, text in enumerate(baca_pdf(path), 1):
                chunks = chunker.chunk_halaman(text, path.name, page)
                tokens = iter(" ".join(row["teks"] for row in chunks).split())
                for expected in text.split():
                    self.assertTrue(any(token == expected for token in tokens), (path.name, page, expected))


class SmartMetadataIntegrationTests(unittest.TestCase):
    def test_ingestion_neighbor_retrieval_evidence_dan_lifecycle_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            client = chromadb.PersistentClient(path=str(root / "db"), settings=Settings(anonymized_telemetry=False))
            try:
                collection = client.create_collection(COLLECTION_NAME, embedding_function=None)
                text = "1. Klaim\nBatas klaim maksimal 30 hari kalender setelah transaksi.\n2. Persetujuan\nPengajuan klaim disetujui atasan langsung."
                with patch("document_ingestion.baca_pdf", return_value=[text]), patch("document_ingestion.buat_embedding", return_value=[0.1, 0.2, 0.3]):
                    prepared = ingestion.prepare_pdf("Uji.pdf", io.BytesIO(fixtures.make_pdf(["PDF valid."])), "application/pdf", collection, root)
                ingestion.write_records(collection, prepared)
                ingestion.verify_records(collection, "Uji.pdf", prepared)
                queried = collection.query(query_embeddings=[[0.1, 0.2, 0.3]], n_results=1, include=["documents", "metadatas", "distances"])
                expanded = perluas_context(collection, queried)
                self.assertEqual(set(expanded["ids"][0]), set(prepared["ids"]))
                self.assertEqual({m["section_title"] for m in expanded["metadatas"][0]}, {"1. Klaim", "2. Persetujuan"})
                sources, _, = evidence_selector.pilih_evidence("Berapa batas klaim?", "Batas klaim 30 hari kalender setelah transaksi.", expanded,
                    prepared["ids"], lambda *args: json.dumps({"evidence_ids": [prepared["ids"][0]]}))
                self.assertEqual(sources[0]["page_number"], 1)
                snapshot = ingestion.snapshot_document(collection, "Uji.pdf", prepared["path"])
                self.assertTrue(all("section_title" in m for m in snapshot["records"]["metadatas"]))
            finally:
                client.close()


if __name__ == "__main__":
    unittest.main()
