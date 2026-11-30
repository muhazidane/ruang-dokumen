# Penanganan layanan AI tidak tersedia

Saat Ollama tidak dapat dihubungi oleh alur `/chat`, backend mengirim **HTTP 503**:

```json
{
  "detail": "Layanan AI sedang tidak tersedia.",
  "code": "AI_UNAVAILABLE",
  "request_id": "<id request>"
}
```

Header `X-Request-ID` sama dengan `request_id` dalam JSON. Error upstream memakai HTTP 502 dan timeout memakai HTTP 504 dengan pesan AI yang sama. Model tidak tersedia juga memakai 503. Kegagalan format/generation memakai kode `AI_GENERATION_FAILED`, sedangkan kegagalan ChromaDB memakai `KNOWLEDGE_BASE_UNAVAILABLE` dengan pesan tersendiri.

Frontend menampilkan pesan aman, menghapus loading, mengaktifkan tombol Kirim, dan mengembalikan pertanyaan untuk dicoba lagi. Pesan gagal tidak masuk history dan tidak memiliki citation. Error dependency dari backend/proxy lama, termasuk respons non-JSON 502/503/504, juga mendapat pesan aman. Tidak ada retry otomatis.

Detail exception dan traceback tersedia di terminal Uvicorn melalui logger `uvicorn.error`, bersama `request_id`, `code` dan `dependency`. Cari `chat_failure` dan ID yang sama untuk mengetahui penyebab aslinya. Payload question/history/context tidak ditambahkan ke log. Detail teknis, alamat server dan nama model yang hilang tidak dikirim sebagai pesan error ke browser.

Perubahan produksi hanya `api.py` dan `frontend/app.js`. Pipeline RAG, model, budgets, retrieval dan isi database tetap sama. Pemeriksaan hash dalam helper unit test menerima tepat delta HTTP/API yang disimpan di `diagnostics/http_dependency_failure_delta.json`; manifest dan guard benchmark historis tidak diubah. Hasil benchmark lama tidak dievaluasi ulang.

## Verifikasi

```powershell
python diagnostics/check_dependency_failure.py
```

Hasil: **309 Python unittest + 22 Node tests + 5 mock transport = 336 lulus**. Pengujian mencakup connection refused pada transport embedding, error generation/rewrite, pesan aman, log penyebab, ID request, recovery, pemulihan loading/tombol, history, error non-JSON dan regression suite. Seluruh koneksi AI dalam pengujian dimock; tidak menghentikan Ollama, menjalankan benchmark atau mengubah database aktif.

Receipt: `diagnostics/http_dependency_failure_validation.json`; log test: `.qa_dependency_failure_checks.log`. Integrity memeriksa seluruh runtime selain dua file HTTP/UI yang diizinkan, corpus/database, PDF, backup, dataset/scorer serta artifact dan manifest historis.

Untuk pengujian manual, jalankan `python -m uvicorn api:app --reload`, buka `http://127.0.0.1:8000`, lalu kirim pertanyaan factual seperti `Berapa hari cuti tahunan?` ketika Ollama tidak berjalan. Pastikan loading berhenti, pesan tampil, pertanyaan kembali ke input, dan tombol Kirim aktif. Pada Network browser, periksa HTTP 503 dan cocokkan ID request dengan log terminal. Setelah Ollama tersedia kembali, kirim ulang secara manual. `/health` tetap mengukur backend hidup, sehingga tidak memerlukan Ollama.
