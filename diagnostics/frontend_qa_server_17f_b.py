"""Loopback-only QA fixture server. No application imports, model or active DB."""
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import time
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
STATE = {"mode": "success", "delay": 0, "document_mode": "success"}
NAMES = list(json.loads((ROOT / "diagnostics/backend_diagnostics_17f_a_validation.json").read_text())["knowledge_base"]["sources"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # No form/header/token logging.

    def send(self, status, body, kind="application/json"):
        data = json.dumps(body).encode() if kind == "application/json" else body
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Request-ID", "a" * 32)
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'self'; form-action 'self'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            return self.send(200, (ROOT / "frontend/index.html").read_bytes(), "text/html; charset=utf-8")
        assets = {"/static/style.css": ("style.css", "text/css"), "/static/app.js": ("app.js", "text/javascript"), "/static/documents.js": ("documents.js", "text/javascript")}
        if self.path in assets:
            filename, kind = assets[self.path]
            return self.send(200, (ROOT / "frontend" / filename).read_bytes(), kind)
        if self.path == "/documents":
            return self.send(200, {"documents": [{"source_file": name, "page_count": 4, "chunk_count": 8} for name in NAMES], "total": len(NAMES), "upload_limit_bytes": 10485760})
        if self.path.startswith("/documents/file/"):
            from pypdf import PdfWriter
            writer = PdfWriter()
            writer.add_blank_page(width=595, height=842)
            output = io.BytesIO()
            writer.write(output)
            return self.send(200, output.getvalue(), "application/pdf")
        return self.send(404, {"detail": "QA route unavailable"})

    def body(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        return json.loads(data) if self.headers.get("Content-Type", "").startswith("application/json") else {}

    def do_POST(self):
        data = self.body()
        if self.path == "/__qa/control":
            STATE.update({key: value for key, value in data.items() if key in STATE})
            return self.send(200, {"mock": True})
        if self.path == "/chat":
            time.sleep(min(float(STATE["delay"]), 15))
            mode = STATE["mode"]
            failures = {"busy": (503, "SERVICE_BUSY"), "unavailable": (503, "AI_UNAVAILABLE"), "invalid": (422, "INVALID_REQUEST"), "rate": (429, "RATE_LIMITED"), "large": (413, "CHAT_TOO_LONG")}
            if mode in failures:
                status, code = failures[mode]
                return self.send(status, {"code": code, "detail": "PRIVATE_INTERNAL_ERROR", "request_id": "a" * 32})
            if mode == "not_found":
                return self.send(200, {"answer": "Informasi tidak ditemukan dalam dokumen yang tersedia.", "sources": []})
            answer = "Pengajuan reimbursement dilakukan maksimal 30 hari kalender setelah tanggal pengeluaran. Sertakan bukti pembayaran dan ajukan melalui proses persetujuan yang berlaku."
            if mode == "long":
                answer = ("Berikut alur pengajuan reimbursement berdasarkan dokumen.\n\n1. Siapkan bukti pengeluaran\nPastikan bukti pembayaran terbaca, lengkap, dan sesuai dengan keperluan kantor.\n\n2. Ajukan klaim tepat waktu\nPengajuan dilakukan maksimal 30 hari kalender setelah tanggal pengeluaran.\n\n3. Tunggu persetujuan\nIkuti alur persetujuan dan lengkapi informasi yang diminta.\n\nCatatan\n- Gunakan kategori pengeluaran yang sesuai.\n- Simpan bukti asli bila diperlukan.\n\n") * 3
            return self.send(200, {"answer": answer, "sources": [{"source_file": NAMES[1], "page_number": 1, "chunk_number": 2, "excerpt": "Pengajuan reimbursement dilakukan maksimal 30 hari kalender setelah tanggal pengeluaran.", "evidence_id": "qa-only"}]})
        if self.path == "/documents/upload":
            if STATE["document_mode"] == "duplicate":
                return self.send(409, {"code": "DOCUMENT_EXISTS", "detail": "Dokumen sudah tersedia."})
            if STATE["document_mode"] == "denied":
                return self.send(403, {"code": "DOCUMENT_ADMIN_REQUIRED", "detail": "Tidak diizinkan."})
            return self.send(201, {"source_file": "QA_Upload.pdf", "chunk_count": 2})
        return self.send(404, {"detail": "QA route unavailable"})

    def do_PUT(self):
        self.body()
        return self.send(200, {"filename": unquote(self.path.split("/")[-1]), "new_chunk_count": 2})

    def do_DELETE(self):
        return self.send(200, {"filename": unquote(self.path.split("/")[-1]), "deleted_chunk_count": 8})


if __name__ == "__main__":
    print("MOCK QA only at http://127.0.0.1:8891; no inference/active storage access", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8891), Handler).serve_forever()
