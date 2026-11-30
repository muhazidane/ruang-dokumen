# Tahap 17B-B — Streaming Decision Audit

Tanggal: 21 Oktober 2026. **DIAGNOSTIC / DESIGN ONLY.**

**Rekomendasi utama: Option A — pertahankan progress UX 17B-A dan kirim final answer + sources sekaligus.** Arsitektur ini paling sederhana dan paling sesuai dengan QC/citation serta error/retry yang sudah ada. Jawaban historis relatif pendek; belum ada pengukuran time-to-first-token atau bukti bahwa streaming memberi manfaat yang sebanding dengan tambahan kompleksitas. Jika kebutuhan produk kemudian mewajibkan tampilan bertahap, Option C adalah kandidat yang lebih aman daripada menyiarkan draft, tetapi keputusan tersebut memerlukan persetujuan berikutnya.

Tidak ada kode produksi, test existing, `/chat` contract, model, prompt, corpus atau database yang diubah. Tidak ada model call, server yang dijalankan, benchmark baru, SSE, WebSocket, atau implementasi streaming.

## 1. Bukti dan batas audit

Audit membaca kode aktif serta [hasil resmi 16F-B](evaluation_v2_result_16f_b_twohop.json), [review 16F-B](evaluation_v2_review_16f_b_twohop.json), dan [receipt 17B-A](diagnostics/chat_progress_validation_17b_a.json). Angka dihitung ulang secara offline dari 55 kasus 16F-B, bukan dari model call baru. Benchmark tersebut memakai Full Qwen, same-page expansion ±2, skor **35/55**.

Artifact pendamping:

- [Statistik dan rincian per kasus](diagnostics/streaming_decision_17b_b_stats.json).
- [Snapshot hash sebelum audit](diagnostics/streaming_decision_17b_b_preflight.json).
- [Integrity setelah audit](diagnostics/streaming_decision_17b_b_integrity.json).
- Helper offline: `diagnostics/audit_streaming_decision_17b_b.cjs`, hanya memakai modul bawaan Node untuk membaca file/statistik/hash; tidak mengimpor aplikasi.

Audit membedakan **text-final** (teks yang dipilih setelah QC) dari **response-final** (teks beserta evidence/citation selesai dan lolos pembentukan response). “Final” berarti hasil yang dipilih pipeline; bukan jaminan seluruh fakta benar. Verifier dapat skipped/invalid, revision dapat gagal, dan selector dapat memakai fallback.

## 2. Current request lifecycle — titik yang tepat

Alur normal saat context tersedia:

```text
sendQuestion()
  → POST /chat {question, history}
  → chat(): validasi, request_id, buka collection existing
  → jawab_pertanyaan(): optional rewrite → routing
  → ambil_retrieval(): embedding pertanyaan/sub-query → primary retrieval
  → perluas_context(): same-file/same-page ±2 → format context
  → tanya_qwen(): request generation, tunggu seluruh response Ollama
  → draft tersedia
  → periksa_jawaban(): skipped / verifier / optional satu revision
  → text-final dipilih
  → pilih_evidence(): selector / fallback → excerpt/citation final
  → ChatResponse(answer, sources)
  → HTTP JSON response
  → frontend response.json() → final bubble + sources → history commit
```

| Tahap/titik | File/function aktual | Kapan hasil tersedia |
|---|---|---|
| Request frontend | [frontend/app.js](frontend/app.js), `sendQuestion()` sekitar baris 170 | User bubble/progress langsung dibuat. `isSending` mengunci submit/retry; history di-snapshot. Satu POST relatif `/chat`. |
| API masuk | [api.py](api.py), `chat()` baris 118; model `ChatRequest`/`HistoryMessage` | Setelah validasi body, question di-strip dan ditolak jika kosong. `request_id` dibuat; database dibuka/count diperiksa sebelum pipeline. Endpoint adalah `def` sinkron. |
| Optional rewrite | [query_rewriter.py](query_rewriter.py), `siapkan_query()` baris 145, `perlu_rewriting()`, `validasi_rewrite()`, `fallback_query()` | History dibatasi; maksimal dua attempt rewrite untuk kegagalan format/intent. Gangguan transport tidak disembunyikan oleh catch ValueError rewrite. `rag_chat.minta_rewrite()` menyediakan callback LLM. |
| Routing | [query_router.py](query_router.py), `klasifikasi_query()` baris 84 | Standalone query dipakai untuk routing, lalu retrieval; pertanyaan asli tetap untuk generation/QC. |
| **Retrieval selesai** | `query_router.ambil_retrieval()` baris 118; [retriever.py](retriever.py), `cari_chunk()` baris 32; [embedder.py](embedder.py), `buat_embedding()` | Saat `ambil_retrieval()` kembali ke `jawab_pertanyaan()`. Single-topic memakai Top K=3; multi-topic beberapa sub-query, masing-masing retrieval existing, kemudian merge/dedup. Belum termasuk expansion. |
| Context generation siap | [context_expansion.py](context_expansion.py), `perluas_context()`; [rag_chat.py](rag_chat.py), `siapkan_context()`; [generation_context.py](generation_context.py), `context_bertopik()`/`checklist_jawaban()` | Expansion ±2 same-page selesai, context diberi label/kelompok bila multi-topic, budget ditentukan oleh `budget_generation()`. |
| **Generation dimulai** | `rag_chat.jawab_pertanyaan()` baris 201 memanggil `tanya_qwen()` baris 114 → `llm_provider.generate_text()` → `minta_generation()` baris 75 | Default provider tetap Ollama Qwen. `stream: false`, `think: false`, temperature 0; request `/api/generate`, `urlopen(..., timeout=300)`. |
| **Draft tersedia** | `rag_chat.minta_generation()` → `tanya_qwen()` → variabel `draft` | Hanya setelah `response.read()` selesai, JSON lengkap diterima, `done`/`done_reason` dan teks diperiksa. `length` atau respons kosong/invalid melempar ValueError. Tidak ada iterator token/callback partial sekarang. |
| **Verifier dipanggil** | [answer_verifier.py](answer_verifier.py), `periksa_jawaban()` baris 79, `perlu_verifikasi()` baris 34; callback `generate_quality_control()` dalam `jawab_pertanyaan()` | Sesudah draft lengkap. Heuristik menentukan required; jika true, paling banyak satu request verifier dengan budget 192. |
| **Revision dapat terjadi** | `answer_verifier.periksa_jawaban()`, cabang verdict `revise` baris 103 | Hanya sesudah verdict lolos validasi. Maksimal satu revision; budget memakai budget jawaban existing. Tidak ada verifier ulang sesudah revision. Revision gagal → draft dipertahankan. |
| **Text-final tersedia** | `periksa_jawaban()` kembali; `answer = verification["final_answer"]` di `rag_chat.py` | Draft jika skipped/pass/verifier invalid/revision gagal; revised text jika revision berhasil. `pilih_evidence()` tidak mengubah teks answer sesudah ini. |
| **Evidence selector berjalan** | [evidence_selector.py](evidence_selector.py), `pilih_evidence()` baris 118; `rag_chat.minta_evidence()` baris 122 | Menerima **final answer**, bukan draft sebelumnya, bersama kandidat dari final context. ID divalidasi; coverage topik dapat dilengkapi oleh fallback existing. Budget selector 256. |
| **Citation final tersedia** | `pilih_evidence()` membentuk `sources` pada baris 153–162; `buat_excerpt()` baris 50 | Setelah ID final, dedup file/page/chunk, dan excerpt maksimal 350 karakter dibentuk menggunakan answer. Fields: source_file, page_number, chunk_number, excerpt, evidence_id. URL PDF dibentuk frontend oleh `sourceUrl()`. |
| **Response-final / HTTP dikirim** | `jawab_pertanyaan()` kembali → `api.chat()` membuat `ChatResponse` baris 152 → FastAPI serialize JSON | Pipeline/evidence selesai lebih dulu; response model dibentuk/diperiksa. Saat ini tidak ada headers/body streaming yang sengaja dikirim saat generation/QC berjalan. |
| Frontend final | `sendQuestion()`: `await response.json()`, `stopProgress()`, `addMessage()`, `addSources()`, `revealAnswer()`, history push | Body JSON lengkap dan answer nonkosong diperlukan. History baru di-commit sesudah render sukses; akhirnya timer dibersihkan, tombol/retry pulih. |

Cabang penting yang tidak boleh hilang dalam desain:

- **Overview:** setelah optional rewrite/routing, `buat_overview()` memakai katalog metadata dan langsung return. Tidak ada generation jawaban, QC atau selector di cabang ini. Metadata overview boleh tanpa factual evidence; jangan memaksakan citation token.
- **Context kosong:** sesudah retrieval/expansion, langsung return konstanta not-found dan sources kosong; tidak melakukan generation/QC/selector.
- **Model menjawab not-found:** bila teks persis konstanta not-found dan context sebelumnya ada, `pilih_evidence()` tidak memanggil selector. Ini berbeda dengan cabang context kosong.
- **Auxiliary failure:** verifier/revision dan selector menangkap ValueError/OSError untuk fallback existing. URLError/HTTPError/TimeoutError termasuk keluarga OSError; error auxiliary tertentu dapat menghasilkan HTTP 200 dengan draft/fallback, bukan selalu 503. Audit tidak mengubah kebijakan ini. Safe error API 17A berlaku pada exception yang benar-benar keluar dari pipeline.

## 3. Risiko raw token streaming pada project ini

1. **Draft bisa berbeda dari hasil akhir.** FP03 benar-benar mengalami revision: draft mengoreksi larangan corporate card pribadi, sedangkan revision menjawab tenggat bukti dan approval transaksi besar, lalu kehilangan koreksi premis. Menyiarkan draft sebelum QC tanpa pembatasan akan menampilkan dua versi. Menghapus teks yang telanjur dibaca tidak membatalkan kesan awal.
2. **Revision bukan append-only.** `REVISION_SYSTEM` meminta jawaban utuh baru. Tidak ada patch/diff yang bisa ditempel ke token draft; frontend harus mengganti bubble secara atomik atau menandai draft. Mekanisme tersebut belum ada.
3. **Validation generation baru diketahui di akhir.** CP04 mencapai `done_reason=length`, eval_count=256 dan menjadi HTTP 502. Streaming mentah dapat memperlihatkan banyak teks sebelum mengetahui completion gagal; implementasi sekarang menolak keseluruhan output tersebut.
4. **Citation belum siap saat token awal.** Selector menerima final_answer dan `buat_excerpt()` memilih window berdasarkan answer. Citation untuk draft tidak boleh dianggap mendukung revision; mempertahankan ID/excerpt lama dapat membuat rujukan salah.
5. **QC pass bukan jaminan factual correctness.** Invalid verifier memakai draft, dan skor resmi masih 35/55. Streaming tidak memperbaiki retrieval, omission, scope, verifier atau evidence selection yang tercatat di audit sebelumnya.
6. **Error sesudah sebagian jawaban terlihat mengubah semantik UI.** Handler sekarang mengasumsikan belum ada bubble assistant sukses saat error jaringan/body terjadi. Stream terputus memerlukan state incomplete; raw prefix tidak boleh tampak sebagai jawaban selesai atau diberi citation yang belum final.
7. **History dapat menyimpang.** Saat ini hanya final JSON sukses yang masuk chatHistory. Commit token/draft lebih awal akan mengirim history berbeda dari hasil QC ke pertanyaan berikutnya. EOF tanpa terminal success juga tidak boleh dianggap sukses.
8. **Retry 17B-A perlu dipertahankan.** Retry memakai question dan history snapshot lama, tanpa duplicate user message. Saat streaming gagal, prefix/bubble lama harus ditandai/diganti, bukan membuat dua assistant answer atau menyimpan partial dalam history. Tidak boleh ada reconnect/retry model otomatis tanpa keputusan baru.
9. **Duplicate protection harus berlaku sampai terminal event.** `fetch()` dapat resolve ketika headers diterima; membuka tombol saat itu akan mengizinkan request baru ketika body/QC masih berjalan. `isSending`, retry buttons dan finally harus mengikuti lifecycle pembacaan stream, bukan hanya await fetch.

## 4. Sinyal existing untuk Option B

Tidak diperlukan classifier baru untuk mengetahui **apakah QC menurut kebijakan existing akan dicoba**. `perlu_verifikasi(question, route, standalone_query)` adalah fungsi heuristik tanpa ketergantungan pada draft. Inputnya tersedia setelah rewriting/routing, walaupun pemanggilan aktual sekarang berada sesudah generation.

Aturan aktual: overview false; multi-topic true; kata premis seperti karena/katanya/bukankah/benarkah/berarti/saya kira/kan/benar/betul memicu true; kombinasi angka dengan apakah/boleh/hak/jatah/mendapat/seharusnya memicu true; lebih dari satu `?` true; beberapa permintaan/aspek dengan dan/serta/sekaligus/juga dapat true. Sisanya false.

Dalam desain B, false hanya boleh dinamai **QC-skipped candidate**, bukan “terbukti aman”. Route single_topic saja tidak cukup karena sejumlah single-topic memerlukan QC. Jangan menambah classifier LLM, lookup case ID, atau threshold baru untuk audit ini.

Jika gating B memakai fungsi yang sama secara persis, kasus required=true seperti FP03 dapat tetap dibuffer dan tidak perlu menampilkan revision ke user sebagai perubahan draft. Ini kelebihan B yang nyata. Namun false tidak menghilangkan risiko completion failure, fakta salah, context tidak cukup, atau evidence belum siap. Enam dari 25 kasus skipped masih gagal overall: SF01, PR01, PR04, CP01, EX02, CI01. Sebagian kegagalan citation, sebagian kelengkapan jawaban; hitungan ini bukan berarti keenam teks semuanya salah. Gating tersebut belum merupakan kebijakan keamanan publik yang tervalidasi.

## 5. Historical verifier behavior — 16F-B

| Status aktual | Kasus | Makna |
|---|---:|---|
| skipped | 25 | `periksa_jawaban()` dicapai; heuristik tidak meminta verifier. |
| pass | 19 | Verdict verifier valid pass; draft dipilih. |
| revise | 1 | FP03; satu revision dijalankan dan berhasil secara teknis; teks berubah. |
| invalid / fallback draft | 7 | MT01, CP05, XD01, XD02, XD03, FP01, CI04. Tidak boleh digabung sebagai pass. |
| Tidak mencapai QC | 3 | OV01/OV02 bypass overview; CP04 gagal generation. Bukan skipped. |
| **Total** | **55** | 52 mencapai QC; **27** benar-benar mencoba verifier. |

Revision tercatat **1/55 kasus**, atau **1/27 attempt verifier**. Itu frekuensi pada satu dataset historis, bukan estimasi probabilitas production. Ada empat verifier `length` (MT01, CP05, XD01, XD03); tiga invalid lain ditolak oleh format/schema/batas validasi (FP01, XD02, CI04). Pada FP01 raw verdict tertulis revise tetapi ditolak validasi, sehingga tidak dihitung sebagai revision yang dijalankan.

Contoh FP03 dari trace:

> Draft: Tidak. Corporate card dilarang untuk digunakan untuk transaksi pribadi. Penggunaan pribadi dilarang sesuai kebijakan.

> Final: Bukti transaksi harus diserahkan maksimal 5 hari kerja setelah transaksi atau setelah kembali dari perjalanan, mana yang relevan. Untuk transaksi besar lebih dari Rp3 juta, diperlukan persetujuan sebelumnya dari Head of Division.

`revision_succeeded=true` berarti revision menghasilkan teks valid, **bukan** evaluasi kualitas lulus; kasus ini tetap gagal false-premise. Selain itu, selector mencapai length pada **13/47 request selector** dan memakai fallback pada **16 kasus** termasuk penolakan non-length. Jadi walaupun revision eksplisit jarang pada sampel, stabilisasi source masih pekerjaan nyata sebelum response selesai.

## 6. Latency dan panjang jawaban existing

Semua angka berikut berasal dari trace 16F-B. Quantile memakai interpolasi linear pada index `(n-1)*q`, dibulatkan tiga desimal. `elapsed_seconds` mengukur satu run TestClient pipeline, bukan pengukuran browser/network publik atau beban concurrent. Data ini mendahului UX 17B-A; backend/RAG tetap sama, tetapi manfaat UX aktual belum diukur dengan pengguna.

| Populasi | n | Minimum | Median | P90 | Maksimum |
|---|---:|---:|---:|---:|---:|
| Semua kasus, elapsed detik | 55 | 0,018 | 13,830 | 25,294 | 28,281 |
| HTTP 200, elapsed detik | 54 | 0,018 | 14,160 | 25,298 | 28,281 |
| HTTP 200 tanpa overview, elapsed detik | 52 | 4,852 | 14,518 | 25,306 | 28,281 |
| Answer HTTP 200, karakter Unicode | 54 | 13 | 169,5 | 570,4 | 695 |
| HTTP 200 tanpa overview/not-found, karakter | 48 | 13 | 183,5 | 589,9 | 695 |

Rata-rata elapsed semua kasus 15,077 detik, total 829,240 detik. Panjang jawaban HTTP 200 rata-rata 246,519 karakter; perkiraan kata median 22,5, P90 77,9, maksimum 93. Karakter/kata tidak sama dengan token. Output error CP04 dikeluarkan dari statistik answer; dua overview dan empat not-found termasuk pada populasi 54, dikeluarkan pada populasi 48.

Receipt Ollama menyimpan `total_duration` nanodetik, bukan breakdown inferensi murni:

| Phase teridentifikasi dari trace | Request | Median total_duration, detik | P90 | Maksimum |
|---|---:|---:|---:|---:|
| Primary generation | 53 | 2,204 | 5,607 | 6,099 |
| Verifier | 27 | 3,009 | 4,693 | 4,893 |
| Revision | 1 | 2,553 | 2,553 | 2,553 |
| Evidence selector | 47 | 2,688 | 5,907 | 6,720 |
| Rewriting | 5 | 0,843 | 1,029 | 1,152 |

Total 133 request LLM benchmark, tidak termasuk satu probe preflight. Lima rewriting request berasal dari empat kasus follow-up; FU01 memakai dua attempt. Primary generation mencatat eval_count median 46, P90 172, maksimum 256; 52 stop normal dan satu length. Receipt raw rewriter dapat memakai phase default generation; audit menyelaraskan dengan `generation_calls` yang mengklasifikasikan rewriting berdasarkan system prompt.

`total_duration` mencakup pekerjaan request Ollama, bukan hanya token decoding. Artifact tidak menyediakan timestamp token pertama, eval_duration/load_duration breakdown per call, atau durasi embedding/retrieval terpisah. Jangan menjumlahkan median antarphase, menganggap seluruh selisih sebagai retrieval, atau memperkirakan penghematan TTFT tanpa pengukuran. Tidak ada angka prediksi kecepatan streaming dalam audit ini.

**Hubungan dengan waiting UX:** dua overview selesai <3 detik; 12 kasus berada pada 3–<10 detik; **41/55** berlangsung ≥10 detik. Bila pola ini terjadi di UI, kebanyakan request akan mencapai microcopy terakhir 17B-A dan tetap memerlukan indikator sampai selesai. UX tersebut memberi feedback sepanjang waktu tunggu; data tidak membuktikan bahwa pengguna sudah nyaman atau bahwa sebagian besar latency berkurang. Streaming finalized-answer tidak mengurangi waktu tunggu sebelum titik ini.

## 7. Perbandingan Option A / B / C

Definisi waktu: **T_ready** = hasil final text + citation siap di backend; **T_first_content** = karakter jawaban pertama terlihat, tidak termasuk progress generik; **T_final_visible** = jawaban lengkap beserta sumber siap dikonsumsi sebagai final. Rating berikut adalah penilaian desain kualitatif, bukan skor numerik kualitas.

| Dimensi | A — no token streaming | B — risk-based raw generation | C — finalized-answer streaming |
|---|---|---|---|
| Implementation complexity | LOW; sudah ada | HIGH; dua jalur delivery dan upstream token reader | MEDIUM; pipeline sama, delivery/parser baru |
| Risiko menampilkan draft/nonfinal | LOW; tidak menyiarkan draft sementara | MEDIUM; gating menghindari QC mutation bila benar, tetapi completion/evidence masih pending | LOW; hanya teks pilihan final yang dikirim |
| Compatibility verifier | HIGH; urutan existing | MEDIUM; required=true harus dibuffer; satu sumber aturan trigger | HIGH; QC selesai sebelum kirim teks |
| Compatibility revision | HIGH | MEDIUM; revision hanya jalur buffered, perlu menjaga gating | HIGH; revision selesai sebelum stream |
| Compatibility evidence selector | HIGH | MEDIUM; tetap harus menunggu jawaban utuh | HIGH; selector sudah selesai |
| Citation consistency | HIGH secara urutan; kualitas evidence tetap keterbatasan existing | MEDIUM; sources tertunda dan tidak boleh menempel ke prefix gagal | HIGH secara urutan; sources final tetap perlu terminal commit |
| Error recovery | LOW complexity; safe HTTP JSON | HIGH complexity; rollback/incomplete bubble sesudah headers | MEDIUM; AI failure dapat ditangani sebelum stream, delivery failure tetap perlu terminal check |
| Retry compatibility | HIGH; 17B-A existing | MEDIUM; partial/reset/old-attempt isolation diperlukan | MEDIUM–HIGH; reset delivery dengan final-only history |
| History consistency | HIGH; commit JSON sukses | MEDIUM; dilarang commit prefix/draft | HIGH jika commit hanya terminal success, bukan prefix |
| Frontend complexity | LOW | HIGH; parser, buffered/raw mode, incomplete/error states | MEDIUM; parser dan completion/cancel state |
| Backend complexity | LOW | HIGH; ubah transport generation dan orkestrasi jalur | MEDIUM; wrapper output terfinalisasi |
| Test complexity | LOW tambahan | HIGH; semua percabangan QC + transport stream | MEDIUM; pipeline regression + framing/lifecycle |
| Perceived responsiveness | Progress langsung; jawaban sekaligus | Isi mulai lebih cepat hanya kandidat QC-skipped; risiko partial | Tampilan bertahap setelah menunggu QC; manfaat subjektif belum diukur |
| Actual T_first_content | Sekitar T_ready + kirim/parse JSON | Berpotensi sebelum completion untuk kandidat raw; nilainya belum diukur | Sekitar T_ready + awal delivery; tidak mendahului finalisasi |
| Actual T_ready / T_final_visible | Baseline existing | Komputasi pipeline tidak otomatis lebih cepat; final tetap menunggu selector | T_ready tetap; T_final_visible dapat lebih lambat jika pacing buatan |
| Suitability public-ready saat ini | **Paling cocok untuk simplicity/reliability** | Belum sebanding dengan kompleksitas/risk | Kandidat aman jika rendering bertahap menjadi kebutuhan produk |

LOW pada draft exposure untuk A/C tidak berarti risiko jawaban salah LOW. Semua opsi tetap mewarisi kualitas RAG/fallback yang sama bila pipeline tidak diubah.

### Option A

Pertahankan 17B-A → pipeline lengkap → JSON final. Contract 17A, source UI, retry, history dan test coverage dipakai langsung. Trade-off: user menunggu jawaban bermakna sampai seluruh pipeline selesai. Microcopy generik memberi feedback tanpa mengklaim tahap yang tidak diketahui.

### Option B

QC-skipped candidate dapat stream raw; required=true memakai alur buffered existing. Ini dapat menghindari replacement draft pada kasus revision bila gating persis sama. Namun tetap perlu mengubah `minta_generation()` dari JSON buffered menjadi reader stream, validasi completion terminal, error sesudah sebagian teks, dan finalisasi evidence. Tidak cukup menambahkan `stream: true`: `json.loads(response.read())` existing tidak memproses rangkaian event token. Tidak ada classifier/reader baru yang dibuat sekarang.

### Option C

Jalankan pipeline sampai response-final siap, baru pecah teks final menjadi potongan delivery; sources boleh pada final event. Ini **streaming penyajian hasil**, bukan streaming token saat model berpikir. Verifier/revision/selector tetap melihat jawaban lengkap. T_ready tidak lebih awal; untuk respons pendek, seluruh JSON existing mungkin sudah diterima hampir bersamaan dengan potongan pertama. Menambah delay per karakter demi efek mengetik justru dapat menunda citation dan T_final_visible. Tidak ada alasan menetapkan pacing buatan pada tahap desain ini.

## 8. Fetch streaming vs SSE — pilihan teknologi jika diperlukan nanti

Keduanya tidak sepenuhnya berlawanan: **Fetch/ReadableStream adalah cara membaca response; SSE adalah framing event**. Fetch juga dapat membaca `text/event-stream`. Jangan menyamakan SSE dengan kewajiban memakai native EventSource.

| Pertimbangan | Fetch POST + ReadableStream (misalnya NDJSON events) | Native EventSource + SSE |
|---|---|---|
| Question/history JSON | Sesuai POST existing | Constructor menerima URL/credentials, tidak menyediakan POST body; perlu desain tambahan |
| Satu attempt → satu response | Langsung sesuai | Pola job POST lalu GET stream biasanya dua request dan endpoint/state tambahan |
| Citation/error final event | JSON event bertipe `done` / `error` dapat membawa sources/request_id | SSE mendukung named event; tetap perlu success terminal aplikasi |
| Disconnect/retry | Retry hanya aksi user; tidak ada reconnect otomatis dari fetch | EventSource default reconnect harus dikendalikan agar tidak mengulang generation |
| Cancellation browser | AbortController/reader cancellation | `.close()` menghentikan koneksi EventSource |
| FastAPI/backend | StreamingResponse dapat mengirim iterator data | StreamingResponse dapat memakai framing SSE; dokumentasi juga menyebut implementasi EventSourceResponse pihak ketiga |
| Kompleksitas client | Decoder UTF-8 + buffer frame + state terminal | Native parsing lebih mudah, tetapi POST/history/reconnect menjadi tambahan desain |

Jika streaming disetujui kelak, **Fetch POST + ReadableStream dengan JSON event berbaris (NDJSON) paling dekat dengan project saat ini**. Ini pilihan transport bersyarat, bukan implementasi atau perubahan `/chat` sekarang. Tidak perlu WebSocket: komunikasi ini satu request, satu aliran response, tidak memerlukan channel dua arah persistent.

Fetch mendukung POST, body stream dan pembatalan melalui signal. Parser incremental harus menangani karakter UTF-8 dan frame yang terbelah/tergabung antar network chunk; satu network chunk bukan satu event. [MDN Fetch](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch). Native EventSource berbeda dalam constructor dan reconnect default. [MDN EventSource constructor](https://developer.mozilla.org/en-US/docs/Web/API/EventSource/EventSource), [MDN SSE](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events). StreamingResponse mendukung iterable/async iterable di stack Starlette/FastAPI yang ada. [Starlette responses](https://starlette.dev/responses/).

## 9. Cancellation / “Stop generating”

**Berhenti membaca di browser tidak sama dengan menghentikan pekerjaan model.** Saat ini tidak ada AbortController, cancellation token backend, atau request disconnect check di RAG. `api.chat()` sinkron; source FastAPI terpasang mengeksekusi sync endpoint melalui threadpool. `minta_generation()` dan `buat_embedding()` memakai blocking urllib, menunggu read lengkap dengan timeout 300 detik. Melepas await/browser connection tidak otomatis memutus worker thread atau upstream Ollama.

| Opsi | Yang mudah dihentikan di sisi user | Yang masih memerlukan pekerjaan backend |
|---|---|---|
| A | Membatalkan fetch/menutup tampilan pending, jika nanti dibuat | Propagasi cancellation ke rewrite, embedding, generation dan QC; mencegah call selanjutnya |
| B | Membatalkan reader setelah sebagian token terlihat | Disconnect-aware upstream reader, penutupan request Ollama, cleanup resource dan isolasi request; jangan menghentikan service/model global |
| C | Menghentikan delivery/rendering teks final | Pada saat delivery dimulai komputasi AI sudah selesai; tidak ada generation aktif yang dapat dihemat. Pembatalan sebelum finalisasi tetap sesulit A |

AbortController membatalkan fetch/body read di browser; itu tidak membuktikan inferensi Ollama telah berhenti. [MDN Fetch cancellation](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch#canceling_a_request). Penutupan upstream dan efek penghentian inferensi perlu diuji secara terpisah pada runtime lokal jika implementasi kelak disetujui; tidak diukur dalam audit ini. Mengganti `def` menjadi `async def` sambil mempertahankan blocking urllib tidak menyelesaikan cancellation.

Untuk C, label “Stop generating” saat delivery akan menyesatkan karena generation sudah selesai; yang dapat dihentikan saat itu adalah tampilan/pengiriman. Tidak ada tombol Stop atau perubahan transport yang dibuat pada 17B-B.

## 10. Error handling dan request_id 17A

Contract saat ini tetap: error koneksi/model yang keluar dari pipeline → HTTP 503 `AI_UNAVAILABLE`; upstream HTTP error → 502, timeout langsung → 504, dengan pesan aman AI yang sama. Kegagalan format/generation → `AI_GENERATION_FAILED`; database → `KNOWLEDGE_BASE_UNAVAILABLE`. `failure()` menulis penyebab/traceback ke logger `uvicorn.error`, menyertakan request_id/code/dependency, dan mengirim detail aman + code + request_id + header X-Request-ID.

**Detail aktual yang penting:** request_id dibuat setelah question nonkosong; response sukses sekarang hanya `{answer,sources}` dan tidak menambahkan ID ke success body/header. Tidak ada jaminan semua 400/422 memiliki request_id. Desain stream kelak perlu ID attempt konsisten pada header/event tanpa mengubah contract JSON existing secara diam-diam.

**Gagal sebelum response dimulai:** pertahankan HTTP status/JSON error 17A. Untuk C, seluruh pipeline dan pembentukan payload final harus selesai sebelum StreamingResponse mulai mengirim headers, sehingga dependency failure tetap dapat menjadi 503 normal. Jangan memasukkan pemanggilan pipeline pertama di dalam iterator yang baru berjalan sesudah headers sukses dikirim.

**Gagal setelah headers/stream dimulai:** status 200 yang sudah dikirim tidak dapat diganti menjadi 503. Source Starlette terpasang `StreamingResponse.stream_response()` mengirim `http.response.start` sebelum iterasi body. Bila koneksi masih dapat dipakai, terminal error aplikasi harus membawa code/detail aman/request_id; developer log menyimpan penyebab dan apakah prefix sudah terkirim. Jika koneksi benar-benar putus, error event mungkin tidak dapat dikirim: EOF tanpa terminal success harus ditangani sebagai incomplete oleh frontend. Ini desain future event, bukan contract baru yang diaktifkan.

Pada C, kegagalan AI/QC yang memang dilempar sudah terjadi sebelum streaming dimulai; risiko sesudahnya terutama delivery/serialisasi/disconnect. Validasi payload sebelum headers mengurangi risiko tersebut. Pada B, generation completion/selector failure juga bisa terjadi sesudah raw prefix terlihat. Fallback auxiliary existing tetap berlaku dan tidak boleh diubah menjadi aturan QC baru dalam pekerjaan streaming.

## 11. Integrasi yang diperlukan dengan UX 17B-A jika streaming dipilih nanti

State minimum konseptual:

```text
idle → waiting → receiving → completed
               ↘ failed / interrupted
```

- Request start: user bubble segera, progress 0/3/10 detik, tombol/retry terkunci seperti sekarang.
- Untuk C: **waiting tetap diperlukan sepanjang rewrite/retrieval/generation/QC/evidence**. Tidak ada konten jawaban yang aman dikirim lebih awal dari finalisasi.
- Saat potongan answer pertama benar-benar diterima: bersihkan progress timer/placeholder; buat satu bubble assistant yang diisi dengan text node. Headers saja bukan awal konten.
- Receiving: jangan tampilkan draft intermediate atau sources sementara, jangan commit history, jangan membuka tombol. Hormati posisi baca dan reduced-motion; screen reader tidak perlu mengumumkan setiap token.
- Terminal success: gunakan final answer authoritative yang lengkap, tampilkan sources final (termasuk sources kosong/metadata overview), commit pasangan history sekali, pulihkan controls. Jika sources dikirim terpisah, dianggap final hanya sesudah event terminal memastikan jawaban dan sources keduanya tersedia.
- Error/incomplete: hentikan reader/timer, tandai/hapus prefix nonfinal sesuai keputusan UI, tampilkan pesan aman, tidak commit history, pertahankan user bubble/draf dan retry snapshot lama. Late event dari attempt lama tidak boleh mengubah attempt baru.
- Retry: request baru eksplisit memakai question/history asal. Tidak perlu duplicate user bubble. Request baru tetap dicegah sampai attempt sebelumnya terminal/ditutup.

Option A memakai lifecycle 17B-A yang sudah ada, sehingga state receiving dan protokol event belum dibutuhkan.

## 12. Rekomendasi public-ready dan trade-offs

**Pilih Option A sebagai satu opsi utama sekarang.** Alasannya: sudah kompatibel dengan fallback QC, satu revision, evidence berbasis final answer, JSON safe error, retry/history dan simple maintenance. Sampel jawaban factual sukses median sekitar 184 karakter; tambahan protokol stream belum memiliki bukti manfaat user-facing yang terukur. Waktu tunggu median belasan detik memang nyata, tetapi C tidak mempercepat finalisasi dan B menambah jalur baru yang perlu diuji sangat hati-hati.

Public-ready berarti predictable completion, jawaban/sumber konsisten, error yang bisa dipahami, dan controls yang pulih. Streaming bukan syarat agar chatbot layak digunakan publik, dan bukan perbaikan untuk skor factual/citation 35/55. Mempertahankan A tidak menghilangkan keterbatasan kualitas atau latency existing; audit ini tidak menyatakan project sudah siap publik hanya berdasarkan UX.

Trade-off A: tidak ada jawaban parsial selama menunggu. Trade-off C bila kelak dipilih: lebih aman terhadap draft mutation, tetapi memberi efek bertahap setelah wait, membutuhkan terminal/error state, dan berpotensi memperlambat pembacaan jawaban pendek. Trade-off B: potensi isi muncul lebih awal pada sebagian request, dengan kompleksitas dua jalur serta penanganan output yang belum selesai. Tidak ada estimasi penghematan waktu tanpa data TTFT.

## 13. File yang mungkin perlu diubah pada implementasi mendatang

Untuk rekomendasi A, **tidak diperlukan perubahan streaming**. Jika pengguna kemudian menyetujui C:

- `api.py`: pilihan delivery yang kompatibel dan wrapper response setelah pipeline final; penanganan pre/post-header error dan request_id stream. JSON `/chat` lama harus tetap didukung, melalui mekanisme opt-in yang disetujui; tidak ditetapkan/diaktifkan sekarang.
- `frontend/app.js`: incremental reader/parser, satu bubble final-content, terminal commit, error/incomplete/retry/cancel lifecycle. `sourceUrl()`/schema source dapat tetap dipakai.
- `frontend/style.css`/`index.html`: hanya bila ada kebutuhan state/announcement kecil; bukan redesign atau prasyarat streaming.
- `test_api.py`, `test_frontend_history.cjs` dan test parser terpisah bila diperlukan; diagnostic/integrity manifest baru untuk perubahan yang disetujui nanti, tanpa menulis ulang freeze historis.

C dapat memakai `jawab_pertanyaan()` sebagai fungsi shared yang tetap mengembalikan hasil lengkap; tidak perlu mengubah prompt/model/verifier/selector. B justru memerlukan perubahan tambahan pada transport `rag_chat.minta_generation()`/adapter dan orchestration; ini salah satu alasan tidak memilih B saat ini. Tidak ada keharusan menambah dependency SSE atau WebSocket untuk desain Fetch tersebut.

## 14. Test yang harus dibuat jika streaming kelak disetujui

1. JSON `/chat` lama tetap sama; sukses, 400/422, 503 AI_UNAVAILABLE dan request_id error tetap benar.
2. Pipeline berjalan sekali; C tidak mengirim answer delta sebelum QC/revision/evidence selesai.
3. Verifier skipped/pass/revise/invalid dan revision gagal tetap memilih final text/fallback existing; selected sources cocok dengan text pilihan tersebut.
4. Decoder UTF-8 split multibyte, event terpotong, beberapa event dalam satu read, newline escaping dan tail buffer diproses benar.
5. Terminal `done` diperlukan; EOF tanpa done, malformed frame, source belum lengkap, duplicate/out-of-order event tidak dianggap sukses.
6. Pre-header dependency failure memakai HTTP JSON aman; post-header error/incomplete memakai safe UI dan log/ID yang konsisten, tanpa raw traceback.
7. History tidak bertambah pada prefix/error/cancel; final success commit tepat satu kali dan tetap dibatasi tiga turn.
8. Retry mempertahankan question/history snapshot dan user bubble; tidak ada auto-retry generation atau duplicate request simultan.
9. Controls terkunci sepanjang body read, pulih pada seluruh terminal path; timers/readers dibersihkan pada success/error/cancel.
10. Late event dari attempt lama diabaikan setelah retry/cancel; bubble/citation attempt baru tidak tertimpa.
11. Citation not-found sources=[] dan overview metadata tetap berlaku; link PDF existing tetap sama.
12. Response cepat tidak ditunda; long answer tidak memaksa scroll bila user membaca pesan lama; screen reader/reduced-motion/mobile tetap layak.
13. Cancellation browser dan cancellation upstream diuji terpisah; jangan mengklaim penghentian inferensi hanya dari reader yang ditutup. Untuk C, bedakan stop delivery dari stop model.
14. Seluruh regression 17A/17B-A/document lifecycle/RAG dan integrity corpus/artifact historis lulus. Model asli hanya dipakai bila pengujian live terpisah telah diotorisasi; unit/parser tests tetap mock.

Tidak ada test tersebut diimplementasikan sekarang. Existing 347 test yang lulus pada 17B-A adalah bukti historis dari receipt/log tahap itu, bukan suite yang dijalankan ulang pada audit ini.

## 15. Integrity dan stop condition

Verifikasi offline membandingkan hash sebelum/sesudah semua file project yang sudah ada, termasuk runtime, frontend, tests, documents, active database files, backup, hasil/manifest benchmark dan diagnostic lama. File baru tahap ini hanya laporan, helper analisis dan tiga JSON preflight/stats/integrity. Tidak membuka client ChromaDB, tidak memuat runtime aplikasi, tidak melakukan ingestion atau model call.

Hash PDF aktif juga dibandingkan dengan manifest historis: tetap **10 PDF**. Receipt 17B-A mencatat **40 halaman, 80 records/embeddings, dimensi 1024**, logical database fingerprint `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`. Audit ini tidak menghitung ulang isi collection melalui client; ia memastikan byte file database tidak berubah sepanjang audit. Ini membuktikan tidak ada modifikasi oleh pekerjaan ini, bukan pengukuran collection live baru.

[Receipt integrity 17B-B](diagnostics/streaming_decision_17b_b_integrity.json) memuat jumlah file, perubahan nol, SHA laporan/statistik dan indikator zero model calls/benchmark. Helper membaca file project dan hanya menulis artifact diagnostic; mode analisis menolak overwrite preflight yang sudah ada. Verifikasi akhir dapat dibaca ulang dengan `node diagnostics/audit_streaming_decision_17b_b.cjs --finalize`.

Keterbatasan: satu benchmark historis, tidak ada production telemetry/TTFT, tidak ada A/B UX study atau uji cancellation live, dan frekuensi QC tidak boleh digeneralisasi ke seluruh pertanyaan publik. Browser/proxy buffering pada deployment streaming juga belum diukur karena belum ada streaming/deployment pada tahap ini.

**STOP setelah laporan dan integrity selesai. Tidak ada implementasi 17B-C; tunggu persetujuan pengguna.**
