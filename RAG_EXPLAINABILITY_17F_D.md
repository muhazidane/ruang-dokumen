# Tahap 17F-D — RAG Explainability / Demo Panel

Tanggal: 22 Oktober 2026. Target: **local portfolio/demo application**.

Status: **selesai — 554 automated tests PASS, 0 FAIL** (424 Python, 125 frontend, 5 transport). Baseline 521 tetap lulus; tambahan 33 tes frontend. **Backend production tidak diubah.** Tidak ada inference, benchmark, re-index, atau mutation KB aktif.

## 1. Goal

Panel menjelaskan proses sebuah jawaban dari metadata diagnostics 17F-A yang sudah dihasilkan backend. Panel tidak menjalankan model, rewriting, routing, retrieval, verifier, revision, atau selector ulang. Tidak merekonstruksi trace dengan membaca conversation/citation/Chroma.

## 2. Panel design

Kontrol sekunder **“Lihat proses RAG”** berada pada heading area chat dan merujuk jawaban terakhir pada conversation yang dipilih. Badge “Demo RAG” muncul sesudah availability terkonfirmasi. Drawer modal native di kanan mengikuti palette kertas/hijau, typography serif, border, spacing, dan focus style 17F-B. Jawaban/citation tetap terlihat di belakang drawer pada desktop.

Header/Tutup tetap terlihat; isi panel mempunyai scroll sendiri. Tidak ada chart library, pie chart, streaming, dashboard monitoring, atau raw JSON view. Modal tidak menjadi bagian dari conversation message/history.

## 3. Diagnostics availability dan fetch strategy

Backend tetap membutuhkan `ENABLE_DIAGNOSTICS=true` dan loopback client; default disabled/remote404 tidak diubah. Tidak ada request diagnostics pada page load, restore, switch, atau submit chat.

Saat jawaban sukses memiliki request ID, kontrol dapat dipakai untuk **pemeriksaan availability pertama**. Klik pertama mengambil runtime;404 menyembunyikan entry/badge dan menampilkan “Mode demo RAG tidak aktif.” pada panel. Ini trade-off yang disengaja: availability belum diketahui sebelum user memilih membuka detail, tanpa startup probe/polling. Jawaban tanpa ID atau hasil restore mempunyai kontrol disabled; empty chat menyembunyikannya.

Runtime valid di-cache selama tab session, dan runtime request yang sedang berjalan dapat dipakai bersama. Cache tidak disimpan persistent. Last-chat **selalu dibaca ulang saat detail dibuka**, bukan memakai historical trace cache. Kegagalan runtime sementara tidak dicache sebagai data sukses; user dapat mencoba lagi dengan membuka ulang panel. Tidak ada timer, polling, atau retry loop otomatis.

## 4. Runtime vs last-chat

`GET /diagnostics/runtime` mengembalikan metadata sistem: model generation/embedding, Ollama reachable, required-model confirmation, Chroma accessible, jumlah dokumen/records/dimensi, concurrent-chat limit, dan adaptive budgets. UI menampilkan ini di disclosure **“Runtime · pemeriksaan terpisah”**.

Caption menjelaskan bahwa data adalah snapshot pemeriksaan pertama pada tab, bukan status live yang diperbarui otomatis dan bukan trace jawaban. Runtime endpoint existing melakukan `/api/tags` dan pembacaan metadata/count/dimensi collection; tidak melakukan inference/retrieval. Frontend tidak menambah pembacaan Chroma untuk memperoleh isi sumber atau merekonstruksi trace.

`GET /diagnostics/last-chat` mengembalikan `{"trace": ...}` atau `{"trace": null}`: satu completed snapshot global di memori backend. Trace ini berbeda dari snapshot runtime. Tidak menganggap generation model pada runtime sebagai bukti sebuah request telah menjalankan generation.

## 5. Request ID association

App membaca **hanya header `X-Request-ID`** pada respons chat sukses, bukan seluruh headers atau request ID dari body. Nilai harus berbentuk 32 hex sesuai UUID middleware existing. Binding `conversationId/messageId → requestId` disimpan di Map memori tab, maksimum 200 binding.

Saat panel dibuka, latest trace harus memiliki ID yang **persis sama** dengan binding jawaban yang dipilih. Mismatch menampilkan “Detail proses untuk jawaban ini tidak tersedia. Trace terakhir pada runtime ini milik request lain.” Seluruh bagian trace tidak dirender, termasuk ID/angka milik request lain. Runtime tetap terpisah.

Asosiasi diperbarui ke jawaban terbaru sebelum pemrosesan header opsional, sehingga missing/invalid metadata tidak meninggalkan kontrol yang menunjuk jawaban sebelumnya. Diagnostics setup/read/render failure tidak mengubah chat success/error contract.

## 6. Pipeline visualization

Daftar tahap memakai teks status, bukan warna saja: Rewrite, Routing, Retrieval, Context, Generation, Verification, optional Revision, Evidence, Answer. Routing/retrieval/context tidak dimunculkan sebagai tahap berjalan tanpa metadata/timing yang relevan. Overview, misalnya, dapat menampilkan generation/verification dilewati dan evidence tidak berlaku, tanpa menciptakan primary/context count.

`not_run` dibedakan dari `skipped`; `completed`, `pass`, `revise`, `invalid`, `failed`, `fallback`, `empty`, `not_applicable` mengikuti metadata aktual. Metadata yang tidak tercatat memakai “—”/“Tidak tercatat”, bukan asumsi sukses atau angka nol. Request summary tidak menampilkan pertanyaan asli/standalone query, karena trace sengaja tidak menyimpannya.

## 7. Routing display

Menampilkan `route.query_type`, known topics, `subquery_count`, serta `rewrite.used`. Nilai yang hilang tidak diisi dari conversation. Topics dibatasi ke enum router yang ada; UI whitelist tidak mengubah logic router. Tidak menampilkan full original/rewritten query atau sub-query text.

## 8. Retrieval display dan source limitation

Field aktual yang tersedia adalah `retrieval.primary_chunks`, `context.chunks`, dan `context.source_count`. Context count ditandai sebagai count **tercatat pada tahap context**, tidak diklaim sebagai jumlah token prompt atau jumlah expansion saja.

Audit `backend_diagnostics.py` memastikan **filename, halaman, chunk ID, dan similarity distance tidak terdapat pada trace 17F-A**. Panel menyatakan keterbatasan ini; tidak mengambil nama sumber dari citation lalu mengklaimnya sebagai retrieval trace. Tidak ada request source/detail/retrieval tambahan. Citation jawaban tetap menjadi tempat untuk melihat file/halaman dan membuka PDF.

Tidak ada perubahan backend untuk menambah fields; frontend menyesuaikan schema aktual. Test source-detail memastikan unknown source/text fields di payload diabaikan, sehingga tidak ada daftar sumber palsu atau kebocoran context.

## 9. Generation display

Field generation: model, configured budget, actual `eval_count`, `done_reason`, dan timing generation. Caption tegas: **budget = batas maksimum**, **actual = output token yang tercatat backend**. Missing usage tidak diganti dengan budget atau 0.

Jika revision digunakan, label berubah menjadi “Actual output awal (token)”, dan actual revision ditampilkan terpisah. Dengan demikian draft usage tidak diklaim sebagai token final answer. Tidak menjumlahkan atau menebak token auxiliary yang tidak tersedia. Model, prompt, dan generation budget tidak diubah.

## 10. Verifier display

Verdict `skipped/pass/revise/invalid/failed`, `revision_used`, serta optional status/output count/done reason revision ditampilkan. Revision stage hanya muncul bila memang tercatat relevan. Invalid verifier dijelaskan sebagai fallback, bukan sebagai pass. Failed revision tetap ditampilkan gagal meskipun pipeline existing dapat mempertahankan draft dan menghasilkan HTTP200.

Tidak menampilkan verifier prompt, raw verdict JSON, missing-point text, atau menyimpulkan bahwa label Pass menjamin kebenaran faktual.

## 11. Evidence display

Menampilkan status selector, candidate count, selected count, dan fallback used. Fallback memiliki copy “Evidence selector menggunakan fallback. Citation mengikuti hasil pipeline existing.” Ini informasi pemulihan, bukan alert bahwa seluruh chat gagal. Tidak mengubah evidence selection/citation dan tidak menjalankan selector lagi.

## 12. Timing display

Bar horizontal ringan dan angka teks memakai **hanya timing keys yang tersedia**. Width proporsional terhadap maksimum durasi tercatat, termasuk total; bukan diagram persentase pembagian waktu yang harus berjumlah 100%. Missing stage tidak mendapat bar 0 ms. Durasi nol yang benar-benar dikirim backend tetap dapat ditampilkan sebagai nol.

Total ditampilkan terpisah. Wrapper seperti `query_preparation`, `quality_control`, dan `evidence` bersifat inklusif terhadap tahap di dalamnya; `evidence_request` adalah bagian evidence. Caption memperingatkan **jangan menjumlahkan durasi bersarang**. Timing bukan browser round-trip, decode-only latency, atau dasar kesimpulan otomatis bahwa retrieval/model buruk/lambat.

## 13. Educational microcopy

Penjelasan singkat disediakan pada bagian terkait: rewrite membuat pertanyaan mandiri; retrieval mencari bagian relevan; expansion menambah bagian halaman yang sama; verifier memeriksa draft; evidence mendukung citation. Copy tidak menampilkan teori panjang atau menyatakan bahwa semua tahap selalu dijalankan.

## 14. Persistence behavior

Conversation/citation tetap localStorage 17F-C. Request-ID binding, runtime cache, rendered trace, loading diagnostics, dan fetch bookkeeping hanya memori tab. Trace DOM dibersihkan ketika panel ditutup; tidak ada historical trace cache per conversation. Module diagnostics tidak membaca/menulis localStorage/sessionStorage.

`frontend/conversations.js` **identik byte demi byte**. Test membandingkan serialized conversation sebelum/sesudah panel dibuka: tidak berubah. Setelah reload, pesan/citation kembali tetapi binding hilang, sehingga detail untuk jawaban lama disabled. Tidak mencoba memakai global last trace untuk menebak asosiasi historis.

## 15. Multi-conversation safety

Browser QA: A menghasilkan jawaban/ID1; B menghasilkan jawaban/ID2. B dapat menampilkan trace ID2. Kembali ke A dan membuka panel menghasilkan mismatch, tanpa bagian trace B. Switch tidak memanggil diagnostics otomatis.

Request panel diberi ticket/target check. Close atau pergantian target membatalkan **penerapan hasil** request yang terlambat; respons lama tidak membuka ulang panel atau mengisi target baru. Ini bukan implementasi pembatalan model/HTTP backend. Dialog modal mencegah navigasi user di belakang panel; guard tetap melindungi perubahan target programatik.

## 16. Failure states

| Kondisi | UI |
|---|---|
|Flag disabled/endpoint404|Mode demo tidak aktif; entry/badge disembunyikan setelah probe|
|Runtime503/network/malformed|Runtime unavailable; trace tetap diperiksa independen|
|Last-chat503/network/non-JSON/schema invalid|Pesan aman; tidak merender partial/raw trace|
|`trace: null`|Belum ada trace request terakhir|
|ID mismatch|Detail jawaban tidak tersedia; data request lain tidak ditampilkan|
|Missing/invalid response header|Kontrol disabled, chat tetap sukses|
|Reload/restored conversation|Citation normal, binding tidak dipulihkan|
|Close saat GET pending|Hasil terlambat diabaikan; panel tetap tertutup|

Semua diagnostic failures terpisah dari progress/retry/history chat. Pesan internal HTTP/JSON/exception tidak ditampilkan. Tidak ada aggressive retry. Setelah availability diketahui disabled, pemeriksaan baru memerlukan reload; perubahan flag backend tetap membutuhkan restart sesuai konfigurasi existing.

## 17. Privacy/security

Sanitizer merender whitelist counts/booleans, status/model/topic enum yang dikenal, request ID32hex, dan timing finite non-negative. Unknown fields diabaikan: private path, config/environment, headers/cookies, tokens, prompts, query/context/chunk text, vectors, dan raw error message. String hasil whitelist tetap melalui `textContent`; bar width hanya dari angka tervalidasi.

Raw JSON developer view sengaja tidak dibuat. Fetch hanya GET same-origin ke dua endpoint diagnostics, tanpa admin header/body. App hanya membaca satu header response chat yang diperlukan. `documents.js`/credential logic tidak diubah; integration test memastikan admin token tab-memory tidak muncul di panel, request diagnostics, title/history, atau storage. Configured secret scan final menghasilkan 0 matches.

## 18. Accessibility dan mobile

Native dialog memiliki title/description, semantic h2/h3, status live, dan tombol Tutup keyboard-accessible. Fokus awal pada Tutup; Escape/Tutup kembali ke pemicu, atau composer jika pemicu disembunyikan karena diagnostics disabled. Header/Tutup tidak ikut tergulir. Tidak bergantung warna/bar saja; seluruh status dan durasi juga teks. Reduced-motion 17F-B tetap berlaku; tidak menambah animasi/streaming.

Browser 375×812/DPR1: document width 375, drawer berada pada x22/y16, lebar 337.2px, tinggi 780px, bottom 796px. Timing area 295.6px, tidak horizontal overflow. Request ID panjang membungkus. Sesudah Escape, fokus ke entry dan composer bottom 722px, send enabled. Footer/controls tidak tertutup permanen setelah modal ditutup.

## 19. Automated tests

| Suite | Baseline | Final | Fail |
|---|---:|---:|---:|
|Python unittest|424|424|0|
|Frontend Node|92|125|0|
|Historical mock transport|5|5|0|
|Total|521|554|0|

33 tes frontend baru mencakup availability/404, enabled matching trace, runtime metadata/budgets, ID mismatch, routing/rewrite, actual retrieval schema tanpa invented source detail, budget vs actual/missing usage, verifier pass/skipped/revise/invalid dan revision failure, evidence normal/fallback, nested timing/no fake skipped bar, runtime503, empty/malformed/503/network/404 responses, persistence isolation, A/B mismatch, reload citation, secret/path/header/query/context filtering, injection, no polling/runtime cache/fresh trace, close/late response, target change, body-only ID rejection, overview stages, mobile semantics, dan admin isolation.

Seluruh existing tests tetap dijalankan. Dua nama tes lama diperjelas agar mencerminkan isolasi endpoint/credential/store pada desain baru; assertions lama tidak dihapus. Tidak mengubah dataset, scorer, atau historical benchmark manifests.

```powershell
python diagnostics/run_explainability_17f_d_tests.py
python diagnostics/check_explainability_17f_d.py
```

Runner merekam authorized hash receipt empat asset frontend dan menjalankan semua suite offline. Hasil/exit code 0: `diagnostics/explainability_17f_d_test_runs.json`; logs `explainability_17f_d_regression.log`, `explainability_17f_d_frontend.log`, `explainability_17f_d_transport.log`.

## 20. Browser QA dan screenshot

QA menggunakan Chrome isolated context dan dedicated fixture server `127.0.0.1:8893`, tanpa runtime API/RAG imports atau active Chroma/model calls. **Jawaban, availability, token counts, dan durations pada screenshot adalah fixture sintetis, bukan pengukuran model atau quality benchmark.** Data fixture berasal dari server QA; kode panel produksi tidak membuat angka/stage palsu.

Diuji: successful answer/citation → panel; routing/retrieval/generation/verifier/evidence/timing/runtime; close/reopen dan cached runtime; A/B mismatch; revise/fallback/skipped variants; reload dengan citation normal dan entry disabled; mobile 375×812; last trace empty/malformed/503; disabled404; runtime503 dengan trace tetap cocok; fokus kembali ke composer pada unavailable entry. Console hanya memiliki HTTP error yang sengaja dimock pada failure scenario, tanpa uncaught JavaScript/CSP error.

Evidence: `diagnostics/explainability_17f_d_browser.json`. Screenshot PNG/DPR1:

- [Process desktop 1440×900](diagnostics/17f_d_process_desktop.png): jawaban/citation di belakang panel dan pipeline terlihat.
- [Generation/verification/evidence](diagnostics/17f_d_generation_desktop.png).
- [Timing desktop](diagnostics/17f_d_timing_desktop.png).
- [Runtime terpisah](diagnostics/17f_d_runtime_desktop.png).
- [A/B mismatch](diagnostics/17f_d_mismatch_desktop.png).
- [Process mobile 375×812](diagnostics/17f_d_process_mobile.png).
- [Timing mobile](diagnostics/17f_d_timing_mobile.png).

Dimensi file PNG diverifikasi pada integrity receipt. Fixture server/page QA dihentikan setelah pemeriksaan. Untuk review tanpa inference, jalankan `python diagnostics/explainability_qa_server_17f_d.py` lalu buka `http://127.0.0.1:8893/`; ini server fixture terpisah, bukan API aplikasi aktif.

Manual aplikasi nyata, bila diinginkan pada demo berikutnya:

```powershell
$env:ENABLE_DIAGNOSTICS = "true"
python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Buka `http://127.0.0.1:8000`, buat jawaban baru, lalu klik “Lihat proses RAG”. Pertanyaan ke server nyata menjalankan model lokal; ini **tidak dilakukan dalam QA tahap ini**. Flag/environment project tidak diubah oleh pekerjaan 17F-D.

## 21. Files changed

- Baru `frontend/explainability.js`: diagnostics schema adapter, ephemeral binding/cache, on-demand GET, safe rendering, drawer lifecycle.
- `frontend/app.js`: optional integration, header-only ID read, latest-answer target pada success/restore. Tidak menyentuh payload question/history atau store schema.
- `frontend/index.html`: module script, secondary entry/badge, dialog/status/runtime disclosure.
- `frontend/style.css`: drawer/list/facts/timing bars dan mobile styles sesuai 17F-B.
- `test_frontend_history.cjs`: optional diagnostics harness dan 33 tes baru. Document suite tidak diubah.
- `test_api.py`, `test_twohop_expansion.py`: hanya menambah provenance receipt 17F-D pada historical hash guards; new module mempunyai `before: null`.
- Baru diagnostic helpers/fixtures: `run_explainability_17f_d_tests.py`, `check_explainability_17f_d.py`, `explainability_qa_server_17f_d.py`, `explainability_fixtures_17f_d.cjs`, `explainability_fixture_17f_d.json`.
- Report ini, preflight/delta/test/browser/integrity receipts, logs, dan tujuh screenshot 17F-D.

**Tidak ada backend production file, requirements, conversation store, document lifecycle script, model, prompt, atau database yang diubah.** Tidak menambahkan dependency/framework.

## 22. Backend/RAG integrity

Preflight `diagnostics/explainability_17f_d_before.json` merekam 361 existing files. Hanya 6 existing files berubah: 3 frontend dan 3 test/provenance files. Semua existing file lain identik SHA256, termasuk `api.py`, `backend_diagnostics.py`, `rag_chat.py`, `conversations.js`, `documents.js`, `.env`, requirement/config, dataset/scorer, dan benchmark artifacts.

Active documents/Chroma file tree dan seluruh byte identik. Logical verification hanya membuka **salinan temporary**, mencocokkan PDF salinan/ID/text/metadata/vector dengan existing chunking. Tidak membuka active Chroma SDK dan tidak embedding ulang.

| Invariant | Final |
|---|---|
|PDF / halaman|10 /40|
|Records / embeddings / unique IDs|80 /80 /80|
|Dimension|1024|
|Logical fingerprint|`0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`|
|Generation / embedding|qwen3:4b-instruct /qwen3-embedding:0.6b, unchanged|
|Answer budgets / auxiliary budgets|384/768/1024 dan 256/192/256, unchanged|
|TopK / same-page expansion|3 /±2, unchanged|
|Inference / benchmark / re-index / deployment|Tidak dilakukan|

Receipt: `diagnostics/explainability_17f_d_validation.json` dan `explainability_delta_17f_d.json`. Tidak diperlukan perubahan backend untuk association/rendering. Default diagnostics disabled, loopback guard, dan last-trace memory contract tetap.

## 23. Known limitations

- Backend hanya menyimpan last completed trace global. Panel tidak menyediakan historical trace setiap message/conversation; entry menarget jawaban terakhir dalam conversation aktif.
- Reload membuang association, sekalipun backend mungkin masih memiliki trace yang sama. Ini pilihan konservatif untuk mencegah misleading history.
- Map binding dibatasi 200 entry; binding lama dapat hilang. Runtime cache bertahan sampai reload, sehingga tidak diklaim sebagai readiness live saat ini. Flag yang berubah setelah frontend mengenali disabled perlu reload.
- Filename/page/chunk IDs/distances/full query/context tidak tersedia dalam schema trace; tidak direkonstruksi. Citation tetap terpisah.
- Unknown future fields/status/model/topic tidak ditampilkan sebagai raw text. Adapter mungkin perlu diperbarui bila schema/model berubah pada tahap yang diotorisasi nanti.
- Timing bersarang dan token usage dapat tidak tersedia; panel tidak mengisi angka palsu atau mendiagnosis kualitas/kecepatan.
- Panel hanya untuk jawaban sukses dengan valid header association. Failed chat tetap memakai safe error/retry existing; tidak dipaksakan menjadi answer trace historis.
- Closing mengabaikan hasil GET terlambat, bukan membatalkan generation backend. Tidak ada trace realtime, SSE/WebSocket, export, raw JSON, atau persistence diagnostics.
- Browser QA Chromium emulation; belum audit Safari/Firefox, physical mobile, virtual keyboard, atau screen reader menyeluruh. Tidak ada klaim quality/latency improvement RAG.

## 24. Recommended next step for 17F-E dan stop

Review panel, copy, dan screenshot portfolio terlebih dahulu. Final portfolio packaging 17F-E baru dilakukan setelah persetujuan dengan tetap membedakan screenshot fixture dari measured runtime evidence. Tahap 17F-D berhenti setelah implementation, regression, browser QA, documentation, dan integrity check. Tidak mulai packaging, deployment, atau fitur RAG baru otomatis.
