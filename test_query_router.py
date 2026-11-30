import contextlib
import io
import unittest
from unittest.mock import MagicMock, patch

import query_router
import rag_chat
from knowledge_catalog import label_dokumen


# Hanya fixture pengujian; produksi membaca daftar aktual dari ChromaDB.
CATALOG_FILES = [
    "01_SOP_Cuti_dan_Kehadiran.pdf",
    "02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf",
    "03_SOP_Keamanan_Akses_dan_Perangkat.pdf",
    "04_SOP_Kinerja_dan_Pengembangan.pdf",
    "05_SOP_Komunikasi_dan_Etika_Kerja.pdf",
]


def make_result(ids, filename="uji.pdf"):
    return {
        "ids": [ids],
        "documents": [[f"Teks {record_id}" for record_id in ids]],
        "metadatas": [[
            {"source_file": filename, "page_number": 1, "chunk_number": index + 1}
            for index, _ in enumerate(ids)
        ]],
        "distances": [[0.1 * (index + 1) for index, _ in enumerate(ids)]],
    }


class RouterTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empat_pertanyaan_utama(self):
        cases = [
            ("Berapa hari cuti tahunan?", "single_topic", ["cuti"]),
            ("Bagaimana dengan reimbursement dan cuti?", "multi_topic", ["reimbursement", "cuti"]),
            ("Topik apa saja yang bisa saya tanyakan?", "overview", []),
            ("Jelaskan keamanan akun dan perjalanan dinas.", "multi_topic", ["keamanan akun", "perjalanan dinas"]),
        ]
        for question, query_type, topics in cases:
            with self.subTest(question=question):
                route = query_router.klasifikasi_query(question)
                self.assertEqual(route["query_type"], query_type)
                self.assertEqual(route["topics"], topics)

    def test_variasi_overview_dan_single_topic(self):
        for question in ("Dokumen ini membahas apa saja?", "Knowledge base ini berisi informasi tentang apa?"):
            self.assertEqual(query_router.klasifikasi_query(question)["query_type"], "overview")
        for question in ("Bagaimana tata cara reimbursement?", "Apa saja syarat cuti?", "Dokumen cuti membahas apa saja?", "Berapa bonus Lebaran?"):
            self.assertEqual(query_router.klasifikasi_query(question)["query_type"], "single_topic")
        self.assertEqual(query_router.klasifikasi_query("Jelaskan WFH dan perjalanan dinas.")["topics"], ["WFH", "perjalanan dinas"])
        self.assertEqual(query_router.klasifikasi_query("Bagaimana work from home?")["topics"], ["WFH"])
        self.assertEqual(query_router.klasifikasi_query("akun dan kata sandi")["query_type"], "single_topic")
        self.assertEqual(query_router.klasifikasi_query("cuticle")["topics"], [])

    def test_pertanyaan_kosong(self):
        with self.assertRaises(ValueError):
            query_router.klasifikasi_query("  ")

    def test_single_topic_memakai_query_asli_dan_hasil_lama(self):
        question = "Berapa hari cuti tahunan?"
        route = query_router.klasifikasi_query(question)
        result = make_result(["1", "2", "3"])
        collection = MagicMock()
        with patch("query_router.cari_chunk", return_value=result) as retrieve:
            self.assertIs(query_router.ambil_retrieval(collection, route), result)
            retrieve.assert_called_once_with(collection, question)

    def test_multi_topic_mengambil_setiap_topik_dan_deduplikasi(self):
        route = query_router.klasifikasi_query("reimbursement dan cuti")
        results = [make_result(["r1", "sama", "r2"]), make_result(["c1", "sama", "c2"])]
        with patch("query_router.cari_chunk", side_effect=results) as retrieve:
            merged = query_router.ambil_retrieval(MagicMock(), route)
        self.assertEqual(retrieve.call_count, 2)
        self.assertEqual(merged["ids"][0], ["r1", "c1", "sama", "r2", "c2"])
        for values in merged.values():
            self.assertEqual(len(values[0]), 5)

    def test_context_dibatasi_tanpa_menghabiskan_slot_topik_pertama(self):
        route = query_router.klasifikasi_query("cuti, reimbursement, dan keamanan akun")
        results = [make_result([f"{topic}-{rank}" for rank in range(3)]) for topic in range(3)]
        with patch("query_router.cari_chunk", side_effect=results):
            merged = query_router.ambil_retrieval(MagicMock(), route)
        self.assertEqual(len(merged["ids"][0]), query_router.MAX_CONTEXT_CHUNKS)
        self.assertEqual(merged["ids"][0][:3], ["0-0", "1-0", "2-0"])

    def test_overview_lima_kategori_tanpa_embedding_atau_generation(self):
        collection = MagicMock()
        collection.get.return_value = {"metadatas": [
            {"source_file": filename, "page_number": page, "chunk_number": 1}
            for filename in CATALOG_FILES for page in (3, 1)
        ]}
        output = io.StringIO()
        with patch("query_router.cari_chunk") as retrieve, patch("rag_chat.tanya_qwen") as generate, contextlib.redirect_stdout(output):
            result = rag_chat.jawab_pertanyaan("Topik apa saja yang bisa saya tanyakan?", collection, debug=True)
        self.assertEqual(result["routing"]["query_type"], "overview")
        self.assertEqual(len(result["sources"]), 5)
        for filename in CATALOG_FILES:
            self.assertIn(label_dokumen(filename), result["answer"])
        self.assertTrue(all(source["page_number"] == 1 for source in result["sources"]))
        retrieve.assert_not_called()
        generate.assert_not_called()
        collection.query.assert_not_called()
        collection.get.assert_called_once_with(include=["metadatas"])
        for text in ("query_type: overview", "subqueries:", "retrieval: knowledge_catalog"):
            self.assertIn(text, output.getvalue())

    def test_katalog_tidak_membuat_sumber_palsu(self):
        collection = MagicMock()
        collection.get.return_value = {"metadatas": []}
        answer, sources = query_router.buat_overview(collection)
        self.assertIn("Belum ada dokumen", answer)
        self.assertEqual(sources, [])

    def test_rag_multi_topic_memasukkan_semua_teks_ke_generation(self):
        question = "Bagaimana reimbursement dan cuti?"
        results = [make_result(["r1", "r2", "r3"]), make_result(["c1", "c2", "c3"])]
        with patch("query_router.cari_chunk", side_effect=results), patch("rag_chat.tanya_qwen", return_value="Dua topik.") as generate, patch("rag_chat.minta_generation", return_value='{"verdict":"pass"}'):
            result = rag_chat.jawab_pertanyaan(question, MagicMock())
        prompt, context = generate.call_args.args
        self.assertTrue(prompt.startswith(question))
        self.assertIn("secara terpisah", prompt)
        for record_id in result["chunk_ids"]:
            self.assertIn(f"Teks {record_id}", context)
        self.assertEqual(len(result["chunk_ids"]), 6)
        self.assertEqual(result["answer"], "Dua topik.")


if __name__ == "__main__":
    unittest.main()
