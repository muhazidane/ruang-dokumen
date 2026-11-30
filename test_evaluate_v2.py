"""Unit rubric/observer V2: tidak melakukan inference atau menulis runtime DB."""
import copy
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

import evaluate_v2 as evaluator


class EvaluationV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = evaluator.load_dataset()
        cls.facts = cls.data["facts"]

    def case(self, key):
        return copy.deepcopy(next(c for c in self.data["cases"] if c["id"] == key))

    def hits(self, case, answer):
        return evaluator.fact_hits(answer, case["required_facts"], self.facts)

    def evidence(self, text="Hak cuti tahunan 12 hari kerja.", key="01_SOP_Cuti_dan_Kehadiran.pdf|1|1"):
        row = {"id": key, "source_file": key.split("|")[0], "page_number": 1, "chunk_number": 1, "text": text}
        source = {k: row[k] for k in ("source_file", "page_number", "chunk_number")}
        source.update(evidence_id=key, excerpt=text)
        return row, source

    def test_dataset_55_kasus_seluruh_kategori_dan_gold_dari_pdf(self):
        self.assertEqual(len(self.data["cases"]), 55)
        self.assertEqual({c["category"] for c in self.data["cases"]}, evaluator.CATEGORIES)
        self.assertEqual(len(self.data["documents"]), 10)
        for fact in self.facts.values():
            self.assertTrue(all(s["excerpt"] in s["page_text"] for s in fact["support"]))

    def test_comparison_menerima_sintesis_tanpa_kalimat_literal_perbedaan(self):
        case = self.case("CP01")
        answer = ("Pengadaan mengatur proses pembelian barang/jasa dan persetujuan sampai PO. "
                  "Vendor adalah pihak pemasok barang atau jasa yang melalui verifikasi dan evaluasi.")
        hits = self.hits(case, answer)
        self.assertTrue(evaluator.score_comparison(case, answer, hits, hits))

    def test_comparison_satu_sisi_atau_refusal_tidak_lulus(self):
        case = self.case("CP01")
        answer = "Pengadaan adalah proses pembelian dan approval."
        self.assertFalse(evaluator.score_comparison(case, answer, self.hits(case, answer), {k: True for k in case["required_facts"]}))

    def test_comparison_klaim_tanpa_context_tidak_grounded(self):
        case = self.case("CP01")
        answer = "Pengadaan proses pembelian dan approval; vendor pemasok barang melalui verifikasi."
        self.assertFalse(evaluator.score_comparison(case, answer, self.hits(case, answer), {k: False for k in case["required_facts"]}))

    def test_exception_harus_punya_aturan_umum_dan_kondisi_tertulis_director(self):
        case = self.case("EX01")
        complete = "Normal minimal 10 hari kerja. Untuk darurat, alasan bisnis tertulis dan persetujuan Director."
        hits = self.hits(case, complete)
        self.assertTrue(all(evaluator.score_exception(case, hits, hits).values()))
        incomplete = self.hits(case, "Normal 10 hari kerja, bisa darurat dengan Director.")
        scored = evaluator.score_exception(case, incomplete, hits)
        self.assertTrue(scored["general"])
        self.assertFalse(scored["condition"])

    def test_exception_tidak_cukup_hanya_aturan_umum(self):
        case = self.case("EX01")
        hits = self.hits(case, "Minimal 10 hari kerja.")
        self.assertFalse(all(evaluator.score_exception(case, hits, hits).values()))

    def test_not_found_plain_tidak_correct_tetapi_tidak_helpful(self):
        self.assertEqual(evaluator.score_refusal("Tidak."), {"correct": True, "helpful": False, "unsupported_specifics": False})

    def test_not_found_menjelaskan_ketiadaan_informasi_itu_helpful(self):
        score = evaluator.score_refusal("Informasi tidak ditemukan dalam dokumen yang tersedia.")
        self.assertTrue(score["correct"])
        self.assertTrue(score["helpful"])

    def test_refusal_dengan_angka_karangan_tidak_lulus(self):
        self.assertFalse(evaluator.score_refusal("Informasi tidak tersedia, tetapi bonus biasanya 20 persen.")["correct"])

    def test_citation_kosong_gagal_availability_dan_correctness(self):
        case = self.case("CI01")
        row, _ = self.evidence()
        score = evaluator.score_citation(case, "12 hari kerja", [], [row], self.facts)
        self.assertFalse(score["available"])
        self.assertFalse(score["correct"])

    def test_citation_original_excerpt_dan_fakta_benar_lulus(self):
        case = self.case("CI01")
        row, source = self.evidence()
        score = evaluator.score_citation(case, "12 hari kerja", [source], [row], self.facts)
        self.assertTrue(score["correct"])

    def test_citation_id_di_luar_context_ditolak(self):
        case = self.case("CI01")
        row, source = self.evidence()
        source["evidence_id"] = "forged"
        self.assertFalse(evaluator.score_citation(case, "12 hari kerja", [source], [row], self.facts)["correct"])

    def test_citation_metadata_atau_excerpt_buatan_ditolak(self):
        case = self.case("CI01")
        row, source = self.evidence()
        for change in ({"page_number": 99}, {"excerpt": "Kutipan baru 12 hari kerja"}):
            self.assertFalse(evaluator.score_citation(case, "12 hari kerja", [{**source, **change}], [row], self.facts)["correct"])

    def test_citation_asli_tapi_angka_tidak_mendukung_tetap_gagal(self):
        case = self.case("CI01")
        row, source = self.evidence("Hak cuti tahunan dibahas pada halaman ini.")
        self.assertFalse(evaluator.score_citation(case, "12 hari kerja", [source], [row], self.facts)["correct"])

    def test_citation_satuan_hari_kerja_tidak_boleh_diganti_kalender(self):
        case = self.case("CI01")
        row, source = self.evidence("Hak cuti 12 hari kalender.")
        self.assertFalse(evaluator.score_citation(case, "12 hari kerja", [source], [row], self.facts)["correct"])

    def test_cross_document_context_dan_citation_keduanya_harus_lengkap(self):
        case = self.case("XD03")
        answer = "Bukti maksimal 5 hari kerja. Jangan reimbursement transaksi yang sama."
        row, source = self.evidence(answer, "08_Kebijakan_Corporate_Card_dan_Pengeluaran_Bisnis.pdf|1|1")
        trace = {"http_status": 200, "context_rows": [row], "queries": []}
        score = evaluator.score_case(case, {"answer": answer, "sources": [source]}, trace, self.facts, [])
        self.assertFalse(score["metrics"]["cross_document_source_coverage"])
        second, _ = self.evidence("Jangan reimbursement transaksi corporate card yang sama.", "02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf|1|1")
        trace["context_rows"].append(second)
        self.assertFalse(evaluator.score_case(case, {"answer": answer, "sources": [source]}, trace, self.facts, [])["metrics"]["cross_document_source_coverage"])
        second_source = {k: second[k] for k in ("source_file", "page_number", "chunk_number")}
        second_source.update(evidence_id=second["id"], excerpt=second["text"])
        self.assertTrue(evaluator.score_case(case, {"answer": answer, "sources": [source, second_source]}, trace, self.facts, [])["metrics"]["cross_document_source_coverage"])

    def test_topik_switch_tidak_dibolehkan_rewrite_ke_history(self):
        case = self.case("TS02")
        row, source = self.evidence("Review gaji April.", "07_Kebijakan_Kompensasi_dan_Promosi.pdf|1|1")
        trace = {"http_status": 200, "context_rows": [row], "query_context": {"rewriting_used": True, "standalone_query": "Apa aturan cuti?"}}
        result = evaluator.score_case(case, {"answer": "April", "sources": [source]}, trace, self.facts, [])
        self.assertFalse(result["metrics"]["topic_switch_correctness"])

    def test_summary_menggunakan_denominator_applicable(self):
        rows = [{"score": {"metrics": {"total_pass_rate": False, "citation_availability": False}}},
                {"score": {"metrics": {"total_pass_rate": True, "overview_correctness": True}}}]
        summary = evaluator.summarize(rows)
        self.assertEqual(summary["total_pass_rate"], {"passed": 1, "total": 2, "rate": 0.5})
        self.assertEqual(summary["citation_availability"]["total"], 1)

    def test_output_historis_ditolak_sebelum_buka_database(self):
        with patch("evaluate_v2.rag_chat.buka_collection") as opened, redirect_stdout(io.StringIO()):
            self.assertEqual(evaluator.main(["--output", str(evaluator.ROOT / "evaluation_result.json")]), 2)
        opened.assert_not_called()

    def test_observer_api_mempertahankan_question_history_dan_collection_readonly(self):
        case = self.case("FU03")
        collection = MagicMock()
        def original(question, readonly, debug=False, history=None):
            self.assertEqual(question, case["question"])
            self.assertEqual(history, case["history"])
            self.assertFalse(hasattr(readonly, "add"))
            self.assertFalse(hasattr(readonly, "delete"))
            return {"answer": "Jawaban fixture.", "sources": []}
        collection.count.return_value = 141
        with patch("api.jawab_pertanyaan", original):
            trace = evaluator.run_case(case, collection)
        self.assertEqual(trace["http_status"], 200)
        self.assertEqual(trace["response"]["answer"], "Jawaban fixture.")
        collection.add.assert_not_called()
        collection.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
