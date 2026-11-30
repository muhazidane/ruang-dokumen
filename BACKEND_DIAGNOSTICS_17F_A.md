# Tahap 17F-A — Backend Quality & Diagnostics

Status: **SELESAI**. Target project sekarang **portfolio / local demo / showcase arsitektur backend + frontend + RAG**. Tidak melanjutkan rencana cloud, VPS, domain, hosting, Docker atau public deployment. Template deployment lama dibiarkan sebagai artifact; tidak diaktifkan atau diubah.

Hasil: **485 automated tests PASS / 0 FAIL** (424 Python, 56 frontend, 5 transport). Tidak ada live/paid model call atau quality benchmark. RAG decisions/payload/prompt/model/budget tetap; active PDF/Chroma byte-identical dan logical fingerprint cocok.

## 1. Tujuan diagnostics

Menjawab secara aman: request lama di tahap mana, route apa yang dipilih, jumlah primary/context chunks, configured budget versus actual output tokens, verifier/revision dijalankan atau dilewati, serta evidence normal/fallback/kosong. Diagnostics hanya mengamati panggilan existing: tidak menambahkan model call, retrieval, retry, prompt input, database write atau keputusan QC baru.

Tidak ada panel frontend baru. API success body `/chat` tetap `{answer, sources}`. Informasi internal disimpan sebagai metadata per request dan satu snapshot memory untuk local developer mode, bukan analytics database.

## 2. Request ID flow

`security.BasicSecurityMiddleware` membuat satu UUID hex per HTTP request, mengabaikan incoming X-Request-ID, menaruhnya pada request state dan `REQUEST_ID` ContextVar. ID itu dipakai route/error/log/trace; middleware memasangnya pada **semua** response headers, termasuk success `/chat`, `/health`, `/ready`, documents, static assets, penolakan security dan error.

Bug yang ditemukan: `api.document_response()` sebelumnya membuat ID baru sendiri, sehingga log/body dokumen berbeda dengan ID middleware. Sekarang ia memakai `REQUEST_ID` existing; UUID fallback hanya untuk helper yang dipanggil di luar HTTP context. Header dan safe error body konsisten. Document logging tetap menyamarkan payload seperti sebelumnya.

GET `/diagnostics/last-chat` mempunyai request ID GET-nya sendiri; `trace.request_id` di body mengacu ke **chat sebelumnya**. Untuk korelasi UI kelak, cocokkan trace ID dengan **header POST /chat**, bukan header GET diagnostics.

## 3. Trace architecture

Modul terpusat: `backend_diagnostics.py`.

- `ChatDiagnosticTrace`: metadata, bounded model-call/error arrays, stage timing dan snapshot.
- `ACTIVE_TRACE` ContextVar: request ASGI memiliki trace sendiri; sync thread pool mendapat context copy yang menunjuk objek request tersebut. Tidak ada global in-progress trace bersama.
- `observe()`: memanggil fungsi existing tepat sekali, meneruskan argumen/result/exception, lalu mencatat elapsed dan metadata whitelist.
- `quality_callback()`: mengamati actual verifier/revision callback; tidak mengubah heuristik/validasi/fallback di verifier.
- `record_model_response()`: membaca metadata response Ollama yang **sudah** diterima; tidak meminta token count terpisah.
- `LastChatStore`: lock + defensive copies, kapasitas **satu completed trace**, dipublish sesudah request selesai, bukan saat masih berjalan.

Snapshot terakhir berarti **request chat terakhir yang selesai**, termasuk busy/failed request; bukan request terakhir yang mulai dan bukan selalu chat sukses terakhir. Kalau dua request overlap, snapshot request yang selesai cepat dapat tampil sementara request lain masih berjalan; ketika request lain selesai, snapshot diganti secara atomic. Trace masing-masing tetap terisolasi.

ContextVars selalu di-reset pada akhirnya. Lifespan baru mereset store. Dengan feature flag mati, metadata request tetap dipakai untuk safe logging tetapi tidak disimpan sebagai last-chat. Tidak ada persistensi trace otomatis di filesystem atau DB.

## 4. Timing stages

Clock: `perf_counter`, elapsed milliseconds dibulatkan tiga desimal. Key timing hanya muncul jika fungsi/callback tersebut dipanggil; tidak menambahkan nol untuk stage model yang skipped.

| Key `timing_ms` | Yang diukur |
|---|---|
| `storage` | Buka collection existing pada API; tidak menambah pembacaan baru |
| `query_preparation` | Heuristik/history preparation existing; bisa terjadi tanpa rewrite model |
| `rewrite` | Actual rewrite model callback, termasuk retry existing; dijumlahkan bila beberapa attempt |
| `routing` | Classifier existing |
| `overview` | Katalog deterministik, hanya jalur overview |
| `retrieval` | Embedding query + retrieval existing; multi-topic mencakup panggilan berurutan yang sudah ada |
| `context` | Same-page expansion existing |
| `context_preparation` | Formatting context; tambahan grouping multi-topic bila terjadi |
| `generation` | Actual draft generation |
| `quality_control` | Fungsi pemeriksaan existing termasuk heuristik, validation, callback dan fallback |
| `verification` | Actual verifier callback; absent saat skipped |
| `revision` | Actual revision callback; absent jika tidak diminta |
| `evidence` | Selector + validation/fallback existing |
| `evidence_request` | Model callback selector, hanya bila dipanggil |
| `finalization` | Pembuatan API ChatResponse/Pydantic existing |
| `total` | Dari middleware mulai sampai aplikasi menyelesaikan response send, termasuk body processing dan overhead HTTP aplikasi |

**Timing bersarang/inclusive, bukan komponen yang semuanya boleh dijumlahkan.** Contoh: `quality_control` mencakup `verification`/`revision`, dan `evidence` mencakup `evidence_request`. Waktu model request dapat termasuk load/queue/transport; bukan decode-only latency. `total` bukan browser round-trip dan tidak mencakup seluruh antrean socket sebelum ASGI.

Overview tidak memiliki retrieval/generation/evidence model timing. Empty context tidak membuat timing generation palsu. `query_preparation` dan `quality_control` tetap bisa berisi elapsed kecil ketika heuristik memilih skip, sementara `rewrite`/`verification` model timing tetap absent. Budget belum diketahui/null berbeda dari output token nol.

## 5. Structured logging

Logger terpisah `ruang_dokumen.diagnostics`, JSON ke stderr console, tanpa duplicate propagation ke logger Uvicorn. Default INFO:

- `chat_started`: request_id, tanpa question/body.
- `chat_completed` / `chat_failed`: satu bounded metadata summary + timing seluruh tahap.
- `request_completed`: endpoint non-chat, fixed operation label (`health`, `ready`, `documents`, `diagnostics`, `other`), request_id, status, elapsed; tidak memakai raw URL/query string/filename.

Tidak membuat log per token atau JSON per chunk. Detail route/retrieval/QC ada pada summary akhir sehingga tidak perlu sederet event INFO tambahan. Log error/security/document existing dipertahankan; request ID sekarang dapat dikorelasikan. Tidak menyalin exception message ke trace; developer tetap memperoleh tipe error, layer dan code.

Safe metadata logging aktif normal, termasuk ketika endpoint developer dinonaktifkan. Logger ini bukan penyimpanan analytics; jika operator mengalihkan stderr ke file, retention file menjadi tanggung jawab operator. Tidak ada raw query logging baru atau mode full-context baru.

## 6. Error classification

`classify_error(stage, error, code)` menyatukan label internal, sementara status/code/detail user-facing existing dipertahankan.

| Category | Makna |
|---|---|
| `AI_UNAVAILABLE` | Transport/model dependency HTTP/connection/timeout atau code AI existing |
| `SERVICE_BUSY` | Guard chat penuh, tetap safe503 + Retry-After |
| `INVALID_REQUEST` | Validation/security rejection; HTTP status dan external code tetap spesifik |
| `RETRIEVAL_FAILURE` | Storage/retrieval/context layer atau Chroma unavailable |
| `GENERATION_FAILURE` | Rewrite/generation/revision failure non-transport |
| `VERIFICATION_FAILURE` | Verifier invalid/failed, termasuk recovered fallback |
| `EVIDENCE_FAILURE` | Selector invalid/failed, termasuk recovered fallback |
| `DOCUMENT_ERROR` | Document operation boundary; ditambahkan sebagai kategori pada log existing |
| `INTERNAL_ERROR` | Unexpected uncaught HTTP failure |

Trace `errors` memuat kategori, stage, tipe exception bila tersedia dan `recovered`; tidak mengandung message/stack/payload. `failure` adalah kegagalan request HTTP, sedangkan `errors` dapat mencatat auxiliary error yang dipulihkan. Verifier invalid atau selector fallback **bukan** otomatis HTTP failure: draft/fallback existing tetap digunakan. Request bisa HTTP200 dengan recovered error metadata. Transport failure dapat memiliki category AI_UNAVAILABLE dan stage retrieval/verification; stage menunjukkan tempat terjadinya, category menunjukkan jenis gangguan.

## 7. Diagnostic endpoints

| Endpoint | Behavior |
|---|---|
| `GET /health` | Liveness existing; tanpa dependency check |
| `GET /ready` | Readiness existing; tidak berubah |
| `GET /diagnostics/runtime` | Feature flag + loopback required. Best-effort status/config aman, GET Ollama tags, existing Chroma count/metadata dan satu embedding untuk dimension saja |
| `GET /diagnostics/last-chat` | Feature flag + loopback required. `{"trace": null}` sebelum ada chat; setelahnya satu safe completed snapshot |

Developer endpoints disembunyikan dari OpenAPI schema. Ketika disabled atau peer bukan loopback:404, tanpa inspection/model/DB read. GET runtime mengembalikan200 dengan dependency booleans/counts null bila inspeksi gagal; ia bukan readiness tambahan dan tidak mengganti safe503 `/ready`.

Metadata Ollama dibaca maksimal1MiB dengan timeout3detik, **GET saja**, tidak generation/embed. Chroma runtime inspection hanya saat endpoint developer tersebut diminta, **bukan tiap chat**. Count dokumen berasal dari metadata; dimension dari satu vector yang langsung dilepas setelah mengambil len, tidak dimasukkan response/trace/log. Counts bersifat best-effort saat operasi bersamaan, bukan transaksi lintas dependency. SDK Chroma read dapat mengubah internal storage; untuk audit byte-identical jangan memanggil endpoint ini pada active DB, gunakan copy seperti integrity check tahap ini.

## 8. Feature flag dan cara menjalankan local demo

`ENABLE_DIAGNOSTICS=false` default. Hanya `true`/`false` case-insensitive yang diterima; nilai lain menghasilkan config error tanpa mengulang raw value. Dibaca saat import/startup seperti config existing; ubah lalu restart untuk menerapkan. Tidak menyentuh `.env` lokal atau template deployment lama.

Contoh manual PowerShell untuk **local portfolio demo**, tidak dijalankan sebagai service dalam tahap ini:

```powershell
$env:ENABLE_DIAGNOSTICS = "true"
python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Buka `http://127.0.0.1:8000/diagnostics/runtime` atau `/diagnostics/last-chat`. Chat manual biasa akan memakai model existing dan menghasilkan trace; pada pekerjaan ini **tidak ada live chat inference**. Untuk mematikan, set flagfalse lalu restart. Loopback guard memeriksa actual ASGI peer, tidak membaca X-Forwarded-For sendiri. Jangan bind demo ke public network, trust arbitrary proxy header, atau menganggap feature flag sebagai autentikasi multi-user.

## 9. Safe fields

request_id, HTTP status, query character count, rewriting used/attempt count/fallback, route enum, recognized topic labels dari vocabulary router, topic/subquery count, primary/context/source counts, configured budget, model name fixed, integer token counts, whitelisted done_reason, QC/revision/evidence states, timing, error categories/type.

`context.source_count` berarti **jumlah filename unik dalam context**, bukan jumlah file+page citation. Unknown token metadata dihilangkan, bukan diisi angka asumsi. `route.topics` hanya label yang terdaftar pada router, tidak raw subquery/user input.

## 10. Fields yang sengaja tidak disimpan

Tidak ada original/rewritten question text, conversation history, draft/final answer text, prompt/system instruction contents, full context/chunk text, evidence excerpt, raw PDF, embeddings, token/API key, admin credential, filesystem absolute path, Ollama base URL, complete environment atau raw exception message di trace.

Tidak menambahkan query hash karena belum ada kebutuhan korelasi yang mengharuskan fingerprint konten. Jawaban dan citations tentu tetap dikirim melalui API normal kepada user; yang dibatasi adalah logging/diagnostic storage tambahan. Existing CLI `--debug`/RAG_DEBUG memang explicit local mode yang bisa menampilkan query/context; API tetap debug=False, dan trace tidak menyimpan keluaran debug CLI.

## 11. Retrieval metadata

Safe default **counts only**: primary merged chunks, expanded context chunks dan unique source count. Tidak menyalin chunk IDs, filename/page/distance ke last trace. Pilihan ini mengurangi document/query leakage dan cukup untuk menunjukkan ukuran alur pipeline pada panel tahap17F-D nanti. Tidak memodifikasi hasil retrieval/citation yang sebenarnya atau memanggil collection scan tambahan per chat.

Multi-topic count adalah hasil merged/dedup retrieval existing, bukan jumlah perkalian Top K yang diasumsikan. Context count diambil dari actual expanded result, bukan dihitung sebagai selalu primary+4. Context expansion±2, limit existing dan Top K tetap.

## 12. Model/token metadata

`generation.budget` adalah actual configured generation/revision cap dari `budget_generation`, bukan jumlah output yang pasti dipakai. `eval_count`, `prompt_eval_count`, `done_reason` dibaca dari response existing setelah diterima, sebelum validasi output; `length` tetap tercatat ketika existing generation kemudian menolak output terpotong.

`model_calls` menyimpan maksimal16metadata call: phase, model, configured budget, optional token counts/done_reason. Rewrite/retry yang terjadi diberi phase rewrite walau transport existing memakai default generation ContextVar; tidak mengubah payload transport untuk pelabelan. Token metadata tidak tersedia -> field absent. Angka sintetis di mock smoke bukan pemakaian token model yang benar-benar dijalankan.

Tidak menambah request `/api/show`/tokenizer/inference, tidak mencatat hidden thinking dan tidak mengubah generation usage existing yang dipakai benchmark. Model tetapqwen3:4b-instruct untuk generation/auxiliary danqwen3-embedding:0.6b untuk embedding.

## 13. Verifier/evidence visibility

Verifier: `not_run` jika belum mencapai QC, `skipped` bila heuristik existing melewati, `pass`, `revise`, `invalid`/fallback, atau `failed` untuk exception di boundary. Revision memiliki status sendiri dan `revision_used` dari actual result; gagal revision tetap memakai draft sesuai kode lama, tanpa call tambahan.

Evidence: `selected`, `fallback`, `empty`, `failed`, `not_run`; overview mendapat `not_applicable` karena source katalog bukan factual evidence. Candidate/selected counts diambil dari existing citation trace. Fallback tidak diputuskan oleh instrumentation dan tidak dihitung sebagai pemilihan normal. Error strings existing di return internal selector tidak disalin.

## 14. Performance overhead

Hanya monotonic timestamps, scalar/count extraction dari objek yang sudah ada, bounded arrays, satu JSON summary, dan satu defensive snapshot bila flag aktif. Tidak serialize full context/embeddings, menulis huge per-token JSON, scan database setiap chat, atau menambah LLM call. Tidak ada background queue/exporter/analytics persistence.

Wrapper mengembalikan result dan meneruskan exception existing; capture/logger/store failures ditangani supaya observability sink tidak mengubah HTTP behavior. Wall-clock overhead tidak dibenchmark di tahap ini; tidak mengklaim overheadnol atau quality/latency improvement. Timing nested tidak dijumlahkan secara keliru.

## 15. Automated tests dan local diagnostic smoke

**485 PASS / 0 FAIL**: 424 Python, 56 frontend, 5 historical transport. Tambahan **32 tests Python** dibanding baseline 453; frontend tidak diubah. Evidence:

- `diagnostics/backend_diagnostics_17f_a_regression.log`
- `diagnostics/backend_diagnostics_17f_a_frontend.log`
- `diagnostics/backend_diagnostics_17f_a_transport.log`

New suite `test_backend_diagnostics_17f_a.py` mencakup successful/error request IDs, total/generation/conditional timing, rewrite/route/counts, budget/usage, skip/pass/revise/invalid/fallback states, truncated output, no fake token values, privacy, disabled/local/remote endpoint behavior, last-trace bound/copy/reset, concurrent completion ordering, failure sink isolation dan unchanged AI_UNAVAILABLE/SERVICE_BUSY contracts. Existing admin/body/quota/CORS/PDF Range/upload/replace/delete/rollback/RAG suites tetap pass.

Mock smoke: `python diagnostics/smoke_backend_17f_a.py`, hasil `diagnostics/backend_diagnostics_17f_a_smoke.json`. In-process TestClient, fake collection/model responses; tidak membuka socket server atau active Chroma. Response200, trace ID cocok, generation budget384/output fixture12tokens, verifier skipped tanpa verification timing. Timing beberapa millisecond adalah **mock execution**, bukan model latency atau benchmark kualitas.

Regressions hash historis awal mendeteksi perubahan terotorisasi. Ditambahkan provenance delta baru, bukan mengedit dataset/scorer/manifest hasil benchmark lama atau menghapus assertions. Pemeriksaan AST terpisah menghapus **hanya hook observasi** dan membuktikan seluruh source RAG semantik kembali ke baseline sebelum17F-A; packaging guard sebelumnya tetap membuktikan config-only delta tahap17E-B.

## 16. Files changed / added

Production existing berubah:

- `api.py`: local diagnostic routes, canonical document request ID, metadata finalization/storage hooks dan internal error label.
- `security.py`: ContextVar request lifecycle, metadata trace completion/publish, canonical header dan generic safe request log.
- `rag_chat.py`: observation wrappers/callback adapters dan metadata response hook; tidak mengubah RAG logic.
- `runtime_config.py`: ENABLE_DIAGNOSTICS defaultfalse/validation.

Production baru: `backend_diagnostics.py`.

Tests baru: `test_backend_diagnostics_17f_a.py`. Existing `test_api.py`, `test_twohop_expansion.py`, `test_production_packaging_17e_b.py` hanya memperpanjang explicit provenance/AST guards untuk observability delta. Tidak mengubah test expected quality.

Diagnostic artifacts baru: before/delta/validation JSON, before-RAG source snapshot untuk integrity proof, `verify_observation_17f_a.py`, `smoke_backend_17f_a.py`, `check_backend_17f_a.py`, smoke JSON dan test logs. Snapshot source berisi kode/prompt statis yang memang sudah ada pada repo, bukan capture request prompt/context. Report ini ditambahkan. Requirements, frontend, deployment templates, ingestion/lifecycle dan frozen algorithm modules tidak berubah.

## 17. Security/privacy considerations

Developer endpoint adalah local opt-in, tidak menggunakan admin token sebagai read authorization baru. Local processes yang dapat mengakses loopback dapat melihat metadata ketika flag aktif; ini bukan desain isolasi multi-user. Tidak menyimpan percakapan untuk analytics. Disabled endpoint tidak menjalankan dependency inspection. Store memory tidak dibackup/dipersist dan hilang saat restart.

Normal logs tidak mencatat query/body/history/token; route topic labels dan counts masih metadata yang harus diperlakukan bijak bila console log disimpan. Tidak ada attempt otomatis mem-filter raw text dengan regex lalu menganggapnya aman: yang disimpan berasal dari whitelist field/enum/count. Secret scan konfigurasi lokal:0match. Log document safe filename/stack existing tetap developer-oriented dan tidak diekspos lewat endpoint baru.

## 18. Example diagnostic trace

Contoh **fixture mock** dari smoke; timing nyata untuk operasi mock ada pada artifact, sengaja tidak dicetak sebagai angka representatif model di sini:

```json
{
  "request_id": "<chat-generated-uuid>",
  "status": "completed",
  "query_chars": 25,
  "rewrite": {"used": false, "attempts": 0, "fallback_used": false},
  "route": {"query_type": "single_topic", "topics": ["cuti"], "topic_count": 1, "subquery_count": 1},
  "retrieval": {"primary_chunks": 1},
  "context": {"chunks": 1, "source_count": 1},
  "generation": {"status": "completed", "model": "qwen3:4b-instruct", "budget": 384, "eval_count": 12, "prompt_eval_count": 123, "done_reason": "stop"},
  "verification": {"status": "skipped", "required": false, "revision_used": false},
  "revision": {"status": "not_run"},
  "evidence": {"status": "selected", "candidates": 1, "selected": 1, "fallback_used": false},
  "errors": [],
  "http_status": 200
}
```

Actual response juga mempunyai `timing_ms` dan `model_calls`; bukan string/angka placeholder. JSON di atas adalah subset ilustrasi, bukan schema yang menghilangkan timing pada implementation. Contoh runtime response menyediakan app_initialized, diagnostics_enabled, model names, availability flags, document/vector counts/dimension, maxConcurrent1 dan adaptive budgets; tidak ada absolute paths/env dump.

## 19. Cara frontend17F-D dapat memakai backend ini

Kelak, setelah POST/chat selesai, simpan X-Request-ID chat dan ambil `/diagnostics/last-chat` pada local developer mode. Render urutan Question(length saja)→Rewrite→Router→Retrieval→Context→Generation→Verification/Revision→Evidence→Answer(status saja) dari metadata, bedakan skipped/not_run/fallback/failed dan timing absent dari nol.

Cocokkan trace.request_id dengan chat header. Jika tidak cocok karena request lain selesai terakhir, jangan menempelkan trace tersebut pada jawaban yang salah; tampilkan sebagai last global trace atau unavailable. Endpoint bukan history lookup/per-user store. Tidak polling cepat, tidak mengubah user answer/citation/history dari trace. GET runtime bisa dipakai untuk panel dependency atas permintaan eksplisit. **Tidak mengimplementasikan frontend/panel sekarang.**

## 20. Integrity evidence dan stop

Receipt: `diagnostics/backend_diagnostics_17f_a_validation.json`. Preflight mencakup305file existing (cache/OS metadata dikecualikan); hanya7file existing terotorisasi berubah, termasuk3test/provenance files. Seluruh file existing lainnya identik, termasuk `.env`, semua frontend, templates/report deployment, ingestion, embedding/chunking/router/rewriter/context expansion/verifier/selector/generation budget modules, dataset/scorer/evaluation/historical artifacts.

Kelima file active Chroma dan10PDF **byte-identical**. Logical check hanya membuka **temporary copy** melalui SDK, membandingkan text/metadata terhadap extracted/chunked PDF copy tanpa embedding/reindex:

- 10 PDF / 40 pages / 80 records / 80 embeddings / dimensi 1024 / 80 unique IDs.
- Fingerprint **`0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`**, unchanged.
- RAG AST tanpa observability hooks identik dengan before source; actual default payloads/results sama pada mock on/off test.
- Model, prompt, temperature/think, Top K, context ±2, adaptive 384/768/1024 dan auxiliary 256/192/256 tetap.
- Tidak ada live/paid inference, benchmark, deployment atau cloud action.

**STOP setelah17F-A. Tidak lanjut frontend atau tahap17F-B tanpa persetujuan berikutnya.**
