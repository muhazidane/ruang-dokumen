"""Loopback-only synthetic diagnostics fixtures. No API/RAG/active DB/model."""
from copy import deepcopy
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conversation_qa_server_17f_c import Handler as ChatHandler, ROOT

FIXTURE = json.loads((ROOT / "diagnostics/explainability_fixture_17f_d.json").read_text())
MODE = {"enabled": True, "runtime": "ok", "trace": "ok", "variant": "pass"}
COUNTS = {"runtime": 0, "trace": 0, "chat": 0}
LAST = None
LOCK = Lock()


class Handler(ChatHandler):
    def send(self, status, body, kind="application/json"):
        global LAST
        if self.path == "/chat" and status == 200:
            with LOCK:
                COUNTS["chat"] += 1
                self.chat_id = f'{COUNTS["chat"]:032x}'
                trace = deepcopy(FIXTURE["trace"])
                trace["request_id"] = self.chat_id
                source = body["sources"][0]["source_file"]
                trace["route"]["topics"] = ["cuti"] if source.startswith("01_") else ["reimbursement"]
                if MODE["variant"] in ("pass", "revise"):
                    trace["verification"].update(status=MODE["variant"], required=True)
                    trace["timing_ms"].update(verification=2840, quality_control=2840.2)
                if MODE["variant"] == "revise":
                    trace["verification"]["revision_used"] = True
                    trace["revision"].update(status="completed", eval_count=69, done_reason="stop")
                    trace["timing_ms"].update(revision=3100, quality_control=5940.2, total=14600)
                if MODE["variant"] == "fallback":
                    trace["verification"].update(status="invalid", required=True)
                    trace["evidence"].update(status="fallback", fallback_used=True)
                LAST = trace
        data = json.dumps(body).encode() if kind == "application/json" else body
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Request-ID", getattr(self, "chat_id", "f" * 32))
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass  # Browser cancellation fixture, not production behavior.

    def do_GET(self):
        if self.path == "/static/explainability.js":
            return self.send(200, (ROOT / "frontend/explainability.js").read_bytes(), "text/javascript")
        if self.path == "/__qa/stats":
            return self.send(200, COUNTS)
        if self.path.startswith("/diagnostics/"):
            name = "runtime" if self.path == "/diagnostics/runtime" else "trace"
            COUNTS[name] += 1
            mode = MODE[name]
            if not MODE["enabled"] or mode == "404":
                return self.send(404, {"detail": "Not Found"})
            if mode == "503":
                return self.send(503, {"detail": "PRIVATE_DIAGNOSTICS_FAILURE"})
            if mode == "malformed":
                return self.send(200, {"unrecognized": "PRIVATE_PATH_SECRET"})
            if name == "runtime":
                return self.send(200, FIXTURE["runtime"])
            return self.send(200, {"trace": None if mode == "empty" else LAST})
        return super().do_GET()

    def do_POST(self):
        if self.path == "/__qa/diagnostics":
            data = self.body()
            MODE.update({key: value for key, value in data.items() if key in MODE})
            return self.send(200, {"fixture": True})
        return super().do_POST()


if __name__ == "__main__":
    print("Synthetic browser QA only: http://127.0.0.1:8893; no inference/active KB", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8893), Handler).serve_forever()
