import contextlib
import copy
import io
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import MagicMock, patch

import evaluate_rag as evaluation
import rag_chat


def case(category="single_topic", **kwargs):
    return {"id": "uji", "category": category, "question": "Berapa cuti tahunan?",
            "expected_sources": ["A.pdf"], "expected_answer_terms": [["12", "dua belas"], "hari kerja"], **kwargs}


def observed(answer="12 hari kerja.", filenames=("A.pdf",), query=None, error=None):
    return {"answer": answer, "retrieved_sources": [
        {"rank": index + 1, "id": f"{name}|1|{index + 1}", "source_file": name,
         "page_number": 1, "chunk_number": index + 1, "distance": 0.1 * index}
        for index, name in enumerate(filenames)
    ], "answer_sources": [{"source_file": name, "page_number": 1} for name in dict.fromkeys(filenames)],
        "query_context": query or {"standalone_query": "Berapa cuti tahunan?", "rewriting_used": False},
        "routing": {"query_type": "single_topic"}, "error": error, "elapsed_seconds": 0.01}


class EvaluationTests(unittest.TestCase):
    def test_matching_tidak_peka_kapitalisasi_markdown_dan_punctuation(self):
        result = evaluation.match_terms("MAKSIMAL **30** hari (kalender)!", [["30", "tiga puluh"], "Hari Kalender"])
        self.assertTrue(result["passed"])
        self.assertEqual(result["missing"], [])

    def test_batas_kata_mencegah_12_cocok_dengan_112(self):
        self.assertFalse(evaluation.term_matches("112 hari kerja", "12"))
        self.assertFalse(evaluation.term_matches("300 hari kalender", "30"))
        self.assertFalse(evaluation.term_matches("bulanan", "bulan"))
        self.assertTrue(evaluation.match_terms("sekali sebulan", [["1", "satu", "sekali"], ["bulan", "sebulan"]])["passed"])

    def test_semua_kelompok_wajib_dan_alternatif_or(self):
        self.assertTrue(evaluation.match_terms("Dua belas hari kerja", [["12", "dua belas"], "hari kerja"])["passed"])
        result = evaluation.match_terms("12 hari kalender", ["12", "hari kerja"])
        self.assertFalse(result["passed"])
        self.assertEqual(result["missing"], ["hari kerja"])

    def test_matching_source_file_dan_page_opsional(self):
        source = {"source_file": "A.pdf", "page_number": 2}
        self.assertTrue(evaluation.source_matches("a.PDF", source))
        self.assertTrue(evaluation.source_matches({"source_file": "A.pdf", "page_number": 2}, source))
        self.assertFalse(evaluation.source_matches({"source_file": "A.pdf", "page_number": 1}, source))
        self.assertFalse(evaluation.match_sources([], [source]))
        self.assertFalse(evaluation.match_sources(["A.pdf"], []))

    def test_hit1_diagnostik_hit3_cukup_untuk_case_single(self):
        result = evaluation.score_case(case(), observed(filenames=("B.pdf", "A.pdf", "C.pdf")), ["A.pdf", "B.pdf", "C.pdf"])
        self.assertFalse(result["hit_at_1"])
        self.assertTrue(result["hit_at_3"])
        self.assertTrue(result["passed"])

    def test_multi_mewajibkan_semua_source_dalam_context_gabungan(self):
        multi = case("multi_topic", expected_sources=["A.pdf", "B.pdf"])
        data = observed(filenames=("A.pdf", "A.pdf", "C.pdf", "B.pdf"))
        data["routing"] = {"query_type": "multi_topic"}
        complete = evaluation.score_case(multi, data, ["A.pdf", "B.pdf", "C.pdf"])
        self.assertTrue(complete["passed"])
        data["retrieved_sources"] = data["retrieved_sources"][:3]
        missing = evaluation.score_case(multi, data, ["A.pdf", "B.pdf", "C.pdf"])
        self.assertTrue(missing["hit_at_3"])  # Satu sumber saja tidak cukup untuk multi.
        self.assertFalse(missing["checks"]["retrieval_sources"])
        self.assertFalse(missing["passed"])

    def test_not_found_tanpa_klaim_tambahan(self):
        self.assertTrue(evaluation.is_not_found(rag_chat.TIDAK_DITEMUKAN.upper()))
        self.assertFalse(evaluation.is_not_found(rag_chat.TIDAK_DITEMUKAN + " Bonusnya Rp5 juta."))
        self.assertFalse(evaluation.is_not_found(""))

    def test_not_found_dan_overview_tidak_masuk_denominator_hit(self):
        not_found = evaluation.score_case(case("not_found", expected_sources=[], expected_answer_terms=[], expected_not_found=True),
                                          observed(answer=rag_chat.TIDAK_DITEMUKAN), ["A.pdf"])
        overview_data = observed(answer="Cuti dan Kehadiran")
        overview_data["routing"] = {"query_type": "overview"}
        overview = evaluation.score_case(case("overview", expected_answer_terms=["Cuti dan Kehadiran"]), overview_data, ["A.pdf"])
        metrics = evaluation.calculate_metrics([not_found, overview])
        self.assertEqual(metrics["retrieval_hit_at_1"], {"passed": 0, "total": 0, "rate": None, "percentage": None})
        self.assertEqual(metrics["not_found_correctness"]["percentage"], 100.0)
        self.assertEqual(metrics["overview_correctness"]["percentage"], 100.0)

    def test_overview_mencakup_semua_file_aktif_dan_tidak_menambah_source_palsu(self):
        data = observed(answer="Cuti dan Kehadiran")
        data["routing"] = {"query_type": "overview"}
        overview = case("overview", expected_answer_terms=["Cuti dan Kehadiran"])
        result = evaluation.score_case(overview, data, ["A.pdf", "B.pdf"])
        self.assertFalse(result["checks"]["overview_active_sources"])
        data["answer_sources"].append({"source_file": "Palsu.pdf", "page_number": 1})
        self.assertFalse(evaluation.score_case(overview, data, ["A.pdf"])["passed"])

    def test_followup_memeriksa_rewriting_dan_topik_mandiri(self):
        followup = case("conversation_followup", expected_rewriting=True, expected_query_terms=["cuti"])
        result = evaluation.score_case(followup, observed(query={"standalone_query": "Berapa cuti tahunan?", "rewriting_used": True}), ["A.pdf"])
        self.assertTrue(result["passed"])
        wrong = observed(query={"standalone_query": "Berapa biaya perjalanan?", "rewriting_used": True})
        result = evaluation.score_case(followup, wrong, ["A.pdf"])
        self.assertFalse(result["passed"])
        self.assertIn("standalone_query_terms", result["failed_checks"])
        followup["expected_rewriting"] = False
        self.assertTrue(evaluation.score_case(followup, observed(), ["A.pdf"])["passed"])

    def test_metric_calculation_termasuk_kegagalan_pipeline(self):
        good = evaluation.score_case(case(), observed(), ["A.pdf"])
        failed = evaluation.score_case(case(id="gagal"), observed(answer=None, filenames=(), error="offline"), ["A.pdf"])
        metrics = evaluation.calculate_metrics([good, failed])
        self.assertEqual(metrics["retrieval_hit_at_3"]["passed"], 1)
        self.assertEqual(metrics["retrieval_hit_at_3"]["total"], 2)
        self.assertEqual(metrics["answer_correctness"]["rate"], 0.5)
        self.assertIsNone(metrics["multi_topic_correctness"]["rate"])

    def test_observer_mempertahankan_retrieval_saat_generation_gagal(self):
        retrieval = {"ids": [["A.pdf|1|1"]], "documents": [["Hak cuti 12 hari kerja."]],
                     "metadatas": [[{"source_file": "A.pdf", "page_number": 1, "chunk_number": 1}]], "distances": [[0.1]]}
        context = {"original_question": "Berapa cuti?", "standalone_query": "Berapa cuti?", "rewriting_used": False}
        collection = MagicMock()
        with patch("rag_chat.siapkan_query", return_value=context), patch("rag_chat.ambil_retrieval", return_value=retrieval) as retrieve, patch("rag_chat.tanya_qwen", side_effect=ValueError("done_reason=length")):
            data = evaluation.run_pipeline(case(), collection)
            retrieve.assert_called_once()
        self.assertIsNone(data["answer"])
        self.assertIn("done_reason=length", data["error"])
        self.assertEqual(data["retrieved_sources"][0]["source_file"], "A.pdf")
        self.assertTrue(evaluation.score_case(case(), data, ["A.pdf"])["hit_at_1"])
        collection.add.assert_not_called()
        collection.delete.assert_not_called()

    def test_collection_evaluator_tidak_memiliki_operasi_tulis(self):
        collection = evaluation.ReadOnlyCollection(MagicMock())
        for operation in ("add", "upsert", "delete", "update", "modify"):
            self.assertFalse(hasattr(collection, operation))

    def test_dataset_25_cases_dan_pembagian_kategori(self):
        cases = evaluation.load_cases(evaluation.ROOT / "evaluation_cases.json")
        self.assertEqual(len(cases), 25)
        self.assertEqual(Counter(row["category"] for row in cases), {
            "single_topic": 12, "multi_topic": 4, "not_found": 3, "overview": 2, "conversation_followup": 4,
        })

    def test_dataset_invalid_ditolak(self):
        for invalid in ([case(), case()], [case(expected_answer_terms=[[]])], [1],
                        [case(expected_sources=[])], [case(expected_sources=[{"source_file": "A.pdf", "page_number": 0}])]):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as temporary:
                path = Path(temporary) / "cases.json"
                path.write_text(json.dumps({"cases": invalid}), encoding="utf-8")
                with self.assertRaises(ValueError):
                    evaluation.load_cases(path)

    def test_main_menyimpan_failed_case_dan_tidak_menulis_database(self):
        collection = MagicMock()
        collection.get.return_value = {"ids": ["A.pdf|1|1"], "documents": ["Hak cuti."],
                                       "metadatas": [{"source_file": "A.pdf"}], "embeddings": [[0.1, 0.2]]}
        with tempfile.TemporaryDirectory() as temporary:
            dataset, output = Path(temporary) / "cases.json", Path(temporary) / "result.json"
            dataset.write_text(json.dumps({"cases": [case()]}), encoding="utf-8")
            log = io.StringIO()
            with patch("rag_chat.buka_collection", return_value=collection), patch("evaluate_rag.document_hashes", return_value={}), patch("evaluate_rag.run_pipeline", return_value=observed(answer="20 hari kerja.")), contextlib.redirect_stdout(log):
                status = evaluation.main(["--cases", str(dataset), "--output", str(output)])
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(status, 1)
            self.assertEqual((report["total_cases"], report["passed"], report["failed"]), (1, 0, 1))
            self.assertTrue(report["knowledge_base_unchanged"])
            self.assertEqual(report["cases"][0]["answer"], "20 hari kerja.")
            self.assertIn("FAILED uji", log.getvalue())
        for method in (collection.add, collection.upsert, collection.delete, collection.update):
            method.assert_not_called()


if __name__ == "__main__":
    unittest.main()
