# Tahap 17D-1 — Document Administration Protection

Status: selesai. **422 automated tests PASS, 0 FAIL**. Upload/replace/delete kini membutuhkan satu secret admin lewat header. Read-only/chat tetap public. Tidak ada full login/auth system, perubahan RAG, re-index, paid/live model call, atau benchmark baru.

## 1. Exposure sebelum perubahan

17D sudah memiliki rate limit, body/filename limits, CORS/Origin gate, safe error/log, security headers, dan proteksi PDF. Tetapi caller non-browser tanpa Origin masih dapat memanggil upload/replace/delete tanpa credential. Dialog UI 17C dan CORS bukan bukti otorisasi admin.

17D-1 menutup akses mutation tersebut memakai secret eksplisit yang diperiksa backend. Lifecycle ingestion/staging/rollback existing dipertahankan.

## 2. Model akses

| Akses | Endpoint |
| --- | --- |
| Admin-protected | `POST /documents/upload` |
| Admin-protected | `PUT /documents/{filename}` |
| Admin-protected | `DELETE /documents/{filename}` |
| Public | `POST /chat` |
| Public | `GET /health` |
| Public | `GET /documents` |
| Public | `GET /documents/file/{filename}` dan PDF range |
| Public | Halaman/aset frontend serta dokumentasi/schema API existing |

Tidak dibuat user account, login, JWT, OAuth, RBAC, cookie authentication, server session, password database, atau refresh token.

## 3. Environment configuration dan fail-safe

Secret diambil dari **`DOCUMENT_ADMIN_TOKEN`** pada process environment saat import/startup aplikasi. Tidak ada default token yang dapat membuka mutation. Jika environment variable tidak ada atau hanya whitespace, semua mutation ditolak; public endpoints tetap berfungsi.

`DocumentAdminConfig` terpisah dari `SecuritySettings` agar export konfigurasi limit 17D tidak ikut mengekspor secret. Field secret disembunyikan dari `repr`; tidak ada output nilai token saat startup. Secret hanya ditahan di memori backend untuk pemeriksaan request.

Konfigurasi menerima ASCII printable tanpa whitespace, maksimum 1.024 karakter; invalid configuration membuat startup gagal dengan pesan generik tanpa mencetak nilai. Gunakan secret acak kuat, misalnya hasil password manager/generator kriptografis dengan setidaknya sekitar 32 byte randomness. Tidak ada contoh token aktif/default di source atau laporan ini.

Rotasi: ubah environment secret dan restart proses. Token lama di browser akan ditolak pada mutation berikutnya. Tidak dibuat hot-reload secret atau sistem expiry/access-refresh token.

## 4. Header request yang dipilih

Hanya **`X-Admin-Token`** yang diterima. Contoh bentuk request memakai placeholder, bukan nilai nyata:

```http
DELETE /documents/Panduan.pdf
X-Admin-Token: <admin-secret>
```

Tidak ada fallback ke query parameter, URL/path/filename, multipart field, JSON field, atau Authorization Bearer. Duplicate header ditolak. Token tidak ditempel ke source URL/citation. Batas panjang header token diperiksa sebelum comparison.

Upload/replace tetap menggunakan multipart dengan field **`file`** saja. Frontend tidak mengatur Content-Type multipart secara manual, sehingga boundary tetap dibuat browser.

## 5. Flow authorization backend

`document_admin.require_document_admin(config, token_headers)` menjadi satu helper pemeriksaan. Middleware HTTP mengenali ketiga operasi mutation dan memanggil helper sebelum body dibaca, sebelum multipart parser, serta sebelum fungsi ingestion/replace/delete.

Urutan aktual:

```text
HTTP request / server request_id
→ Origin gate 17D
→ rate limit operasi 17D
→ require_document_admin untuk upload/replace/delete
→ filename/path dan body limits
→ parsing / endpoint existing
→ ingestion atau mutation existing
```

Rate limit ditempatkan sebelum authorization agar percobaan token salah juga dibatasi dan perilaku limiter 17D tetap konsisten. Request unauthorized di bawah quota mendapat 403; setelah quota habis dapat mendapat 429. Keduanya tidak pernah melakukan mutation. Log penolakan memakai sampling existing agar tidak membanjiri log.

Helper menggunakan **`hmac.compare_digest`** untuk membandingkan byte token, tanpa content-based short-circuit comparison. Python mencatat bahwa tipe/panjang masih dapat memengaruhi timing; ini tidak diklaim constant-time untuk keseluruhan request. Referensi: [Python hmac.compare_digest](https://docs.python.org/3/library/hmac.html#hmac.compare_digest).

## 6. Response unauthorized yang aman

Missing, wrong, empty, duplicate/oversized token, dan konfigurasi belum tersedia memakai response authorization yang sama:

```json
{
  "detail": "Anda tidak memiliki izin untuk mengubah dokumen.",
  "code": "DOCUMENT_ADMIN_REQUIRED",
  "request_id": "<server-generated-id>"
}
```

Status **HTTP 403**, dengan `X-Request-ID` yang sesuai body. Tidak mengungkap apakah server belum dikonfigurasi, apa token yang diharapkan, token yang diterima, nama user, atau detail comparison. Rate-limit/Origin/body/security response 17D tetap berlaku.

## 7. Frontend admin UX

Pada area Kelola referensi ditambahkan disclosure kecil **Akses admin dokumen**. Isinya:

- Input **type=password**, label aksesibel, autocomplete off, tanpa atribut name/value token pada HTML.
- Tombol **Gunakan token**.
- Tombol **Lupakan token**.
- Status yang menjelaskan token hanya sementara dan izin baru diperiksa ketika mutation dilakukan.

User tanpa token yang memilih Upload/Ganti/Hapus mendapat permission message. Area admin dibuka dan input difokuskan; tidak ada request mutation atau dialog destructive yang dijalankan lebih dahulu.

Gunakan token menyimpan input ke private lexical JavaScript state, langsung mengosongkan kolom password, dan meminta user mengulangi tindakan secara eksplisit. Tidak mengklaim credential sudah valid dan tidak otomatis mengulang upload/delete/replace. Karakter non-ASCII/control yang tidak dapat menjadi secret/header valid ditolak dengan pesan aman.

Sesudah token tersedia, dialog konfirmasi replace/delete 17C tetap diperlukan. Success, reset file, refresh katalog, per-item pending, dan rollback feedback existing tetap berfungsi.

## 8. Lifetime/storage credential di browser

Token disimpan hanya pada variabel memori **tab** di `documents.js`. Tidak memakai localStorage, sessionStorage, cookie, IndexedDB, chat history, DOM data attribute, atau bundled static configuration.

- Kolom password dibersihkan setelah apply, forget, dan penolakan credential.
- Tombol Lupakan token menghapus referensi credential dari state tab dan memblokir mutation selanjutnya sampai diisi ulang.
- Reload membuat state baru tanpa token; penutupan tab mengakhiri state halaman. Browser back/forward cache dapat mempertahankan halaman selama lifecycle tab, sesuai penyimpanan memori tab.
- Pada 403 authorization (atau legacy 401), frontend melupakan token, menampilkan pesan aman, membuka input, serta memulihkan controls/pending state. User dapat memasukkan token baru lalu retry eksplisit.
- Origin rejection 17D tidak dianggap sebagai bukti token salah.

Ini bukan secure enclave atau jaminan forensic memory erasure. Script berbahaya/XSS, extension, DevTools, atau password manager di browser admin dapat mengakses input/memori sesuai kemampuannya; autocomplete off bukan jaminan terhadap semua password manager. Jangan gunakan komputer/browser bersama yang tidak dipercaya.

## 9. Pemisahan public chat/catalog/PDF

`frontend/app.js` tidak diubah. Chat tetap mengirim question/history dengan Content-Type JSON tanpa admin header. Token tidak masuk conversation state, prompt, routing, retrieval, sumber, atau jawaban.

GET katalog dan PDF tidak mengirim/membutuhkan token. Health tetap `{"status":"ok"}`. Public endpoint tidak menampilkan flag secret/configuration backend. Pengujian menggunakan client tanpa header admin, termasuk saat backend secret kosong, untuk membuktikan akses public.

Pada browser yang tidak memiliki token, user tetap dapat bertanya dan membuka sumber. Disclosure admin tidak harus dibuka untuk chat.

## 10. CORS dan CSRF

CORS allowlist origin 17D dipertahankan. Hanya daftar allowed request headers ditambah `X-Admin-Token`, di samping Content-Type/Range. Tidak ada wildcard origin atau allow_credentials baru. Preflight tidak membutuhkan token, tetapi hanya origin yang diizinkan mendapat izin memakai custom header. Disallowed preflight ditolak dan actual mutation dari Origin tak diizinkan tetap diblokir.

Custom header harus disebutkan pada CORS configuration untuk request lintas origin; pengaturan origin/header mengikuti [dokumentasi FastAPI CORS](https://fastapi.tiangolo.com/tutorial/cors/).

CSRF risk lebih rendah daripada cookie authentication karena browser tidak otomatis menyisipkan secret ini; frontend harus menyediakan header eksplisit, dan browser lintas origin harus melewati preflight. Ini bukan jaminan kebal CSRF/XSS atau pengganti penjagaan token. Tidak dibuat framework CSRF atau cookie/session auth.

## 11. Rate limiting, path/body safety, dan logging

Seluruh limit 17D tetap: chat 20, upload 5, replace 5, delete 10 per IP/60 detik (configurable), body 128 KiB biasa, body upload 10 MiB + overhead 64 KiB, isi PDF 10 MiB, body receive timeout 30 detik, cache limiter bounded dan per-process.

Authorization tidak menggantikan safe filename/registry/containment/symlink checks, Content-Length/actual-byte cap, PDF validation, staging/rollback, atau no-store/range file serving. Semua jalur authorized masih diuji terhadap proteksi tersebut.

Event penolakan admin mencatat event, operation, dan request_id melalui logger 17D. Tidak ada received/expected token, header dump, body, query, credential fingerprint, atau token length di log aplikasi. Error/log success mutation tetap aman. Access logs/library di luar logger ini perlu dikonfigurasi agar tidak mendump header; token tidak boleh ditempatkan sendiri di URL/query oleh client.

## 12. Hasil automated test

**422 test PASS, 0 FAIL:**

| Suite | Jumlah |
| --- | --- |
| Python unittest discovery | 362 |
| Node frontend documents + chat/history/progress/citation | 55 |
| Mock benchmark transport historis | 5 |

Tambahan: **17 Python test** dengan subcases untuk missing/wrong/correct pada upload/replace/delete, public endpoints, fail-closed, header-only, duplicate/oversized headers, CORS, limiter setelah authorization, traversal, safe response/log/repr/assets, environment, compare_digest, dan early gate tanpa membaca body. Semua mutation positif memakai temporary PDF/Chroma dan embedding mock.

Tambahan **10 frontend test** mencakup seluruh skenario minimum: permission feedback, manual entry, header-only/no URL/body token, password/value/status/catalog aman, reload/no storage, success refresh, invalid-token cleanup (termasuk non-JSON), explicit retry, forget, dan chat public/history bebas credential.

Existing document fixtures kini memasukkan generated test admin token untuk menguji jalur authorized; tidak mematikan helper authorization. Test 17D mutation juga memakai credential test eksplisit. Quota, CORS, traversal, oversized body, rollback, PDF range, serta chat tests existing tetap dijalankan. Guard hash mengakui hanya delta HTTP/UI admin yang eksak.

Log final: [.qa_document_admin_17d1_final.log](.qa_document_admin_17d1_final.log). Receipt: [document_admin_validation_17d1.json](diagnostics/document_admin_validation_17d1.json). Percobaan frontend awal menemukan ekspektasi lama bahwa PUT tidak memiliki headers; diperbarui untuk admin header tanpa Content-Type multipart. Nilai mock pada diagnostic failure awal telah direduksi; hasil final lulus.

## 13. Browser QA dan credential leakage audit

QA Chrome memakai server sementara yang **sengaja tidak memiliki admin secret**. Tidak ada kemungkinan positive mutation terhadap corpus aktif. Request chat dan success mutation UI dimock; real health/authorization/preflight diperiksa tanpa model.

| Pemeriksaan | Hasil |
| --- | --- |
| Mobile 375 × 812 | Body scrollWidth 375; kontrol token/tombol membungkus, tanpa overflow horizontal yang teramati |
| Desktop 1280 × 960 | Body scrollWidth 1280; admin section berada dalam panel existing |
| Missing token | 0 mutation request dari UI; permission message dan fokus input password |
| Apply | Password dikosongkan; token tidak muncul pada teks halaman |
| Mock 403 | Token dilupakan; upload/chat controls kembali aktif |
| Explicit retry | Header hadir, multipart hanya file, success/reset/catalog refresh berjalan |
| Chat sesudah forget | Tidak ada admin header; payload hanya question/history |
| Reload | Password kosong, forget disabled, tidak ada token pada localStorage/sessionStorage |
| Backend unconfigured nyata | HTTP 403 dengan pesan permission aman |
| Preflight HTTP nyata | 200, allowed origin port QA dan X-Admin-Token diizinkan |
| CSP | Tidak ada violation teramati pada flow UI mobile yang dipantau |

Synthetic same-origin JavaScript OPTIONS sempat tidak menjadi preflight CORS (browser membatasi header preflight buatan); hasil CORS diverifikasi ulang memakai HTTP Origin/Access-Control-Request yang benar. Ini bukan perubahan CORS atau workaround wildcard.

Scanner memeriksa nilai credential terkonfigurasi dari environment lokal hanya di memori terhadap source/frontend/HTML/report/log/JSON/text artifacts. **0 kecocokan secret terkonfigurasi** di luar environment file. Tidak mencetak nilai atau menyimpannya dalam receipt/screenshot. `.env` tetap ignored dan identik dengan sebelum tahap ini.

Bukti browser hanya menyimpan boolean/metadata, bukan header values: [document_admin_browser_17d1.json](diagnostics/document_admin_browser_17d1.json). Server QA dan tab isolated sudah ditutup. Beberapa reload membaca katalog aktif secara read-only; tidak ada mutation/indexing/model call.

## 14. File baru/diubah

| File | Perubahan |
| --- | --- |
| `document_admin.py` (baru) | Config secret terpisah, header/message constants, centralized authorization/compare_digest |
| `api.py` | Inisialisasi config admin saat startup |
| `security.py` | Gate mutation sebelum body/endpoint; allow custom header pada CORS |
| `frontend/documents.js` | Private tab credential, manual apply/forget, permission handling, mutation header |
| `frontend/index.html` | Disclosure/form password admin sederhana |
| `frontend/style.css` | Style kontrol admin yang mengikuti tema existing dan responsive wrapping |
| `test_document_admin_17d1.py` (baru) | Authorization/public/security tests dengan credential test acak |
| `test_document_upload.py`, `test_security_17d.py` | Fixture/jalur mutation authorized tanpa melemahkan proteksi |
| `test_api.py`, `test_twohop_expansion.py` | Exact approved delta untuk historical integrity guards |
| `test_frontend_documents.cjs`, `test_frontend_history.cjs` | Admin UX/header/lifetime dan public chat tests |
| `diagnostics/check_document_admin_17d1.py` (baru) | Full regression, credential scan, read-only integrity, mode integrity-only |
| `diagnostics/document_admin_preflight_17d1.json`, `document_admin_delta_17d1.json`, `document_admin_validation_17d1.json`, `document_admin_browser_17d1.json` (baru) | Bukti before/after/test/integrity/browser |
| `.qa_document_admin_17d1_*` dan laporan ini (baru) | Diagnostic/test logs dan dokumentasi |

Tidak ada dependency baru. `.env`, `.gitignore`, requirements, ingestion, helper PDF, `frontend/app.js`, dan semua file algoritma RAG tidak diubah.

## 15. RAG/database/historical integrity

Seluruh check final true: logical database, PDF, historical files, backups, harness, dataset, scorer, approved production delta, semua file existing di luar izin, helper adaptive budget, dan hasil resmi 17C-1. Historical benchmark/manifest termasuk 16E/16F-B/17C-1 tidak ditimpa.

Corpus tetap **10 PDF, 40 halaman, 80 record, 80 embedding, dimensi 1024**, 80 ID unik, fresh chunk match. Logical fingerprint tetap:

```text
0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683
```

Pemeriksaan membandingkan seluruh ID/teks/metadata/vector, bukan hanya jumlah record. Perubahan byte internal storage Chroma akibat pemeriksaan yang mencakup pembacaan dicatat terpisah pada receipt; tidak diklaim seluruh file database fisik identik dan penyebab internal pastinya tidak dibuktikan. Tidak dilakukan ingestion/re-index/mutation corpus aktif.

Qwen default, embedding, adaptive budget **384/768/1024**, auxiliary **256/192/256**, timeout generation **300 detik**, Top K, ±2 expansion, router/rewriter, prompts, verifier, selector, citation, dataset, dan scorer tetap. Benchmark 17C-1 **34/55** dipertahankan sebagai artifact, dengan 16F-B **35/55** sebagai pembanding. Tidak ada skor kualitas baru.

## 16. Setup development dan pengujian manual

1. Isi secret acak kuat milik sendiri pada `.env` lokal yang sudah di-ignore, atau set process environment. Jangan memakai placeholder di bawah sebagai secret sebenarnya dan jangan commit/share nilainya.

```dotenv
DOCUMENT_ADMIN_TOKEN=<set-a-strong-random-secret>
```

2. Jalankan dari workspace, menggunakan `--env-file` bila memilih `.env`. Aplikasi tidak membaca file `.env` secara otomatis tanpa loader/flag ini.

```powershell
python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers
```

3. Buka `http://127.0.0.1:8000`. Chat/katalog/sumber langsung dapat dipakai. Untuk mutation, buka **Akses admin dokumen**, masukkan secret yang sama, tekan **Gunakan token**, lalu lakukan Upload/Ganti/Hapus seperti sebelumnya. Approval credential terjadi pada request mutation, bukan saat menekan Gunakan token.
4. Untuk menguji mutation manual tanpa mengubah baseline resmi, gunakan salinan workspace/corpus uji. Coba missing/wrong/correct token, Batal pada dialog, success/rollback feedback, tombol Lupakan token, lalu reload. Periksa request di DevTools hanya bila aman; jangan mengekspor HAR/screenshot yang berisi header credential.
5. Jika secret belum diset, mutation tetap ditolak 403. Rotasi secret membutuhkan restart backend dan input ulang di tab admin.

Perubahan origin/port mengikuti `ALLOWED_ORIGINS` 17D; custom header sudah didukung tanpa wildcard. Untuk mengulang test offline dan integrity:

```powershell
python diagnostics/check_document_admin_17d1.py
```

Untuk pemeriksaan integrity/credential tanpa mengulang tests yang sudah lulus:

```powershell
python diagnostics/check_document_admin_17d1.py --integrity-only
```

## 17. Known limitations dan deployment

- Single shared admin token cocok untuk prototype, internal tool, atau single-admin demo. Semua pemegang token mendapat tiga izin mutation yang sama; tidak ada audit per-user, granular permissions, atau revocation individual.
- Secret tidak memiliki expiry otomatis. Rotasi mengganti semua pemegang sekaligus dan memerlukan restart. Jangan gunakan token lemah/berulang lintas aplikasi.
- Public documents/catalog/PDF tetap dapat dibaca tanpa token. Proteksi mutation ini tidak membuat isi knowledge base menjadi confidential/private.
- Tab-memory menghindari penyimpanan browser permanen oleh aplikasi, tetapi tidak melindungi dari browser admin/XSS/extension yang sudah dikompromikan. Forget menghapus referensi aplikasi, bukan secure memory wipe.
- Header token pada HTTP tidak terenkripsi. Gunakan development loopback sebagaimana command; sebelum akses publik/network, rencanakan transport HTTPS dan penjagaan secret pada tahap deployment terpisah. Tidak diimplementasikan HTTPS/reverse proxy sekarang.
- Limiter tetap per-process, bukan distributed quota; restart menghapus counter. Origin gate/CORS/explicit header mengurangi risiko browser lintas situs tetapi client non-browser dengan token valid tetap berwenang.
- Ingestion rollback tetap best effort lintas filesystem/Chroma; tidak ditambah transaksi/crash recovery baru. Keterbatasan resource PDF dan access logging 17D tetap berlaku.
- Sebelum multi-admin/enterprise, evaluasi identitas, permissions, audit attribution, transport, dan secret rotation/management sesuai kebutuhan nyata. Tidak dibuat login/JWT/OAuth/RBAC/session/password database, Redis, cloud, atau secrets manager pada tahap ini.

Tahap 17D-1 selesai dan **STOP**. Menunggu persetujuan untuk tahap selanjutnya.
