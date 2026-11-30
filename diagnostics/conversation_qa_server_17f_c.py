"""Loopback-only browser fixtures. No API/RAG imports, active storage, or model."""
from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frontend_qa_server_17f_b import Handler as BaseHandler, ROOT, STATE, NAMES


class Handler(BaseHandler):
    def do_GET(self):
        if self.path == "/static/conversations.js":
            return self.send(200, (ROOT / "frontend/conversations.js").read_bytes(), "text/javascript")
        return super().do_GET()

    def do_POST(self):
        if self.path != "/chat":
            return super().do_POST()
        data = self.body()
        time.sleep(min(float(STATE["delay"]), 15))
        failures = {"busy": (503, "SERVICE_BUSY"), "unavailable": (503, "AI_UNAVAILABLE")}
        if STATE["mode"] in failures:
            status, code = failures[STATE["mode"]]
            return self.send(status, {"code": code, "detail": "INTERNAL_FIXTURE_ONLY"})
        questions = [m.get("content", "") for m in data.get("history", []) if m.get("role") == "user"]
        question = data.get("question", "").lower()
        topic = question if any(word in question for word in ("cuti", "klaim", "reimbursement")) else " ".join(questions).lower()
        cuti = "cuti" in topic
        answer = "Cuti tahunan diberikan sebanyak 12 hari kerja per tahun." if cuti else "Pengajuan reimbursement dilakukan maksimal 30 hari kalender setelah tanggal pengeluaran."
        return self.send(200, {"answer": answer, "sources": [{"source_file": NAMES[0 if cuti else 1], "page_number": 1, "chunk_number": 2, "excerpt": answer, "evidence_id": "fixture-only"}]})


if __name__ == "__main__":
    print("QA fixture only: http://127.0.0.1:8892; no inference or active KB writes", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8892), Handler).serve_forever()
