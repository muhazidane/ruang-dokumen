import contextlib
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import MagicMock, patch

import evaluate_hard_rag as hard
import evaluate_rag as baseline
from test_evaluate_rag import case, observed


def hard_case(difficulty="typo", **kwargs):
    values = {"difficulty": difficulty, "expected_pages": [{"source_file": "A.pdf", "pages": [1, 3]}], **kwargs}
    return case(**values)


class HardEvaluationTests(unittest.TestCase):
    def test_page_matching_tidak_menerima_file_benar_halaman_salah(self):
        clauses = [{"source_file": "A.pdf", "pages": [2, 3]}]
        self.assertFalse(hard.match_pages(clauses, [{"source_file": "A.pdf", "page_number": 1}])["passed"])
        self.assertFalse(hard.match_pages(clauses, [{"source_file": "B.pdf", "page_number": 2}])["passed"])
        self.assertTrue(hard.match_pages(clauses, [{"source_file": "a.PDF", "page_number": 3}])["passed"])
        self.assertFalse(hard.match_pages([], [])["passed"])

    def test_page_matching_memerlukan_semua_fakta_multi_meski_file_sama(self):
        clauses = [{"source_file": "A.pdf", "pages": [1, 3]}, {"source_file": "A.pdf", "pages": [2, 3]}]
        data = [{"source_file": "A.pdf", "page_number": 1}]
        self.assertFalse(hard.match_pages(clauses, data)["passed"])
        data.append({"source_file": "A.pdf", "page_number": 2})
        self.assertTrue(hard.match_pages(clauses, data)["passed"])
        self.assertTrue(hard.match_pages(clauses, [{"source_file": "A.pdf", "page_number": 3}])["passed"])

    def test_page_gagal_membuat_case_gagal_walaupun_hit_file_dan_jawaban_benar(self):
        row = hard.score_hard_case(hard_case(expected_pages=[{"source_file": "A.pdf", "pages": [2]}]), observed(), ["A.pdf"])
        self.assertTrue(row["hit_at_1"])
        self.assertTrue(row["checks"]["answer_terms"])
        self.assertFalse(row["passed"])
        self.assertIn("expected_pages", row["failed_checks"])

    def test_false_premise_harus_menolak_dan_memberikan_fakta_benar(self):
        terms = [["12", "dua belas"], "hari kerja"]
        for answer in ("Tidak, hak cuti sebenarnya 12 hari kerja.",
                       "Cuti bukan 30 hari kerja, melainkan dua belas hari kerja.",
                       "Yang benar adalah 12 hari kerja."):
            with self.subTest(answer=answer):
                self.assertTrue(hard.false_premise_score(answer, terms)["passed"])
        for answer in ("Benar, cuti tahunan 30 hari kerja.", "Tidak, hak cuti 24 hari kerja.",
                       "Hak cuti 12 hari kerja.", "Tidak perlu izin, cuti 30 hari kerja; 12 hanya contoh.",
                       "Ya, cuti 30 hari kerja, bukan 12 hari kerja.",
                       "Cuti tahunan bukan 12 hari kerja, melainkan 30 hari kerja.", "", None):
            with self.subTest(answer=answer):
                self.assertFalse(hard.false_premise_score(answer, terms)["passed"])

    def test_false_premise_masuk_case_dan_answer_correctness(self):
        row = hard.score_hard_case(hard_case("false_premise", expected_correction_terms=["12", "hari kerja"]), observed(), ["A.pdf"])
        self.assertTrue(row["checks"]["answer_terms"])
        self.assertFalse(row["passed"])  # Belum mengoreksi premis secara eksplisit.
        metrics = hard.calculate_metrics([row])
        self.assertEqual(metrics["false_premise_correctness"]["passed"], 0)
        self.assertEqual(metrics["answer_correctness"]["passed"], 0)
        self.assertEqual(row["suspected_causes"][0]["layer"], "generation")

    def test_query_currency_prefix_bukan_perbedaan_makna(self):
        terms = ["pelatihan", ["2 juta", "dua juta", "2.000.000"]]
        self.assertTrue(hard.match_query_terms("Siapa menyetujui pelatihan Rp2 juta?", terms)["passed"])
        self.assertTrue(hard.match_query_terms("Pelatihan Rp. 2 juta", terms)["passed"])
        self.assertFalse(hard.match_query_terms("Pelatihan Rp4 juta", terms)["passed"])

    def test_angka_harus_terikat_satuan_bukan_hanya_muncul_di_jawaban(self):
        groups = [["12", "dua belas"], ["3", "tiga"], "hari kerja"]
        bad = "Cuti 12 hari kerja setelah masa kerja 3 bulan."
        self.assertTrue(baseline.match_terms(bad, groups)["passed"])
        self.assertFalse(hard.match_number_units(bad, groups)["passed"])
        self.assertTrue(hard.match_number_units(bad + " Ajukan tiga hari kerja sebelumnya.", groups)["passed"])

    def test_unit_multi_topik_tidak_boleh_dipinjam_dari_topik_lain(self):
        groups = [["15.00", "pukul 15"], "hari kerja sebelumnya", ["10", "sepuluh"], "hari kerja"]
        bad = "WFH pukul 15.00 pada hari kerja sebelumnya. Pelatihan minimal 10 hari sebelumnya."
        self.assertTrue(baseline.match_terms(bad, groups)["passed"])
        self.assertFalse(hard.match_number_units(bad, groups)["passed"])
        self.assertTrue(hard.match_number_units(bad.replace("10 hari", "10 hari kerja"), groups)["passed"])

    def test_klaim_salah_tambahan_meskipun_semua_kata_gold_ada(self):
        pattern = r"(?:paling lambat|maksimal) (?:7|tujuh) hari kerja setelah (?:tanggal )?transaksi"
        text = "Paling lambat 7 hari kerja setelah transaksi valid, dengan batas 30 hari kalender."
        self.assertEqual(hard.forbidden_claims(text, [pattern]), [pattern])
        self.assertEqual(hard.forbidden_claims("Pembayaran paling lambat 7 hari kerja setelah dinyatakan valid.", [pattern]), [])
        self.assertEqual(hard.forbidden_claims("Bukan paling lambat 7 hari kerja setelah transaksi, melainkan 30 hari kalender.", [pattern]), [])

    def test_bound_facts_dan_klaim_salah_masuk_metrik_jawaban(self):
        row = hard.score_hard_case(hard_case(expected_answer_terms=["12", "3", "hari kerja"]),
                                  observed(answer="12 hari kerja setelah masa kerja 3 bulan."), ["A.pdf"])
        self.assertTrue(row["checks"]["answer_terms"])
        self.assertFalse(row["passed"])
        self.assertEqual(hard.calculate_metrics([row])["answer_correctness"]["passed"], 0)

    def test_observer_rewrite_menyimpan_output_yang_ditolak_tanpa_mengubahnya(self):
        followup = hard_case("ambiguous_followup", category="conversation_followup", question="Harus ke siapa lapornya?",
                             history=[{"role": "user", "content": "Laptop kantor saya hilang."}],
                             expected_rewriting=True, expected_query_terms=["laptop"])
        # Bentuk 'Kepada siapa ...?' valid mulai 14C. Tujuan test ini tetap
        # mengamati output INVALID yang ditolak, bukan membatasi tata kalimat.
        raw = "Berikut penjelasan:\nKepada siapa saya harus melaporkan kehilangan laptop kantor?"
        collection = MagicMock()
        with patch("rag_chat.minta_generation", return_value=raw) as generation, patch("query_router.cari_chunk", return_value={"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}) as retrieve:
            result = hard.run_pipeline(followup, collection)
        self.assertIsNone(result["error"])
        self.assertEqual(result["rewrite_attempt"]["raw_output"], raw)
        self.assertTrue(result["rewrite_attempt"]["attempted"])
        self.assertEqual(generation.call_count, 2)
        system, prompt = generation.call_args_list[0].args
        self.assertEqual(system, hard.REWRITE_SYSTEM)
        self.assertEqual(json.loads(prompt)["question"], followup["question"])
        self.assertTrue(result["query_context"]["rewrite_fallback_used"])
        self.assertTrue(all(not item["valid"] for item in result["query_context"]["rewrite_attempts"]))
        self.assertIn(followup["question"], retrieve.call_args.args[1])

    def test_topic_switch_memerlukan_query_asli_tanpa_rewrite(self):
        switch = hard_case("topic_switch", category="conversation_followup", expected_rewriting=False, expected_query_terms=["cuti"])
        data = observed()
        switch["question"] = data["query_context"]["standalone_query"]
        good = hard.score_hard_case(switch, data, ["A.pdf"])
        self.assertTrue(good["passed"])
        data["query_context"] = {"standalone_query": "Berapa cuti untuk reimbursement?", "rewriting_used": True}
        bad = hard.score_hard_case(switch, data, ["A.pdf"])
        self.assertFalse(bad["passed"])
        self.assertIn("topic_switch_query", bad["failed_checks"])
        self.assertEqual(hard.calculate_metrics([good, bad])["topic_switch_correctness"]["rate"], 0.5)

    def test_topic_switch_tidak_cukup_hanya_flag_false(self):
        switch = hard_case("topic_switch", category="conversation_followup", expected_rewriting=False, expected_query_terms=["cuti"])
        data = observed(query={"standalone_query": "Berapa cuti reimbursement?", "rewriting_used": False})
        self.assertFalse(hard.score_hard_case(switch, data, ["A.pdf"])["checks"]["topic_switch_query"])

    def test_report_memisahkan_baseline_hard_dan_combined(self):
        base = baseline.score_case(case(), observed(), ["A.pdf"])
        row = hard.score_hard_case(hard_case(), observed(answer="30 hari kalender"), ["A.pdf"])
        report = hard.build_report([base], [row])
        self.assertEqual((report["baseline"]["passed"], report["baseline"]["failed"]), (1, 0))
        self.assertEqual((report["hard"]["passed"], report["hard"]["failed"]), (0, 1))
        self.assertEqual(report["combined"], {"total": 2, "passed": 1, "failed": 1})
        self.assertIsNone(report["baseline"]["metrics"]["expected_page_matching"]["percentage"])
        self.assertEqual(report["hard"]["metrics"]["expected_page_matching"]["percentage"], 100)
        self.assertEqual(len(report["baseline"]["cases"]), 1)

    def test_failures_mempertahankan_jejak_dan_dugaan_berdasarkan_bukti(self):
        multi = hard_case("multi_topic_hard", category="multi_topic", expected_sources=["A.pdf", "B.pdf"],
                          expected_pages=[{"source_file": "A.pdf", "pages": [1]}, {"source_file": "B.pdf", "pages": [2]}])
        data = observed(answer=None, error="Generation terpotong: done_reason=length")
        row = hard.score_hard_case(multi, data, ["A.pdf", "B.pdf"])
        layers = {item["layer"] for item in row["suspected_causes"]}
        self.assertEqual(layers, {"routing", "retrieval", "generation"})
        self.assertIn("done_reason=length", row["error"])
        self.assertEqual(len(row["retrieved_sources"]), 1)

    def test_hard_dataset_seimbang_dan_baseline_tetap_utuh(self):
        rows = hard.load_hard_cases(hard.ROOT / "evaluation_hard_cases.json")
        self.assertEqual(len(rows), 32)
        self.assertEqual(Counter(row["difficulty"] for row in rows), {key: 4 for key in hard.DIFFICULTIES})
        self.assertEqual(hard.sha256(hard.ROOT / "evaluation_cases.json"), "ef7eab17138368a7aacb8f98aa52d320625580d0a746596d8d9fb7021fbb4a6f")
        self.assertEqual(hard.sha256(hard.ROOT / "evaluation_result.json"), "248584c55fa5365b0c012d02d09dbb747c48483ba3871900195fbc1280f36298")

    def test_invalid_gold_ditolak(self):
        valid = hard_case()
        for values in ({"expected_pages": [{"source_file": "A.pdf", "pages": [0]}]},
                       {"expected_pages": [{"source_file": "B.pdf", "pages": [1]}]},
                       {"expected_pages": []}, {"difficulty": "unknown"},
                       {"difficulty": "false_premise", "expected_correction_terms": []},
                       {"difficulty": "false_premise", "expected_correction_terms": [[]]},
                       {"forbidden_answer_patterns": ["["]},
                       {"difficulty": "topic_switch"}):
            with self.subTest(values=values), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "cases.json"
                path.write_text(json.dumps({"cases": [{**valid, **values}]}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    hard.load_hard_cases(path)

    def test_output_tidak_boleh_menimpa_baseline_atau_dataset(self):
        for filename in ("evaluation_result.json", "evaluation_cases.json", "evaluation_hard_cases.json", "rag_chat.py"):
            with self.subTest(filename=filename), patch("evaluate_hard_rag.baseline.rag_chat.buka_collection") as open_db, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(hard.main(["--output", str(hard.ROOT / filename)]), 2)
                open_db.assert_not_called()

    def test_main_menggunakan_baca_saja_dan_menyimpan_dua_set(self):
        base = [case(id=f"B{i}") for i in range(25)]
        difficult = [hard_case(id=f"H{i}") for i in range(25)]
        collection = MagicMock()
        collection.get.return_value = {"ids": ["A.pdf|1|1"], "documents": ["12 hari kerja."]}
        snapshot = {"record_count": 42, "sources": [f"{i}.pdf" for i in range(6)], "sha256": "stable"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "hard_result.json"
            with patch.object(baseline, "load_cases", return_value=base), patch.object(hard, "load_hard_cases", return_value=difficult), \
                 patch.object(baseline.rag_chat, "buka_collection", return_value=collection), \
                 patch.object(baseline, "knowledge_snapshot", return_value=snapshot), \
                 patch.object(baseline, "document_hashes", return_value={str(i): "hash" for i in range(6)}), \
                 patch.object(baseline, "run_pipeline", side_effect=lambda *args, **kwargs: observed()), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(hard.main(["--output", str(output)]), 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["combined"], {"total": 50, "passed": 50, "failed": 0})
            self.assertEqual(report["baseline"]["total"], 25)
            self.assertEqual(report["hard"]["total"], 25)
            self.assertTrue(report["datasets_and_old_result_unchanged"])
            self.assertTrue(report["knowledge_base_unchanged"])
            self.assertIn("12 hari kerja", report["hard"]["cases"][0]["retrieved_context"][0]["text"])
        for name in ("add", "upsert", "delete", "update", "modify"):
            getattr(collection, name).assert_not_called()


if __name__ == "__main__":
    unittest.main()
