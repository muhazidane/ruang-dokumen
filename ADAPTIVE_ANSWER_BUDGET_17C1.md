# Tahap 17C-1 — Adaptive Answer Token Budget

Status: selesai. Satu run resmi 55 kasus, hasil **34/55 (61,82%)**, dibanding 16F-B **35/55 (63,64%)**. Tidak dilakukan tuning setelah smoke/hasil benchmark. Tambahan kapasitas menghilangkan satu truncation generation, tetapi belum meningkatkan kualitas keseluruhan.

## Scope dan konfigurasi

Satu-satunya perubahan runtime produksi berada pada `generation_context.budget_generation`. `rag_chat.py` sudah memakai helper ini untuk draft dan revision; tidak diperlukan sistem budget paralel atau perubahan transport.

| Kelas | Sebelum | Sesudah: maksimum output |
| --- | --- | --- |
| Fakta langsung single-topic | 256 | 384 |
| Premis + pertanyaan lanjutan | 384 | 768 |
| Penjelasan/prosedur/perbandingan/exception satu topik | Biasanya 256, atau 384 bila memenuhi heuristik premis | 768 |
| Multi-topic | 512 | 1024 |
| Explicit lintas dokumen / permintaan lengkap banyak aspek | Tidak memiliki kelas khusus | 1024 |

Mapping terpusat: `ANSWER_BUDGETS = {"simple": 384, "medium": 768, "complex": 1024}`. Angka ini adalah batas maksimum, bukan target panjang jawaban. Output tetap dapat berhenti lebih awal.

Urutan keputusan:

1. Route `multi_topic` atau beberapa subquery → complex.
2. Permintaan eksplisit lintas/antar/beberapa/seluruh dokumen, atau wording lengkap dengan minimal tiga kelompok aspek → complex. Kelompok aspek: syarat, prosedur, tenggat, approval, pengecualian.
3. Heuristik premis + permintaan existing, atau `perlu_verifikasi` existing → medium.
4. Wording penjelasan/prosedur/perbandingan/pengecualian atau permintaan lengkap satu prosedur → medium.
5. Selainnya → simple.

Tidak ada classifier LLM baru, lookup ID evaluation, atau perubahan hasil router. “Jelaskan jatah cuti saya” mendapat 768, bukan 1024. “Jelaskan prosedur cuti secara lengkap” mendapat 768; “prosedur reimbursement dari awal sampai akhir termasuk tenggat dan approval” mendapat 1024 karena mencakup tiga kelompok aspek. Helper tetap menerima original question dan route sebagaimana integrasi existing; kebijakan rewriting tidak diubah.

## Auxiliary, prompt, model, dan timeout

Rewriter tetap 256, verifier 192, evidence selector 256. Default `GENERATION_BUDGET` di luar scope jawaban tetap 256 agar rewriting tidak ikut naik. Revision memakai kelas budget draft yang sama, melalui closure existing.

Model lokal tetap `qwen3:4b-instruct`; embedding `qwen3-embedding:0.6b`; `temperature=0`, `think=false`, non-streaming. Prompt generation/revision/verifier/selector, fallback, validasi, serta trigger verifier tidak berubah.

Timeout `urlopen(..., timeout=300)` dipertahankan. Ini timeout transport existing per request model, bukan deadline end-to-end seluruh RAG. Tidak dibuat unlimited atau dinaikkan tanpa bukti kebutuhan. Dampak latency dan timeout aktual dilaporkan di bawah.

Provider Luna historis tidak dijadikan default dan batas 512 pada adapter benchmark Luna tidak dilonggarkan. Dua integration fixture historis Luna secara eksplisit memakai budget lama 512 agar tetap menguji kontrak transport benchmark tersebut; test local Qwen baru membuktikan pengiriman budget expanded yang sebenarnya.

## Smoke lokal: empat request, tanpa pengulangan

Semua HTTP 200. Angka token berikut berasal dari receipt Ollama, bukan estimasi panjang teks.

| Pertanyaan | Budget draft | `eval_count` draft | `done_reason` draft | End-to-end |
| --- | --- | --- | --- | --- |
| Berapa jatah cuti tahunan? | 384 | 7 | stop | 19,661 s |
| Jelaskan prosedur cuti secara lengkap. | 768 | 741 | stop | 23,834 s |
| Jelaskan prosedur reimbursement dari awal sampai akhir termasuk tenggat dan approval. | 1024 | 460 | stop | 21,210 s |
| Jelaskan perbedaan reimbursement dan corporate card beserta aturan penggunaannya. | 1024 | 173 | stop | 24,820 s |

Keempat draft tidak terpotong. Smoke pertama menjawab “12 hari kerja.” tetapi sources kosong walaupun selector stop normal. Smoke kedua merinci hak 12 hari setelah 3 bulan, pengajuan 3 hari kerja, Head of Division, setengah hari/carry-over, darurat/sakit, dan WFH. Cakupannya lebih luas tetapi terlalu melebar ke kehadiran/WFH, mengulang konflik jadwal/pengingat akhir, dan kehilangan kualifikasi “hari kerja” pada beberapa kalimat tentang 5 hari cuti dan 2 hari sakit. Ini bukan bukti jawaban sepenuhnya grounded tanpa kekurangan.

Smoke reimbursement menyebut 30 hari kalender, dinas domestik 5/internasional 10 hari kerja, Director untuk darurat, pertanggungjawaban 7 hari kalender, serta larangan double claim. Namun primary/context smoke tidak memuat halaman 2 SOP reimbursement: threshold approval >Rp1 juta dan waktu Finance 3/7 hari kerja tidak tersedia. Jawaban mengakui rincian approval tidak tersedia; tambahan budget tidak menyelesaikan missing context. Syarat alasan bisnis tertulis pada darurat tidak disebutkan dan ringkasan akhir menghilangkan sebagian satuan kalender.

Smoke perbandingan tetap ringkas 173 token. Fakta inti dua jalur pembayaran, 30 hari kalender, bukti kartu 5 hari kerja, larangan pribadi/double claim ada pada context. Tidak semua aturan penggunaan yang tersedia dirinci. Verifier kedua smoke terakhir pass; selector smoke keempat mencapai 256/`length` lalu memakai fallback existing. Ini truncation auxiliary, bukan draft; budget selector tidak diubah.

Raw trace/jawaban/context: [adaptive_budget_smoke_17c1.json](diagnostics/adaptive_budget_smoke_17c1.json).

## Automated regression sebelum live run

**368 test lulus, 0 gagal:** 321 Python unittest + 42 Node frontend + 5 mock transport historis. Mapping test memakai subtest untuk fakta, prosedur, explanation, comparison, exception/risky, multi-topic, cross-document, complete request, dan wording “jelaskan”. Integration test memeriksa payload draft/revision 1024, verifier 192, selector 256, rewriting 256, local default, temperatur, JSON mode, timeout, serta reset ContextVar.

Seluruh regression dokumen 17C, chat/history/progress/clickable citation ikut lulus. Ekspektasi budget lama pada test local diupdate; hash guard mengakui hanya hash helper baru yang eksak dan tetap menolak delta non-scope. Percobaan suite awal menemukan satu ekspektasi lama 256 pada test observer prosedur; diupdate ke 768, lalu seluruh suite lulus sebelum freeze/live run.

Log final: [.qa_adaptive_budget_17c1_tests.log](.qa_adaptive_budget_17c1_tests.log).

## Freeze dan metodologi satu benchmark

Snapshot sebelum perubahan: [adaptive_budget_preflight_17c1.json](diagnostics/adaptive_budget_preflight_17c1.json). Delta produksi eksak: [adaptive_budget_delta_17c1.json](diagnostics/adaptive_budget_delta_17c1.json). Manifest setelah tests dan sebelum smoke/benchmark: [adaptive_budget_manifest_17c1.json](diagnostics/adaptive_budget_manifest_17c1.json).

Runner baru memanggil `evaluate_v2.run_case`, `score_case`, dan dataset `evaluation_v2_cases.json` existing tanpa mengubah scorer. Setiap kasus menjalani POST `/chat` existing dengan observer read-only, context expansion ±2, prompt, verifier dan selector existing. Observer merekam model, phase, budget, completion reason, token, elapsed dan duration Ollama; memblokir cloud provider. Hasil disimpan atomik setiap kasus. Runner menolak overwrite atau fresh rerun jika file hasil sudah ada.

Baseline utama: hasil resmi 16F-B **35/55 = 63,64%**. Ini strict all-check score, termasuk citation; bukan answer-only score. Tidak ada benchmark kedua untuk mencari hasil lebih baik.

## File dan batas perubahan

Produksi: hanya `generation_context.py`. Mapping dan heuristik budget di helper existing diperluas; tidak ada file produksi baru. Frontend, `api.py`, ingestion, chunker, embedding, retrieval, router, rewriter, context expansion, `rag_chat.py`, provider, verifier, selector, dan prompt tetap identik dengan kondisi 17C.

Test baru: `test_adaptive_budget_17c1.py`. Test yang diupdate: `test_reliability_14d.py`, `test_answer_verifier.py`, `test_full_luna.py`, `test_llm_provider.py`, `test_api.py`, `test_twohop_expansion.py`.

Diagnostic baru: `diagnostics/run_adaptive_budget_17c1.py`, `diagnostics/analyze_adaptive_budget_17c1.py`, snapshot/delta/manifest, smoke trace, hasil/analisis/integrity JSON, log tests/smoke/benchmark, dan laporan ini. File hasil resmi baru terpisah: `evaluation_v2_result_17c1_adaptive_budget.json`; file lama tidak ditimpa.

## Hasil resmi dan perbandingan kualitas

Run dimulai 21 Oktober 2026 09:45:22 UTC dan selesai 09:59:08 UTC (16:45–16:59 WIB). Seluruh 55 kasus dieksekusi tepat satu kali, urutan/dataset/scorer sama. Hasil: [evaluation_v2_result_17c1_adaptive_budget.json](evaluation_v2_result_17c1_adaptive_budget.json). Analisis offline: [adaptive_budget_analysis_17c1.json](diagnostics/adaptive_budget_analysis_17c1.json).

| Metrik | 16F-B | 17C-1 |
| --- | --- | --- |
| Strict overall | 35/55 (63,64%) | 34/55 (61,82%) |
| Answer factual correctness | 37/49 | 37/49 |
| Procedure completeness | 1/5 | 1/5 |
| Multi-topic correctness | 4/4 | 3/4 |
| Comparison correctness | 4/5 | 5/5 |
| Cross-document source coverage | 4/4 | 4/4 |
| Exception rule correctness | 2/5 | 2/5 |
| False premise correctness | 2/4 | 2/4 |
| Follow-up / topic switch | 4/4 dan 4/4 | 4/4 dan 4/4 |
| Not-found / overview | 4/4 dan 2/2 | 4/4 dan 2/2 |
| Citation availability | 45/49 | 46/49 |
| Citation evidence correctness | 35/49 | 34/49 |
| Retrieval hit@1 / hit@3 | 47/49 dan 49/49 | 47/49 dan 49/49 |

Pass→fail hanya **MT02**. Fail→pass **tidak ada**; 54 status lainnya sama. Penurunan strict overall adalah 1 kasus / 1,82 percentage point. CP04 membaik pada jawaban dan HTTP tetapi tetap gagal strict score karena citation.

MT02 memakai 1024 tetapi berhenti pada 126 token. Context memiliki registrasi IT, MFA/VPN, dan pelaporan 1 jam; jawaban baru menyebut registrasi/pelaporan tetapi melewatkan MFA/VPN. Verifier menghasilkan pass. Selector mencapai `length`, lalu fallback memilih excerpt yang tidak mendukung seluruh fakta registrasi. Ini regresi isi + citation dengan context yang sama, bukan karena kehabisan output generator.

Seluruh **primary_rows dan context_rows identik** dengan 16F-B untuk 55 kasus. Field string `generation_context` pada artifact berbeda/absen hanya untuk CP04: observer lama baru menyimpan field setelah generation berhasil, sedangkan CP04 baseline melempar truncation sebelum callback. Kesamaan context input CP04 dibuktikan oleh rows yang identik; absennya field lama bukan bukti retrieval/context berubah.

## Audit prosedur dan kelengkapan

| Kasus | Temuan sebelum/sesudah |
| --- | --- |
| PR01 | Jawaban sama; menyebut 3 hari kerja dan Head of Division, melewatkan atasan langsung meski ada di context. Tetap gagal kelengkapan. |
| PR02 | Jawaban sama dan lengkap menurut gold: bukti, 30 hari kalender, atasan + Head of Division. Tetap lulus. Terdapat pengulangan paragraf dan bullet. |
| PR03 | Jawaban sama; pelaporan/blokir ada, remote wipe terlewat meski context memuatnya. Tetap gagal. |
| PR04 | Jawaban sama dan terlalu umum; verifikasi sebelum PO ada tetapi identitas/rekening/legalitas vendor tidak dirinci. Tetap gagal. |
| PR05 | Jawaban sama; handover 5 hari tidak masuk context sehingga tidak terjawab. Evidence excerpt juga tidak mendukung semua klaim. Tetap gagal. |
| CP04 | Baseline draft 256/length → HTTP 502. Sekarang 768, output 369/stop → HTTP 200. Jawaban menjelaskan persiapan HR/IT sebelum onboarding dan handover/pencabutan akses/pengembalian aset saat offboarding. Comparison metric lulus, tetapi strict case tetap gagal citation. |

Kapasitas baru terlihat berguna pada smoke prosedur cuti dan CP04 yang sebelumnya benar-benar terpotong. Namun lima kasus prosedur resmi menghasilkan jawaban yang identik dengan baseline dan completeness tetap 1/5. Keberadaan ruang output tambahan tidak menjamin model menggunakannya untuk fakta yang diperlukan.

## Budget dan actual output token

Dua overview tidak melakukan generation. Terdapat 53 draft dan 1 revision; rewriter dihitung terpisah. Normalisasi phase offline memakai `trace.generation_calls` evaluator existing: receipt historis ContextVar dapat melabel rewriting sebagai generation, sehingga tidak boleh dihitung mentah sebagai draft.

| Budget | Draft | Revision | Total answer calls |
| --- | --- | --- | --- |
| 384 | 15 | 0 | 15 |
| 768 | 23 | 1 | 24 |
| 1024 | 15 | 0 | 15 |
| Total | 53 | 1 | 54 |

Seluruh **54/54** answer calls memiliki `done_reason=stop`; **0** answer token-limit hit. Baseline memiliki 53 stop + 1 length (CP04). Total actual output answer tokens baseline 3.996 → baru 3.882.

| Distribusi answer `eval_count` | 16F-B | 17C-1 |
| --- | --- | --- |
| Jumlah call terukur | 54 | 54 |
| Minimum | 6 | 6 |
| Median | 46 | 37,5 |
| Mean | 74 | 71,89 |
| Maximum | 256 | 369 |

Distribusi baru: 21 call memakai ≤32 token, 21 memakai 33–128, 11 memakai 129–256, dan 1 memakai >256. Jadi budget besar tidak membuat semua jawaban menjadi panjang. Smoke terpisah tidak dicampur dengan statistik benchmark; smoke cuti mencapai 741 token.

## Verifier, revision, selector, dan token limit auxiliary

| Verifier verdict | 16F-B | 17C-1 |
| --- | --- | --- |
| skipped | 25 | 25 |
| pass | 19 | 20 |
| revise | 1 | 1 |
| invalid/fallback | 7 | 7 |
| not reached | 3 | 2 |

Kedua run masing-masing mencoba satu revision (FP03), dan request revision selesai normal. Keberhasilan request revision bukan jaminan kebenaran jawaban: FP03 tetap gagal false-premise karena final answer hanya menyebut tenggat bukti dan kehilangan koreksi larangan penggunaan pribadi yang ada di draft.

Verifier tetap 192: length hit 4 → 2 (baru XD01, XD03). Lima invalid verifier lainnya pada run baru berhenti normal tetapi gagal validasi. Selector tetap 256: length hit 13 → 12 (PR05, MT01, MT02, MT03, CP02, CP05, XD01, XD02, XD04, EX05, CI03, CI04). Seluruh length hit baru berjumlah 14 dan semuanya auxiliary. Fallback existing tetap berjalan; tidak ada kenaikan budget auxiliary atau perubahan validasi.

Total panggilan model resmi baru 135: 53 draft, 1 revision, 28 verifier, 48 evidence, 5 rewriting. Semua lokal. Smoke adalah 4 draft + 2 verifier + 4 evidence, dicatat terpisah.

## Latency dan timeout

| End-to-end per kasus (55 kasus, termasuk overview) | 16F-B | 17C-1 |
| --- | --- | --- |
| Mean | 15,077 s | 14,955 s |
| Median | 13,830 s | 14,519 s |
| Maximum | 28,281 s | 27,795 s |
| Timeout | 0 | 0 |

Mean berubah sekitar −0,8%; median sekitar +5,0%. Tidak terlihat kenaikan latency drastis pada run ini. Mean durasi request draft dari metadata Ollama `total_duration` sekitar 2,975 → 2,909 detik; ini termasuk load/prompt/output request, bukan waktu decoding murni. Raw `eval_duration` tersedia pada receipt baru untuk pemeriksaan terpisah.

Perbandingan satu run lintas waktu dipengaruhi cache, scheduling, dan kondisi mesin; angka ini tidak membuktikan budget baru lebih cepat. Timeout transport 300 detik tetap jauh di atas observasi smoke/benchmark ini. Sebagian besar draft berhenti jauh sebelum maksimum, sehingga hasil juga tidak membuktikan semua output 1024 token pada semua kondisi mesin pasti selesai sebelum timeout. Progress UX 17B-A tetap dipakai; tidak ada perubahan frontend atau streaming.

## Collateral damage dan keterbatasan audit

- **Panjang:** mean panjang final answer HTTP 200 sekitar 246,5 → 250,9 karakter; median 169,5 → 147. Maximum 695 → 1.305 karakter, terutama CP04 yang sebelumnya error. Denominator lama 54 jawaban dan baru 55, sehingga bukan perbandingan pasangan sempurna. Smoke cuti menunjukkan satu jawaban yang terlalu melebar.
- **Repetition:** PR02 tetap mengulang; smoke cuti dan reimbursement memiliki ringkasan/poin berulang. Tidak ada repetisi loop panjang yang terlihat pada contoh yang diperiksa. Tidak dibuat skor repetisi palsu.
- **Unsupported/overgeneralized claims:** CP05 mencampur persetujuan CHRO khusus promosi di luar siklus menjadi kalimat kebutuhan promosi umum. Kata CHRO memang ada di context, tetapi cakupan kondisinya tidak dipertahankan. Smoke cuti kehilangan kualifikasi satuan hari kerja. Scorer tidak menandai forbidden claim pada kedua run; itu bukan bukti seluruh klaim bebas masalah semantik.
- **Revision frequency:** tetap satu, tidak meningkat. FP03 menunjukkan revision tetap dapat kehilangan koreksi premis.
- **Evidence:** citation availability membaik satu kasus karena CP04 sekarang punya response, tetapi evidence correctness turun satu. Selector masih sering mencapai limit; budget jawaban yang lebih besar belum menyelesaikan dukungan klaim/excerpt.
- **Grounding:** primary/context identik; kehilangan detail masih dapat berasal dari generation atau missing context. PR05 dan smoke reimbursement menunjukkan keterbatasan yang tidak dapat diperbaiki hanya dengan token.
- **Causal confidence:** temperatur 0 tidak menjamin output lintas run identik. Banyak perubahan wording kecil dan satu regresi tercatat; satu benchmark bukan pengukuran variance. Tidak dijalankan ulang untuk memilih hasil yang lebih baik.
- Audit manual berfokus pada prosedur, delta, smoke, dan contoh collateral; tidak memakai semantic judge baru atau mengklaim audit entailment lengkap setiap klaim pada 55 jawaban. Scorer/dataset tidak diubah.

## Per-case delta (seluruh 55)

P = strict pass; F = strict fail. “Sama” berarti status pass/fail sama, bukan teks jawaban identik. Detail checks, jawaban sebelum/sesudah, dan latency tersedia dalam analysis JSON.

| ID | Kategori | 16F-B | 17C-1 | Budget draft | Delta |
| --- | --- | --- | --- | --- | --- |
| SF01 | single_fact | F | F | 384 | Sama |
| SF02 | single_fact | P | P | 384 | Sama |
| SF03 | single_fact | P | P | 384 | Sama |
| SF04 | single_fact | P | P | 768 | Sama |
| SF05 | single_fact | P | P | 384 | Sama |
| SF06 | single_fact | P | P | 768 | Sama |
| SF07 | single_fact | P | P | 384 | Sama |
| SF08 | single_fact | P | P | 768 | Sama |
| SF09 | single_fact | P | P | 768 | Sama |
| SF10 | single_fact | P | P | 384 | Sama |
| PR01 | procedure | F | F | 768 | Sama |
| PR02 | procedure | P | P | 768 | Sama |
| PR03 | procedure | F | F | 768 | Sama |
| PR04 | procedure | F | F | 384 | Sama |
| PR05 | procedure | F | F | 1024 | Sama |
| MT01 | multi_topic | P | P | 1024 | Sama |
| MT02 | multi_topic | P | F | 1024 | P -> F |
| MT03 | multi_topic | F | F | 1024 | Sama |
| MT04 | multi_topic | F | F | 1024 | Sama |
| CP01 | comparison | F | F | 768 | Sama |
| CP02 | comparison | F | F | 1024 | Sama |
| CP03 | comparison | P | P | 1024 | Sama |
| CP04 | comparison | F | F | 768 | Sama |
| CP05 | comparison | P | P | 1024 | Sama |
| XD01 | cross_document | F | F | 1024 | Sama |
| XD02 | cross_document | P | P | 1024 | Sama |
| XD03 | cross_document | F | F | 1024 | Sama |
| XD04 | cross_document | F | F | 1024 | Sama |
| EX01 | exception_rule | P | P | 768 | Sama |
| EX02 | exception_rule | F | F | 768 | Sama |
| EX03 | exception_rule | F | F | 768 | Sama |
| EX04 | exception_rule | F | F | 768 | Sama |
| EX05 | exception_rule | F | F | 1024 | Sama |
| FP01 | false_premise | F | F | 768 | Sama |
| FP02 | false_premise | P | P | 768 | Sama |
| FP03 | false_premise | F | F | 768 | Sama |
| FP04 | false_premise | P | P | 768 | Sama |
| FU01 | conversation_followup | P | P | 384 | Sama |
| FU02 | conversation_followup | P | P | 768 | Sama |
| FU03 | conversation_followup | P | P | 384 | Sama |
| FU04 | conversation_followup | P | P | 384 | Sama |
| TS01 | topic_switch | P | P | 768 | Sama |
| TS02 | topic_switch | P | P | 384 | Sama |
| TS03 | topic_switch | P | P | 768 | Sama |
| TS04 | topic_switch | P | P | 768 | Sama |
| NF01 | not_found | P | P | 768 | Sama |
| NF02 | not_found | P | P | 384 | Sama |
| NF03 | not_found | P | P | 384 | Sama |
| NF04 | not_found | P | P | 768 | Sama |
| OV01 | overview | P | P | tanpa generation | Sama |
| OV02 | overview | P | P | tanpa generation | Sama |
| CI01 | citation | F | F | 384 | Sama |
| CI02 | citation | P | P | 384 | Sama |
| CI03 | citation | P | P | 1024 | Sama |
| CI04 | citation | P | P | 1024 | Sama |

## Integritas dan rekomendasi

Seluruh check final bernilai true: file existing di luar izin, delta helper eksak, default lokal, database logical snapshot, PDF, historical files, backup, harness, dataset, scorer, frozen runtime/tests/runner. Bukti: [adaptive_budget_integrity_17c1.json](diagnostics/adaptive_budget_integrity_17c1.json). Hash sebelum/sesudah helper ada pada delta, dan salinan helper lama tersimpan di `diagnostics/generation_context_before_17c1.txt`.

Corpus tetap **10 PDF, 40 halaman, 80 record, 80 embedding, 1024 dimensi**, 80 ID unik, tanpa re-index. Fingerprint logical tetap:

```text
0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683
```

Pemeriksaan ini membuktikan isi logis database dan hash PDF/artifact historis; tidak mengklaim seluruh file storage internal Chroma byte-identical. Hasil 16F-B/16E dan artifact lama tidak ditimpa. UI dokumen 17C tetap byte-identical. Tidak ada cloud request, model switching, atau perubahan selain budget helper yang diizinkan.

**Rekomendasi:** 384/768/1024 layak sebagai kapasitas jawaban yang dibatasi, karena CP04 tidak lagi terpotong dan sebagian besar jawaban tetap singkat. Namun **belum layak disahkan sebagai peningkatan kualitas atau baseline quality baru**: strict score turun 35→34, completeness prosedur tetap 1/5, dan risiko omission/conditional scope/citation tetap ada. Pertahankan 16F-B sebagai rujukan kualitas resmi; konfigurasi eksperimen yang diminta dibiarkan terpasang tanpa tuning atau rollback diam-diam. Keputusan mempertahankan sebagai baseline produk memerlukan penilaian pengguna atas trade-off ini, bukan benchmark ulang pada tahap ini.

Untuk menjalankan aplikasi tetap gunakan `python -m uvicorn api:app --reload`. Benchmark resmi sudah selesai; runner akan menolak overwrite file hasil. Jangan menghapus hasil untuk memaksa benchmark kedua.

Tahap 17C-1 selesai dan STOP. Tidak dilanjutkan ke 17D, kenaikan 2048, prompt tuning, budget selector/verifier, perubahan context, atau benchmark kedua.
