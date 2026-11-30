# Tahap 17D — Basic Security & Abuse Protection

Status: selesai. **395 automated tests lulus, 0 gagal**. Proteksi berada pada boundary HTTP dan penanganan error frontend. Tidak ada authentication, perubahan algoritma RAG, re-index, model call live, atau benchmark baru.

Adaptive budget dipertahankan sebagai product capability: **384 / 768 / 1024**; rewriter **256**, verifier **192**, selector **256**, timeout generation **300 detik**. Hasil kualitas tetap dicatat: 17C-1 **34/55**, pembanding 16F-B **35/55**, tanpa klaim quality improvement.

## 1. Audit awal dan attack/abuse surface

| Endpoint publik existing | Surface dan kondisi sebelum 17D |
| --- | --- |
| `GET /` dan `/static/*` | Frontend same-origin; isi chat memakai `textContent`. Belum ada header keamanan HTML terpusat. Static mount hanya folder frontend. |
| `POST /chat` | Memicu embedding/RAG lokal yang mahal. Trim/empty check dan validasi history ada; belum ada cap karakter question, body HTTP, atau rate limit. |
| `GET /documents` | Membaca registry Chroma dan metadata katalog, termasuk batas PDF 17C. Tidak mengekspos vector/path internal melalui UI. |
| `POST /documents/upload` | Membaca/parsing PDF dan membuat embedding. File dibatasi 10 MiB pada ingestion, tetapi multipart body sudah diparse sebelum batas file diperiksa. |
| `PUT /documents/{filename}` | Replace eksplisit dengan source identity, staging/snapshot/rollback existing; belum ada rate limit HTTP. |
| `DELETE /documents/{filename}` | Delete tanpa authentication, dengan dialog UI dan rollback backend existing. Dialog bukan kontrol otorisasi. |
| `GET /documents/file/{filename}` | Registry aktif + safe basename/path + header PDF sudah diperiksa, FileResponse inline/no-store/range existing. |
| `GET /health` | Hanya liveness `{"status":"ok"}`, tidak membuka database/model atau mengeluarkan environment. |
| `/docs`, `/redoc`, `/openapi.json` | Dokumentasi/schema FastAPI default tersedia publik. Tidak berisi secret. |

Belum ada CORS middleware. Default validation response dapat menyertakan input invalid; log kegagalan chat memakai exception payload/traceback, yang berisiko membawa pertanyaan/context/credential. `.env` sudah ada pada `.gitignore`; adapter Luna bersifat backend-only dan hanya dipilih lewat scope benchmark, bukan environment default aplikasi.

Risiko relevan: spam request model, multipart/body besar, filename traversal, mutation lintas situs dari browser, log flooding, dan information disclosure. Proteksi ini baseline prototype/demo, bukan isolasi multi-tenant.

## 2. Rate limiting

`security.InMemoryRateLimiter` memakai fixed window berbasis `time.monotonic`, lock untuk check/increment atomik, dan key **peer IP + jenis operasi**. Quota default:

| Operasi | Default per IP / 60 detik |
| --- | --- |
| POST chat | 20 |
| POST upload | 5 |
| PUT replace | 5 |
| DELETE dokumen | 10 |

Quota terpisah per operasi. Request invalid juga menghabiskan quota operasi agar validasi tidak menjadi bypass. Limiter dijalankan sebelum parsing body dan sebelum pipeline/mutation. Health, katalog, static, dan GET PDF tidak dikenai quota operasi ini.

Saat terlampaui: **HTTP 429**, `code: RATE_LIMITED`, pesan “Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi.”, `Retry-After` dalam detik, serta `X-Request-ID`/`request_id`. Tidak ada counter/key internal dalam response.

Cache dibatasi 4.096 key termasuk bucket sampling log. Entry kedaluwarsa dibersihkan saat perlu ruang; jika penuh dengan entry aktif, key baru ditolak (fail closed), bukan menggusur quota aktif. Log penolakan di-throttle per peer/event/window. State hilang saat proses/lifespan server restart. Tidak ada Redis, sesi user, atau distributed lock baru.

## 3. Chat input dan request limits

- `question` wajib string, diproses dengan trim existing; whitespace-only tetap HTTP 400.
- Question maksimum **4.000 karakter setelah trim**; lebih panjang → HTTP 413 `CHAT_TOO_LONG`, pesan “Pesan terlalu panjang. Silakan ringkas pertanyaan Anda.”
- History input maksimum **24 pesan**; role hanya user/assistant, content string 1–2.000 karakter. Pipeline tetap mengambil **3 turn terakhir** seperti sebelumnya. Cap input tidak mengubah history aktif menjadi 12 turn.
- Unknown field question/history ditolak; tipe salah, JSON malformed/null, dan schema invalid → HTTP 422 `INVALID_REQUEST`. Response tidak mengembalikan raw input/validation error list.
- Tidak ada semantic censorship, pemotongan question, penambahan instruksi, atau perubahan isi query selain trim/validasi.

Seluruh body HTTP biasa dibatasi **128 KiB**. Body upload/replace dibatasi **10 MiB + 64 KiB overhead multipart** (10.551.296 byte); batas isi PDF tetap **10 MiB** existing (10.485.760 byte).

Middleware ASGI memeriksa Content-Length dan menghitung byte aktual **sebelum** JSON/multipart parser. Tanpa Content-Length/chunked atau length palsu tetap dibatasi. Duplicate/malformed Content-Length atau mismatch ukuran ditolak. Batas terlampaui → HTTP 413 `REQUEST_TOO_LARGE` dengan pesan aman, tanpa memanggil ingestion/RAG.

Body dibaca ke spool temporary (memory maksimum 1 MiB sebelum spill ke temporary file), ditutup pada success/error/disconnect. Setelah valid, body di-replay ke parser existing; tidak ada copy PDF permanen tambahan. Waktu penerimaan seluruh body dibatasi **30 detik** → HTTP 408 `REQUEST_TIMEOUT`. Timeout ini selesai sebelum pipeline berjalan; **timeout generation tetap 300 detik**.

## 4. Upload protection dan mutation safety

Proteksi file 17C dipertahankan: ekstensi/MIME/header `%PDF-`, batas file, parser, no usable text, finite/nonempty/dimension-consistent embeddings, deterministic IDs, staging, commit verification, dan rollback best effort. Tidak ada perubahan pada `document_ingestion.py`.

Upload/replace/delete tetap memakai endpoint/fungsi existing. Replace menjaga nama kanonis/source identity; file baru disiapkan sebelum commit. Pending controls, dialog Batal/Ganti/Hapus, feedback, reset selection, dan refresh katalog 17C tetap berfungsi. Rate/body/origin rejection terjadi sebelum efek samping.

Browser Origin yang tidak masuk allowlist ditolak untuk POST/PUT/DELETE/PATCH (**403 ORIGIN_NOT_ALLOWED**), termasuk multipart sederhana. Ini melengkapi CORS agar pembatasan read response tidak disalahartikan sebagai proteksi mutation. Client non-browser tanpa Origin tetap dapat menggunakan API; ini **bukan authentication**.

## 5. Filename/path traversal

Middleware menggunakan kembali `document_ingestion.validasi_nama` untuk file serving, delete, dan replace, termasuk path yang sudah di-decode ASGI. Lifecycle tetap menjalankan `validasi_nama`, `target_aman`, serta containment/symlink checks.

Hanya basename PDF aman, maksimum 180 karakter; separator path, drive/absolute path, reserved Windows names, karakter khusus, null byte, dan non-PDF ditolak. Encoded slash/backslash dan double-encoded traversal tidak berubah menjadi path filesystem bebas. Sebagian URL yang dinormalisasi client/router dapat menghasilkan 404; lainnya 400/415. Tidak ada normalisasi traversal menjadi filename yang kemudian diterima.

Pengujian memakai PDF rahasia di luar temporary documents dan membuktikan byte file tersebut tidak pernah dikembalikan, ditimpa, atau dihapus melalui endpoint.

## 6. PDF source serving

`document_files.buka_pdf_aktif` tetap memverifikasi registry aktif, safe path, file tersedia, dan header PDF. Tidak melayani orphan PDF/non-PDF/arbitrary server file. Missing → 404, invalid → 400/415, dependency failure → pesan 5xx aman. Detail dependency tidak diteruskan mentah ke browser.

FileResponse tetap memakai PDF asli, `application/pdf`, inline, `Cache-Control: no-store`. Range request **206** tetap lulus. Upload → dapat dibuka, replace → URL sama untuk PDF terbaru, delete → URL lama 404 tetap diuji. Tidak dibuat custom viewer/cache/copy baru.

## 7. CORS

Default allowlist eksplisit:

```text
http://localhost:8000
http://127.0.0.1:8000
```

`ALLOWED_ORIGINS` configurable berupa daftar origin dipisah koma, tanpa path/trailing slash, wildcard, atau credential pada URL. Konfigurasi tidak valid membuat startup gagal dengan pesan konfigurasi aman, tanpa mencetak nilainya. Origin kosong bukan cara mengizinkan semua origin.

Tidak memakai wildcard atau credentials. Method: GET/HEAD/POST/PUT/DELETE; header request yang diizinkan Content-Type/Range. Response mengekspos X-Request-ID, Retry-After, Content-Range, dan Accept-Ranges bagi origin yang diizinkan. Preflight dan response penolakan keamanan mendapat header yang konsisten.

Disallowed origin tidak mendapat `Access-Control-Allow-Origin`; mutation dengan Origin tersebut ditolak sebelum side effect. CLI dapat menyembunyikan/memalsukan Origin, sehingga CORS/Origin gate bukan pengganti otorisasi. Konfigurasi origin eksplisit dan mekanisme preflight mengikuti [dokumentasi FastAPI CORS](https://fastapi.tiangolo.com/tutorial/cors/).

## 8. Security headers

Pada response HTTP termasuk error/preflight:

- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: no-referrer`
- `X-Frame-Options: SAMEORIGIN`
- `X-Request-ID` (ID dibuat server; header ID kiriman client tidak dipercaya)
- CSP baseline `frame-ancestors 'self'; base-uri 'none'` untuk response selain halaman utama.

Halaman `/` mendapat CSP lebih lengkap: default/script/connect/font self; image self + data untuk favicon existing; object none; base/form/frame-ancestors self. Style mengizinkan inline untuk kompatibilitas perubahan tinggi textarea melalui JavaScript existing; script inline tetap tidak diizinkan. Tidak ada perubahan HTML/CSS atau dependency CDN baru. Policy HTML ini tidak dipaksakan pada dokumentasi FastAPI existing yang memakai asset CDN.

Tidak menambahkan HSTS pada development HTTP atau header yang memaksa HTTPS. Native PDF viewer benar-benar berhasil dibuka dengan header baru, selain automated range test.

## 9. Secret/environment safety

- `.env` tetap di-ignore; nilainya tidak ditampilkan selama audit dan tidak dipindahkan ke frontend.
- Scanner membaca nilai secret konfigurasi hanya di memori, lalu memeriksa source/frontend/report/JSON/log text yang tersedia. **0 kecocokan secret terkonfigurasi** ditemukan di luar environment file. Receipt hanya menyimpan flag/count, bukan nilai secret, panjang secret, atau potongan kontennya.
- Tidak ada `OPENAI_API_KEY` pada frontend; `/health` hanya status. Root/static tidak melayani `.env`.
- Provider Luna tidak diubah, tetap backend-only dan opt-in scope benchmark. Default tetap Qwen lokal; tidak ada paid/live model call pada 17D.
- Audit ini tidak memeriksa Git remote/history yang tidak tersedia atau membuktikan tidak ada credential tak dikenal di luar workspace. Jangan menganggap `.gitignore` menghapus secret yang sudah pernah dibagikan/di-commit.

## 10. Safe error contract

Error security mengandung `detail`, `code`, `request_id`, serta header `X-Request-ID`. Error 17A `AI_UNAVAILABLE` tetap menampilkan “Layanan AI sedang tidak tersedia.”; failure knowledge base tetap dibedakan.

Default RequestValidationError diganti agar input invalid/history tidak ikut dikembalikan. Unexpected exception sebelum response dimulai menjadi HTTP 500 `INTERNAL_ERROR` dengan pesan umum. File dependency failure juga dimasker. Tidak mengirim traceback, local path/username, raw database/Ollama URL, exception payload, atau credential.

Jika transfer file sudah mengirim header lalu gagal, response HTTP tidak dapat diganti menjadi JSON baru; koneksi dapat terputus dan client perlu mengulang pembukaan. Tidak dibuat streaming error protocol.

## 11. Logging

Security event: rate hit, invalid filename, oversized/invalid length, body timeout, Origin rejection, validation rejection, dan unexpected failure. Log hanya event/operation/request_id; raw URL/Origin/IP/body/history/context/vector tidak dicetak oleh logger security. Penolakan middleware berulang dibatasi satu log per peer/event/window; rate-limit retry tidak menghasilkan satu log per klik.

Chat failure menyimpan dependency dan kelas exception tanpa raw exception message/`exc_info`. Document operation mempertahankan safe filename, cause class, dan lokasi stack, tetapi **tidak mencetak source line atau payload exception**. HTTP API selalu meminta `debug=False` agar debug RAG tidak mencetak context/pertanyaan. CLI debug developer existing tidak diubah dan sebaiknya tidak digunakan untuk data sensitif/public logging.

Access log ASGI server dan log library pihak ketiga merupakan lapisan terpisah; atur retensi/aksesnya saat deployment dan jangan menaruh credential pada URL/query. Pembatas event ini bukan sistem log aggregation enterprise.

## 12. Frontend dan QA browser

HTTP 429 memakai pesan tunggu yang konsisten pada chat/dokumen, termasuk response non-JSON. Chat 413/422 memakai pesan ringkas/validasi, unknown 5xx tidak menampilkan detail mentah. Loading/timer 17B-A berhenti, tombol pulih, request gagal tidak masuk history. Retry 429 memakai pertanyaan/history snapshot yang sama tanpa duplicate user message atau automatic retry loop.

Tidak ada frontend pre-limit angka baru yang bisa menyimpang dari konfigurasi backend; backend tetap source of truth. UI menampilkan rejection dari server tanpa memotong question secara diam-diam.

QA Chrome memakai server sementara port 8879 dengan allowlist sesuai port:

- HTML/CSS/JS ter-load; **0 CSP violation teramati pada UI**.
- Chat/katalog normal dimock di browser agar tidak menjalankan model/mutation. Mock 429 menampilkan pesan aman, progress count 0, send button aktif.
- GET health nyata tetap `{"status":"ok"}` dengan headers keamanan.
- Request nyata question 4.001 karakter menghasilkan 413 `CHAT_TOO_LONG` sebelum membuka collection/RAG.
- PDF aktif asli dibuka read-only pada viewer native Chrome; judul SOP cuti terlihat, page **1/4**, fragment `#page=1` bekerja. Ada satu console resource 404 yang identitasnya tidak diinvestigasi; viewer berhasil terbuka, bukan kegagalan CSP yang teramati.
- Tidak ada upload/replace/delete aktif, model request, atau benchmark. Server sementara dan tab isolated QA sudah ditutup; Ollama pengguna tidak dimatikan.

Bukti: [security_browser_17d.json](diagnostics/security_browser_17d.json).

## 13. Automated test result

**395 lulus, 0 gagal:**

| Suite | Jumlah |
| --- | --- |
| Python unittest discovery | 345 |
| Node frontend: chat/history/progress/citation + documents | 45 |
| Mock transport benchmark historis | 5 |

Ditambahkan 24 Python security tests dan 3 frontend tests. Existing validation/ingestion/PDF/chat tests tetap berjalan; fixture memakai limiter terisolasi dan quota tinggi untuk pengujian algoritma existing, sedangkan suite security menguji limit nyata kecil, concurrency, reset/window, dan kapasitas cache. Application lifespan memulai limiter baru seperti startup server, bukan reset tiap request.

Coverage mencakup seluruh 23 skenario minimum: empty/overlong/normal chat, malformed/schema invalid, 429/window/reset/upload/replace/delete, oversize backend PDF dan chunked body tanpa/false Content-Length, traversal biasa/encoded/absolute/UNC, containment file serving dan mutation, CORS allowed/disallowed, headers, frontend 429/validation/progress cleanup, safe errors/log/secret scan, seluruh regression existing, serta PDF 206/range.

Tambahan test: first-hit-only logging untuk traversal berulang, timeout/disconnect body, bounded cache fail closed, atomic concurrent counter, Origin multipart mutation, unknown fields, dan dependency file failure yang dimasker.

Log resmi: [.qa_security_17d_final.log](.qa_security_17d_final.log). Receipt: [security_validation_17d.json](diagnostics/security_validation_17d.json). Percobaan targeted awal sempat gagal pada ekspektasi guard hash lama; guard diperbarui untuk delta 17D yang eksak, lalu full regression lulus. Tidak mengubah scorer/dataset atau menurunkan persyaratan correctness RAG.

## 14. File baru/diubah

| File | Peran |
| --- | --- |
| `security.py` (baru) | Config terpusat, limiter, CORS/Origin gate, body cap/timeout, headers, safe middleware errors/log sampling |
| `api.py` | Pasang middleware/lifespan, strict schema/chat limits, sanitized validation/logging/file error; pipeline existing tetap dipanggil |
| `frontend/app.js` | Pesan security errors, safe unknown 5xx, cleanup/retry existing |
| `frontend/documents.js` | Pesan 429/invalid request tanpa mengubah lifecycle UI |
| `test_security_17d.py` (baru) | Unit/HTTP/ASGI/body/security integration tests |
| `test_api.py`, `test_document_upload.py` | Fixture limiter terisolasi, ekspektasi log aman dan approved hash delta |
| `test_twohop_expansion.py` | Normalize hanya delta HTTP baru yang eksak pada historical guards |
| `test_frontend_history.cjs`, `test_frontend_documents.cjs` | Security-error/retry/pending frontend tests |
| `diagnostics/check_security_17d.py` (baru) | Runner regression, logical integrity, historical hash, secret scan offline |
| `diagnostics/security_preflight_17d.json`, `security_delta_17d.json`, `security_validation_17d.json`, `security_browser_17d.json` (baru) | Bukti before/after/test/browser/integrity |
| `.qa_security_17d_*` (baru) | Log targeted/frontend/Python/final checks |
| `BASIC_SECURITY_17D.md` (baru) | Laporan ini |

Tidak ada dependency baru. `requirements.txt`, `.env`, `.gitignore`, HTML/CSS, ingestion, PDF service helper, dan seluruh file algoritma RAG tidak diubah.

## 15. Integrity evidence

Semua check final bernilai true: database logical snapshot, PDF, historical files, backup, harness, dataset, scorer, approved HTTP delta, file existing di luar izin, helper adaptive budget, serta hasil resmi 17C-1. Artifact 16F-B/16E dan manifest lama tidak ditimpa.

Corpus tetap **10 PDF / 40 halaman / 80 record / 80 embedding / dimensi 1024**, 80 ID unik, delapan record per source, dengan fresh chunk match. Fingerprint logical tetap:

```text
0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683
```

Adaptive helper byte-identical dengan 17C-1; generation 384/768/1024, auxiliary 256/192/256, dan timeout generation 300 tetap. Context expansion ±2, Top K, model, prompt, rewriter/router/verifier/selector/citation logic tetap.

Seperti tahap sebelumnya, file internal Chroma `chroma.sqlite3` dan segment `length.bin` berubah secara byte pada pemeriksaan yang mencakup pembacaan SDK. Receipt mencatat physical delta terpisah; penyebab internal pastinya tidak dibuktikan. Ini tidak disamakan dengan mutation isi knowledge base: seluruh ID/teks/metadata/vector identik, dan tidak dilakukan ingestion/re-index aktif.

**0 live AI call, 0 benchmark**. Tidak ada quality score baru pada tahap security ini.

## 16. Konfigurasi dan pengujian manual

Config dibaca dari process environment saat startup, lalu restart server untuk menerapkan perubahan. Tidak ada framework config baru atau pemuatan secret ke browser.

| Environment | Default |
| --- | --- |
| `CHAT_MAX_CHARS` | 4000 |
| `HISTORY_MAX_MESSAGES` | 24 |
| `REQUEST_MAX_BYTES` | 131072 |
| `UPLOAD_REQUEST_MAX_BYTES` | 10551296 |
| `BODY_TIMEOUT_SECONDS` | 30 |
| `RATE_WINDOW_SECONDS` | 60 |
| `RATE_LIMIT_CHAT` | 20 |
| `RATE_LIMIT_UPLOAD` | 5 |
| `RATE_LIMIT_REPLACE` | 5 |
| `RATE_LIMIT_DELETE` | 10 |
| `RATE_MAX_KEYS` | 4096 |
| `ALLOWED_ORIGINS` | localhost:8000 dan 127.0.0.1:8000 dengan skema http |

Contoh development (bukan mengedit `.env` existing):

```powershell
$env:ALLOWED_ORIGINS = 'http://localhost:8000,http://127.0.0.1:8000'
$env:RATE_LIMIT_CHAT = '20'
python -m uvicorn api:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Buka `http://127.0.0.1:8000`. Periksa health, kirim pertanyaan normal, lalu question >4.000 karakter untuk safe error/cleanup. Uji 429 dengan quota rendah hanya pada salinan/dev instance; request invalid tetap menghabiskan quota sehingga tidak perlu menjalankan model untuk mencoba limiter. Gunakan salinan corpus/test workspace untuk mutation manual agar baseline resmi tetap utuh. Buka citation PDF dan pastikan halaman/range tetap berfungsi.

Pengujian otomatis yang sudah lulus dapat direproduksi dengan:

```powershell
python diagnostics/check_security_17d.py
```

## 17. Known limitations dan deployment berikutnya

- In-memory quota hanya baseline **single-process**. Multi-worker/instance punya quota berbeda; restart menghapus state. Fixed window memungkinkan burst di batas window. IP NAT bersama berbagi quota; bot multi-IP dapat melampaui quota aggregate.
- Rate limit bukan concurrency limit atau total resource budget. Tidak ada sandbox PDF, batas CPU/RAM extraction, atau proteksi parser/decompression bomb penuh. Body timeout/cap dan upload cap hanya sebagian proteksi resource.
- App membaca peer IP dari ASGI scope dan tidak mempercayai X-Forwarded-For secara langsung. Uvicorn/proxy dapat mengubah scope sebelum app; jalankan `--no-proxy-headers` untuk direct development. Jika memakai proxy nanti, batasi trusted proxy secara eksplisit, jangan percaya header client arbitrer.
- GET katalog/PDF/static/health belum diberi quota read. Security log sampling tidak menggantikan pengelolaan access log/library, retensi, atau monitoring disk.
- Document mutation tetap **tanpa authentication/authorization**. Siapa pun yang dapat mengakses API lewat client non-browser masih dapat upload/replace/delete sesuai limit. Origin gate bukan izin akses. Sebelum dokumen sensitif/public production, perlukan keputusan akses/otorisasi pada tahap terpisah.
- Response/schema limits memang menolak request berlebih/invalid yang dahulu mungkin diterima. History normal UI enam pesan dan pipeline RAG untuk input valid tidak berubah.
- Header CSP baseline tidak menjamin seluruh potensi XSS/dependency aman; style inline dipertahankan untuk kompatibilitas. Dokumentasi API publik/CDN existing perlu ditinjau ketika deployment.
- Saat deployment, konfigurasi actual allowed origins, trusted hosts/proxies, HTTPS/security headers yang sesuai, limit request/connection di edge, penyimpanan/log access controls, dan quota lintas instance perlu diperkuat. Tidak dibuat domain produksi fiktif atau diimplementasikan komponen tersebut sekarang.

Tahap 17D selesai dan **STOP**. Tidak melanjutkan otomatis ke auth/RBAC/OAuth, cloud, Docker, reverse proxy, sertifikat HTTPS, WAF, Redis, atau migrasi database.
