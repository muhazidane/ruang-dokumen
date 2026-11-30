"""Logic migration/router V2; seluruh database pengujian bersifat sementara."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import chromadb
from chromadb.config import Settings

import corpus_migration as migration
import query_router
import query_rewriter
import test_document_upload as fixtures
from vector_store import COLLECTION_NAME


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.active = self.root / "chroma_data"
        self.active.mkdir()
        (self.active / "chroma.sqlite3").write_bytes(b"old database sentinel")
        self.documents = self.root / "documents"
        self.documents.mkdir()
        (self.documents / "Sama.pdf").write_bytes(fixtures.make_pdf(["Teks Corpus V2 yang baru."]))

    def test_backup_identik_dan_tidak_menimpa_backup_lama(self):
        backup = self.root / "backup"
        migration.backup_database(self.root, self.active, backup)
        self.assertEqual(migration.tree_hashes(self.active), migration.tree_hashes(backup))
        with self.assertRaises(FileExistsError):
            migration.backup_database(self.root, self.active, backup)
        self.assertEqual((backup / "chroma.sqlite3").read_bytes(), b"old database sentinel")

    def test_path_di_luar_workspace_ditolak(self):
        with self.assertRaises(ValueError):
            migration.owned_directory(self.root, self.root.parent)

    def test_switch_setelah_validasi_dan_hapus_rollback(self):
        staging, rollback = self.root / "staging", self.root / "rollback"
        staging.mkdir()
        (staging / "chroma.sqlite3").write_bytes(b"new database")
        def verify():
            self.assertEqual((self.active / "chroma.sqlite3").read_bytes(), b"new database")
            return {"valid": True}
        self.assertEqual(migration.activate_database(self.root, self.active, staging, rollback, verify), {"valid": True})
        self.assertFalse(staging.exists())
        self.assertFalse(rollback.exists())

    def test_switch_gagal_validasi_memulihkan_database_lama(self):
        staging, rollback = self.root / "staging", self.root / "rollback"
        staging.mkdir()
        (staging / "chroma.sqlite3").write_bytes(b"new database")
        with self.assertRaisesRegex(ValueError, "invalid"):
            migration.activate_database(self.root, self.active, staging, rollback,
                                        MagicMock(side_effect=ValueError("invalid")))
        self.assertEqual((self.active / "chroma.sqlite3").read_bytes(), b"old database sentinel")
        self.assertEqual((staging / "chroma.sqlite3").read_bytes(), b"new database")

    def test_switch_gagal_rename_memulihkan_database_lama(self):
        with self.assertRaises(FileNotFoundError):
            migration.activate_database(self.root, self.active, self.root / "absent", self.root / "rollback", MagicMock())
        self.assertEqual((self.active / "chroma.sqlite3").read_bytes(), b"old database sentinel")

    def test_jumlah_pdf_tidak_sesuai_ditolak_sebelum_rebuild(self):
        with self.assertRaises(ValueError):
            migration.scan_documents(self.documents, 10)

    def test_build_memakai_ingestion_lama_dan_persisten_di_proses_baru(self):
        staging, output = self.root / "staging", self.root / "build.json"
        with patch("document_ingestion.buat_embedding", return_value=[0.1, 0.2, 0.3]) as embed:
            migration.worker("build", staging, self.documents, output, 1)
        built = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(embed.call_count, built["record_count"])
        fresh = migration.run_worker("verify", staging, self.documents, self.root / "fresh.json", 1)
        self.assertEqual(fresh, built)
        self.assertTrue(fresh["exact_fresh_chunks_match"])
        self.assertEqual(fresh["dimensions"], 3)

    def test_ingestion_gagal_tidak_mengubah_active_dan_backup_tetap_ada(self):
        def fail_build(mode, folder, *_):
            if mode == "snapshot":
                return {"record_count": 1}
            folder.mkdir()
            (folder / "partial.sqlite3").write_bytes(b"partial")
            raise RuntimeError("embedding gagal")
        with patch.object(migration, "run_worker", side_effect=fail_build):
            with self.assertRaisesRegex(RuntimeError, "embedding gagal"):
                migration.migrate(self.root, expected_count=1)
        self.assertEqual((self.active / "chroma.sqlite3").read_bytes(), b"old database sentinel")
        backup = next(self.root.glob("chroma_data_backup_corpus_v1_*"))
        self.assertEqual(migration.tree_hashes(self.active), migration.tree_hashes(backup))
        report = json.loads(next(self.root.glob("corpus_v2_migration_16a_*.json")).read_text())
        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["failed_staging_removed"])
        self.assertFalse(list(self.root.glob("chroma_data_corpus_v2_staging_*")))

    def test_stale_teks_meski_filename_dan_id_sama_tetap_ditolak(self):
        client = chromadb.PersistentClient(path=str(self.root / "testdb"), settings=Settings(anonymized_telemetry=False))
        self.addCleanup(client.close)
        collection = client.create_collection(COLLECTION_NAME, embedding_function=None)
        metadata = {"source_file": "Sama.pdf", "page_number": 1, "chunk_number": 1}
        collection.add(ids=["Sama.pdf|1|1"], documents=["Teks Corpus V1 lama."], embeddings=[[0.1, 0.2]], metadatas=[metadata])
        _, expected = migration.scan_documents(self.documents, 1)
        with self.assertRaisesRegex(ValueError, "stale"):
            migration.snapshot(collection, expected)

    def test_record_tambahan_stale_dan_embedding_kosong_ditolak(self):
        collection = MagicMock()
        collection.count.return_value = 1
        collection.get.return_value = {"ids": ["Sama.pdf|1|1"], "embeddings": [[]],
            "documents": ["text"], "metadatas": [{"source_file": "Sama.pdf", "page_number": 1, "chunk_number": 1}]}
        with self.assertRaisesRegex(ValueError, "stale/missing"):
            migration.snapshot(collection, {})
        with self.assertRaisesRegex(ValueError, "Embedding kosong"):
            migration.snapshot(collection)

    def test_arsip_v1_dan_quality_pipeline_tetap_sama(self):
        before = json.loads((migration.ROOT / "corpus_v2_preflight_16a.json").read_text(encoding="utf-8"))
        # File evaluation_v2_* baru bukan bagian arsip V1. Tetap periksa setiap
        # nama historis yang benar-benar dibekukan pada preflight 16A.
        self.assertEqual({name: migration.digest(migration.ROOT / name) for name in before["historical"]},
                         before["historical"])
        # Hanya router alias yang diizinkan berubah di Tahap 16A.
        allowed = {"query_router.py", "chunker.py", "document_ingestion.py", "embedder.py", "vector_store.py", "corpus_migration.py", "rag_chat.py", "llm_provider.py"}
        from test_twohop_expansion import assert_authorized_context_delta
        assert_authorized_context_delta(self, {k: v for k, v in migration.pipeline_hashes().items() if k not in allowed},
                         {k: v for k, v in before["pipeline_before"].items() if k not in allowed})


class CorpusV2RouterTests(unittest.TestCase):
    def test_alias_baru_dan_sinonim_informal(self):
        groups = {
            "kompensasi": ["gaji", "salary", "upah", "kompensasi"],
            "promosi": ["promosi", "naik jabatan", "kenaikan jabatan"],
            "corporate card": ["corporate card", "kartu perusahaan", "pengeluaran bisnis"],
            "remote work dan BYOD": ["remote work", "BYOD", "perangkat pribadi", "laptop pribadi"],
            "onboarding, mutasi dan offboarding": ["onboarding", "mutasi", "offboarding", "resign", "keluar perusahaan", "keluar dari perusahaan"],
        }
        for topic, aliases in groups.items():
            for alias in aliases:
                with self.subTest(alias=alias):
                    route = query_router.klasifikasi_query(f"Bagaimana aturan {alias}?")
                    self.assertEqual(route["topics"], [topic])
                    self.assertEqual(route["query_type"], "single_topic")

    def test_frasa_spesifik_tidak_membuat_topik_generik_palsu(self):
        route = query_router.klasifikasi_query("Apa aturan penggunaan perangkat pribadi saat remote work?")
        self.assertEqual(route["topics"], ["remote work dan BYOD"])
        route = query_router.klasifikasi_query("Keamanan laptop pribadi dan keamanan akun?")
        self.assertEqual(set(route["topics"]), {"keamanan akun", "remote work dan BYOD"})

    def test_multi_topik_domain_baru_dan_lama(self):
        for question, topics in [
            ("Jelaskan promosi dan pelatihan.", ["promosi", "pengembangan karyawan"]),
            ("Jelaskan remote work dan keamanan perangkat.", ["remote work dan BYOD", "keamanan akun"]),
        ]:
            route = query_router.klasifikasi_query(question)
            self.assertEqual(route["query_type"], "multi_topic")
            self.assertEqual(route["topics"], topics)
            self.assertEqual(len(route["subqueries"]), 2)

    def test_alias_baru_mencegah_rewriting_ke_topik_lama(self):
        history = [{"role": "user", "content": "Bagaimana reimbursement?"}]
        for question in ("Kalau gaji bagaimana?", "Bagaimana kartu perusahaan?", "Kalau laptop pribadi?", "Bagaimana resign?"):
            with self.subTest(question=question):
                self.assertFalse(query_rewriter.perlu_rewriting(question, history))

    def test_katalog_dinamis_mewakili_seluruh_sepuluhtopik(self):
        collection = MagicMock()
        files = [f"{index:02d}_Dokumen_{index}.pdf" for index in range(1, 11)]
        collection.get.return_value = {"metadatas": [{"source_file": name, "page_number": 1} for name in files]}
        with patch("query_router.cari_chunk") as retrieve:
            answer, sources = query_router.buat_overview(collection)
        self.assertIn("10 dokumen", answer)
        self.assertEqual({source["source_file"] for source in sources}, set(files))
        retrieve.assert_not_called()


if __name__ == "__main__":
    unittest.main()
