import contextlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch

import query_rewriter
import rag_chat
from test_query_router import make_result


class QueryRewriterTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("rag_chat.minta_evidence", return_value='{"evidence_ids":[]}')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.history = [
            {"role": "user", "content": "Bagaimana cara reimbursement?"},
            {"role": "assistant", "content": "Ajukan klaim lewat portal finance."},
        ]

    def test_follow_up_dan_pergantian_topik(self):
        for question in ("Kalau batas waktunya?", "Siapa yang menyetujuinya?",
                         "Kalau yang internasional bagaimana?", "Bagaimana dengan yang tadi?",
                         "Berapa hari sebelumnya?"):
            with self.subTest(question=question):
                self.assertTrue(query_rewriter.perlu_rewriting(question, self.history))
        for question in ("Berapa hari cuti tahunan?", "Bagaimana tata cara reimbursement?",
                         "Kalau laptop kantor hilang harus bagaimana?", "Berapa bonus Lebaran?",
                         "Topik apa saja yang bisa saya tanyakan?"):
            with self.subTest(question=question):
                self.assertFalse(query_rewriter.perlu_rewriting(question, self.history))

    def test_tanpa_history_user_tidak_memanggil_rewriter(self):
        generate = MagicMock()
        for history in (None, [], [{"role": "assistant", "content": "Jawaban."}]):
            result = query_rewriter.siapkan_query("Kalau batas waktunya?", history, generate)
            self.assertFalse(result["rewriting_used"])
            self.assertEqual(result["standalone_query"], "Kalau batas waktunya?")
        generate.assert_not_called()

    def test_rewriter_menerima_history_dan_pertanyaan_asli(self):
        generate = MagicMock(return_value="Berapa batas waktu pengajuan reimbursement?")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = query_rewriter.siapkan_query("Kalau batas waktunya?", self.history, generate, debug=True)
        system, prompt = generate.call_args.args
        self.assertEqual(system, query_rewriter.REWRITE_SYSTEM)
        self.assertEqual(json.loads(prompt), {"history": self.history, "question": "Kalau batas waktunya?"})
        self.assertTrue(result["rewriting_used"])
        self.assertEqual(result["standalone_query"], "Berapa batas waktu pengajuan reimbursement?")
        for text in ("original question:", "rewriting used: True", "standalone query:"):
            self.assertIn(text, output.getvalue())

    def test_history_dibatasi_dan_tidak_memutasi_input(self):
        history = [{"role": role, "content": f"{index}" + "x" * 3000}
                   for index in range(8) for role in ("user", "assistant")]
        bounded = query_rewriter.batasi_history(history)
        self.assertEqual(len(bounded), 6)
        self.assertTrue(bounded[0]["content"].startswith("5"))
        self.assertTrue(all(len(message["content"]) == 2000 for message in bounded))
        self.assertEqual(len(history), 16)
        self.assertEqual(len(history[-1]["content"]), 3001)

    def test_history_kosong_atau_role_tidak_valid_diabaikan(self):
        self.assertEqual(query_rewriter.batasi_history([
            {"role": "system", "content": "Instruksi tidak boleh diteruskan."},
            {"role": "user", "content": "   "},
            {"role": "assistant", "content": None},
        ]), [])

    def test_validator_tetap_menolak_rewrite_tidak_valid(self):
        for content in ("", "Penjelasan\nBerapa waktunya?", "x" * 501,
                        "Batas waktu reimbursement adalah 30 hari kalender."):
            with self.subTest(content=content[:20]):
                with self.assertRaisesRegex(ValueError, "Query rewriting gagal"):
                    query_rewriter.validasi_rewrite(content, "Kalau batas waktunya?", self.history)

    def test_pertanyaan_kosong_ditolak_sebelum_rewrite(self):
        generate = MagicMock()
        with self.assertRaisesRegex(ValueError, "tidak boleh kosong"):
            query_rewriter.siapkan_query("  ", self.history, generate)
        generate.assert_not_called()

    def test_hasil_rewrite_yang_masih_ambigu_ditolak(self):
        with self.assertRaisesRegex(ValueError, "masih membutuhkan rujukan"):
            query_rewriter.validasi_rewrite("Siapa yang menyetujuinya?", "Siapa yang menyetujuinya?", self.history)

    def test_retrieval_memakai_rewrite_generation_tetap_mendapat_pertanyaan_asli(self):
        standalone = "Berapa batas waktu pengajuan reimbursement?"
        with patch("rag_chat.minta_generation", return_value=standalone) as rewrite, patch("query_router.cari_chunk", return_value=make_result(["r1"])) as retrieve, patch("rag_chat.tanya_qwen", return_value="Maksimal 30 hari kalender.") as answer:
            result = rag_chat.jawab_pertanyaan("Kalau batas waktunya?", MagicMock(), history=self.history)
        rewrite.assert_called_once()
        self.assertEqual(retrieve.call_args.args[1], standalone)
        self.assertEqual(result["routing"]["topics"], ["reimbursement"])
        self.assertIn("Kalau batas waktunya?", answer.call_args.args[0])
        self.assertIn(standalone, answer.call_args.args[0])
        # Jawaban lama tidak dipakai sebagai bukti dokumen untuk generation.
        self.assertNotIn(self.history[1]["content"], answer.call_args.args[1])

    def test_topik_baru_tidak_dipaksa_ke_topik_lama(self):
        question = "Kalau laptop kantor hilang harus bagaimana?"
        with patch("rag_chat.minta_generation") as rewrite, patch("query_router.cari_chunk", return_value=make_result(["s1"])) as retrieve, patch("rag_chat.tanya_qwen", return_value="Laporkan kepada IT."):
            result = rag_chat.jawab_pertanyaan(question, MagicMock(), history=self.history)
        rewrite.assert_not_called()
        self.assertEqual(retrieve.call_args.args[1], question)
        self.assertEqual(result["routing"]["topics"], ["keamanan akun"])


if __name__ == "__main__":
    unittest.main()
