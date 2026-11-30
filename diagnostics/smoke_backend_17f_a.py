"""In-process HTTP smoke, entirely mocked: no socket server, Ollama or active DB."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from test_backend_diagnostics_17f_a import HttpDiagnosticsTests, ollama_response
    from test_robustness_14c import record, primary, collection_with
    import rag_chat
    fixture = HttpDiagnosticsTests()
    fixture.setUp()
    try:
        row = record(text="Karyawan mendapat cuti tahunan 12 hari.")
        collection = collection_with()
        collection.count.return_value = 80
        fixture.db.return_value = collection
        fixture.rag.side_effect = rag_chat.jawab_pertanyaan
        with patch("query_router.cari_chunk", return_value=primary(row)), patch("rag_chat.urlopen", side_effect=[
            ollama_response("Cuti tahunan 12 hari."), ollama_response('{"evidence_ids":["A.pdf|1|1"]}')]):
            response = fixture.chat("Berapa hari cuti tahunan?")
        assert response.status_code == 200
        trace = fixture.last()
        assert trace["request_id"] == response.headers["x-request-id"]
        assert trace["generation"]["budget"] == 384 and trace["generation"]["eval_count"] == 12
        assert trace["verification"]["status"] == "skipped"
        assert "verification" not in trace["timing_ms"]
        result = {"mode": "MOCKED_IN_PROCESS_HTTP", "live_ai_calls": 0, "active_db_opened": False,
                  "note": "Token counts/answers are synthetic fixtures; timings are not model latency or a quality benchmark.",
                  "chat_status": response.status_code, "trace": trace}
        (ROOT / "diagnostics/backend_diagnostics_17f_a_smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
