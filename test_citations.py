import contextlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from fastapi.testclient import TestClient

import api
import evidence_selector as evidence
import evaluate_citations
import rag_chat
from test_robustness_14c import collection_with, primary, record


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.leave = record("Cuti.pdf", text="Hak cuti tahunan adalah 14 hari kerja. Ajukan minimal 4 hari kerja sebelumnya.")
        self.claim = record("Klaim.pdf", text="Reimbursement harus diajukan maksimal 20 hari kalender setelah transaksi.")
        self.intro = record("Pengantar.pdf", text="Dokumen ini memperkenalkan perusahaan dan kontak kantor.")
        self.context = primary(self.leave, self.claim, self.intro)
        self.answer = "Hak cuti tahunan 14 hari kerja. Reimbursement maksimal 20 hari kalender setelah transaksi."
        self.groups = [{"topic": "cuti", "chunk_ids": [self.leave["id"]]},
                       {"topic": "reimbursement", "chunk_ids": [self.claim["id"]]}]

    def select(self, raw, primary_ids=None, answer=None, groups=None, context=None, debug=False):
        generate = MagicMock(return_value=raw)
        sources, trace = evidence.pilih_evidence("Jelaskan cuti dan reimbursement.", answer or self.answer,
            context or self.context, primary_ids if primary_ids is not None else self.context["ids"][0],
            generate, groups=groups, debug=debug)
        return sources, trace, generate

    def test_selected_source_berasal_dari_final_context_termasuk_neighbor(self):
        sources, trace, generate = self.select(json.dumps({"evidence_ids": [self.claim["id"]]}),
                                               primary_ids=[self.leave["id"]])
        self.assertEqual([source["evidence_id"] for source in sources], [self.claim["id"]])
        self.assertFalse(trace["fallback_used"])
        payload = json.loads(generate.call_args.args[1])
        self.assertEqual({row["id"] for row in payload["candidate_chunks"]}, set(self.context["ids"][0]))
        self.assertEqual(payload["final_answer"], self.answer)
        self.assertNotIn("excerpt", payload["candidate_chunks"][0])

    def test_id_di_luar_context_ditolak_dan_fallback_hanya_primary(self):
        sources, trace, _ = self.select('{"evidence_ids":["file_palsu.pdf|1|1"]}',
                                         primary_ids=[self.leave["id"], self.intro["id"]])
        self.assertTrue(trace["fallback_used"])
        self.assertEqual([source["evidence_id"] for source in sources], [self.leave["id"]])
        with self.assertRaises(ValueError):
            evidence.validasi_ids('{"evidence_ids":["luar"]}', evidence.candidate_chunks(self.context))

    def test_duplicate_id_dihapus_tetapi_chunk_berbeda_tetap_boleh(self):
        another = record("Cuti.pdf", chunk=2, text="Cuti darurat memerlukan pemberitahuan atasan langsung.")
        context = primary(self.leave, another)
        raw = json.dumps({"evidence_ids": [self.leave["id"], self.leave["id"], another["id"]]})
        sources, _, _ = self.select(raw, context=context,
            answer="Hak cuti tahunan 14 hari kerja. Cuti darurat memerlukan pemberitahuan atasan langsung.")
        self.assertEqual(len(sources), 2)
        self.assertEqual([source["chunk_number"] for source in sources], [1, 2])

    def test_excerpt_substring_asli_dan_menyertakan_fakta_di_akhir_chunk(self):
        text = "Pengantar umum. " * 24 + "\nHak cuti tahunan adalah 14 hari kerja. Ajukan minimal 4 hari kerja sebelumnya."
        excerpt = evidence.buat_excerpt(text, "Hak cuti tahunan 14 hari kerja.")
        self.assertIn(excerpt, text)
        self.assertLessEqual(len(excerpt), 350)
        self.assertIn("14 hari kerja", excerpt)
        self.assertNotIn("…", excerpt)

    def test_not_found_tidak_memanggil_selector_dan_sources_kosong(self):
        sources, trace, generate = self.select("tidak akan dipakai", answer=evidence.NOT_FOUND)
        self.assertEqual(sources, [])
        self.assertEqual(trace["selected_ids"], [])
        generate.assert_not_called()

    def test_multi_topik_mewakili_keduanya_dan_melengkapi_topik_terlewat(self):
        sources, _, _ = self.select(json.dumps({"evidence_ids": [self.leave["id"]]}), groups=self.groups)
        self.assertEqual({source["source_file"] for source in sources}, {"Cuti.pdf", "Klaim.pdf"})
        for source in sources:
            original = next(row for row in (self.leave, self.claim) if row["id"] == source["evidence_id"])
            self.assertIn(source["excerpt"], original["text"])

    def test_batas_evidence_tidak_menenggelamkan_topik_kedua(self):
        leaves = [record("Cuti.pdf", chunk=i, text=self.leave["text"]) for i in range(1, 7)]
        context = primary(*leaves, self.claim)
        groups = [{"topic": "cuti", "chunk_ids": [row["id"] for row in leaves]}, self.groups[1]]
        sources, _, _ = self.select(json.dumps({"evidence_ids": [row["id"] for row in leaves]}),
            context=context, primary_ids=context["ids"][0], groups=groups)
        self.assertLessEqual(len(sources), evidence.MAX_EVIDENCE)
        self.assertEqual({source["source_file"] for source in sources}, {"Cuti.pdf", "Klaim.pdf"})

    def test_invalid_output_fallback_dengan_coverage_multi_topic(self):
        for raw in ("invalid JSON", "[]", '{"evidence_ids":"id"}', '{"evidence_ids":[3]}',
                    '{"evidence_ids":[],"excerpt":"kutipan palsu"}', None):
            with self.subTest(raw=raw):
                sources, trace, generate = self.select(raw, groups=self.groups)
                self.assertTrue(trace["fallback_used"])
                self.assertEqual(len(sources), 2)
                generate.assert_called_once()

    def test_selector_koneksi_atau_length_gagal_chat_tetap_memiliki_fallback(self):
        for error in (URLError("offline"), TimeoutError(), ValueError("done_reason=length")):
            with self.subTest(error=error):
                sources, trace = evidence.pilih_evidence("Berapa cuti?", self.answer, self.context,
                    self.context["ids"][0], MagicMock(side_effect=error), groups=self.groups)
                self.assertTrue(trace["fallback_used"])
                self.assertEqual(len(sources), 2)

    def test_chunk_tanpa_fakta_dan_angka_dengan_satuan_berbeda_bukan_fallback(self):
        wrong = record(text="Hak cuti tahunan diberikan setelah 14 bulan bekerja.")
        context = primary(self.intro, wrong)
        sources, trace, _ = self.select("invalid", context=context, primary_ids=context["ids"][0],
                                        answer="Hak cuti tahunan 14 hari kerja.")
        self.assertTrue(trace["fallback_used"])
        self.assertEqual(sources, [])

    def test_selector_tidak_menemukan_bukti_tidak_dipaksa_memilih(self):
        sources, trace, _ = self.select('{"evidence_ids":[]}')
        self.assertEqual(sources, [])
        self.assertFalse(trace["fallback_used"])

    def test_debug_menampilkan_id_dan_fallback_tanpa_raw_reasoning(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.select("REASONING RAHASIA", debug=True)
        for label in ("final answer:", "candidate context chunk IDs:", "selected evidence IDs:", "fallback evidence:"):
            self.assertIn(label, output.getvalue())
        self.assertNotIn("REASONING RAHASIA", output.getvalue())


class CitationPipelineTests(unittest.TestCase):
    def test_selector_menerima_final_revision_dan_tidak_melakukan_retrieval_baru(self):
        row = record(text="Hak cuti tahunan 14 hari kerja. Pengajuan minimal 4 hari kerja sebelumnya.")
        revision = "Hak cuti tahunan 14 hari kerja. Ajukan minimal 4 hari kerja sebelumnya."
        with patch("query_router.cari_chunk", return_value=primary(row)) as retrieve, \
             patch("rag_chat.tanya_qwen", return_value="Draft belum lengkap."), \
             patch("rag_chat.periksa_jawaban", return_value={"final_answer": revision}), \
             patch("rag_chat.minta_evidence", return_value=json.dumps({"evidence_ids": [row["id"]]})) as selector:
            result = rag_chat.jawab_pertanyaan("Berapa cuti tahunan?", collection_with())
        retrieve.assert_called_once()
        payload = json.loads(selector.call_args.args[1])
        self.assertEqual(payload["final_answer"], revision)
        self.assertEqual(result["answer"], revision)
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result["sources"][0]["chunk_number"], 1)

    def test_transport_selector_json_model_budget_dan_reset(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b'{"done":true,"done_reason":"stop","response":"{\\"evidence_ids\\":[]}"}'
        with patch("rag_chat.urlopen", return_value=response) as http:
            rag_chat.minta_evidence("System selector.", "Data.")
        payload = json.loads(http.call_args.args[0].data)
        self.assertEqual(payload["format"], "json")
        self.assertEqual(payload["options"], {"temperature": 0, "num_predict": evidence.SELECTOR_BUDGET})
        self.assertEqual(payload["model"], "qwen3:4b-instruct")
        self.assertEqual(rag_chat.GENERATION_PHASE.get(), "generation")
        self.assertEqual(rag_chat.GENERATION_BUDGET.get(), 256)

    def test_api_memiliki_file_page_chunk_excerpt_dan_id(self):
        row = record(text="Hak cuti tahunan adalah 14 hari kerja.")
        with TestClient(api.app) as client, patch("api.buka_collection", return_value=collection_with()) as opened, \
             patch("query_router.cari_chunk", return_value=primary(row)), \
             patch("rag_chat.tanya_qwen", return_value="Hak cuti tahunan 14 hari kerja."), \
             patch("rag_chat.minta_evidence", return_value=json.dumps({"evidence_ids": [row["id"]]})):
            opened.return_value.count.return_value = 1
            response = client.post("/chat", json={"question": "Berapa cuti tahunan?"})
        self.assertEqual(response.status_code, 200)
        source = response.json()["sources"][0]
        self.assertEqual(source, {**row["metadata"], "excerpt": row["text"], "evidence_id": row["id"]})


class CitationEvaluationTests(unittest.TestCase):
    def test_old_foundation_datasets_verifier_and_results_remain_frozen(self):
        # 16A memperluas alias router untuk V2, bukan mengubah evaluator V1.
        # Hash semua komponen lain, dataset dan hasil historis tetap diperiksa.
        # 16C mengubah chunker/metadata ingestion; quality engine tetap sama.
        allowed = {"query_router.py", "chunker.py", "document_ingestion.py", "embedder.py", "vector_store.py", "rag_chat.py"}
        from test_twohop_expansion import assert_authorized_context_delta
        assert_authorized_context_delta(self, {k: v for k, v in evaluate_citations.protected_hashes().items() if k not in allowed},
                         {k: v for k, v in evaluate_citations.PROTECTED_SHA256.items() if k not in allowed})

    def test_old_outputs_cannot_be_overwritten(self):
        for name in evaluate_citations.PROTECTED_SHA256:
            with self.subTest(name=name), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluate_citations.main(["--output", str(evaluate_citations.ROOT / name)]), 2)

    def test_citation_score_rejects_forged_excerpt_and_metadata(self):
        case = evaluate_citations.CASES[0]
        row = {"id": "id", "source_file": evaluate_citations.CUTI, "page_number": 1, "chunk_number": 2,
               "text": "Hak cuti tahunan 12 hari kerja."}
        response = {"answer": "Hak cuti tahunan 12 hari kerja.", "sources": [
            {"source_file": row["source_file"], "page_number": 1, "chunk_number": 2,
             "evidence_id": "id", "excerpt": row["text"]}]}
        self.assertTrue(evaluate_citations.score_citation(case, response, [row])["passed"])
        response["sources"][0]["excerpt"] = "Kutipan buatan: 12 hari kerja."
        self.assertFalse(evaluate_citations.score_citation(case, response, [row])["passed"])


if __name__ == "__main__":
    unittest.main()
