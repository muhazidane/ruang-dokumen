# Tahap 16D — Generator-only A/B: Qwen vs GPT-6 Luna

Pengukuran selesai pada 20 Oktober 2026. **Qwen16C: 33/55 (60,00%); Luna16D: 39/55 (70,91%)**. Kenaikan bersih 6 kasus / 10,91 percentage points. Terdapat 7 fail→pass, 1 pass→fail, 15 keduanya fail, dan 32 keduanya pass. Tidak ada tuning setelah melihat hasil.

Ini adalah **Mode 1 — generator only**, bukan pengukuran seluruh komponen LLM menggunakan Luna. Default runtime aplikasi dan UI tetap Qwen. Mode 2 tidak dijalankan.

## Konfigurasi dan isolasi variabel

| Komponen | Qwen16C | Luna16D |
| --- | --- | --- |
| Generator draft + revisi jika diminta verifier | `qwen3:4b-instruct` | **`gpt-6-luna`** |
| Query rewriter | Qwen | Qwen, heuristik/validasi/retry sama |
| Answer verifier | Qwen | Qwen, logic/prompt/budget192 sama |
| Evidence selector | Qwen | Qwen, rules/prompt/budget256/excerpt350 sama |
| Embedding | `qwen3-embedding:0.6b` | sama, lokal |
| ChromaDB / smart chunks / PDF | 80 / 80 / 10 | sama, tidak re-index |
| Top K / routing / expansion / checklist | baseline16C | sama |
| Budget jawaban | 256 / 384 / 512 | 256 / 384 / 512 |
| Sampling / reasoning | temperature0, thinkfalse | temperature0, reasoning.effort=none |

SDK resmi OpenAI **3.35.1**, **Responses API** (`client.responses.create`, endpoint `https://api.openai.com/v1/responses`). System prompt dipetakan ke `instructions`, prompt/context yang sama ke `input`, dan `num_predict` ke `max_output_tokens`. Tidak ada system instruction khusus Luna, tools tambahan, conversation, streaming, atau previous response ID. `store=False`, timeout120detik. SDK automatic retries dinonaktifkan; adapter sendiri membatasi retry transient paling banyak3attempt dengan backoff1/2detik. Authentication/model-access/nontransient error langsung menghentikan benchmark tanpa model fallback.

Responses API menghitung batas output termasuk reasoning; pemilihan `reasoning.effort="none"` dilakukan **sebelum benchmark** untuk menyamai Qwen non-thinking. Angka token memakai tokenizer masing-masing, sehingga batas jumlah token sama tidak menjamin jumlah kata persis sama. [Responses API reference](https://developers.openai.com/api/reference/python/resources/responses/methods/create), [panduan parameter reasoning/sampling](https://developers.openai.com/api/docs/guides/deployment-checklist).

`OPENAI_MODEL` wajib **persis** `gpt-6-luna`: nilai kosong, alias lain, kapitalisasi berbeda, maupun trailing space ditolak sebelum client/network dan diperiksa lagi sebelum setiap call. Model response juga divalidasi terhadap Luna, bukan model lain. Semua56response aktual menyebut `gpt-6-luna` persis. Tidak ada fallback ke Astra/Sol/model lain.

## Preflight dan input yang dibekukan

Satu request kecil: `Balas hanya dengan kata: OK`, maxoutput32, response **OK**, statuscompleted, requested/returned model `gpt-6-luna`, input13/output5/cached0/reasoning0 tokens. Benchmark55 baru dimulai setelah preflight berhasil.

Dataset `evaluation_v2_cases.json` dan scorer `evaluate_v2.py` dipakai ASLI. SHA-256:

- Dataset: `ad0455a6a9c49b8fcd513a243891cb8aa5d620c68e0bafe0cdd8276a1c38a0a2`
- Scorer: `03b2cc8d8fd62572a88d072450b2582b41ceb3ddb294467a6ea3f78e6b8331e7`

Adapter `evaluate_16d.py` memanggil runner HTTP `/chat`, scorer, metric summary, dan diagnosis lama tanpa menduplikasi RAG. Pemilihan generator melalui ContextVar hanya dalam scope benchmark; diwariskan ke thread FastAPI dan dikembalikan setelah request. Rewriter/verifier/evidence tetap langsung melalui transport Qwen lama. Revisi jawaban memakai generator Luna dengan prompt/budget revisi lama.

Standalone query, primary chunk IDs beserta urutan, dan expanded context IDs sama **55/55** dengan16C. System prompt draft sama untuk seluruh53call generation. Pasangan generation question/context tersedia dan sama pada52kasus generation; CP04 lama terpotong sebelum observer16C menyimpan pasangan itu. Field comparison `generation_input_equal=false` padaCP04 berarti trace lama tidak tersedia, bukan bukti perubahan retrieval/context. Dua overview deterministik tidak memanggil generator.

Manifest engine, dataset, PDF dan database dibekukan sebelum live call. Setelah evaluation semuanya masih identik.

## Seluruh metrik resmi

| Metrik | Qwen16C | Luna16D |
| --- | ---: | ---: |
| Overall | 33/55 (60,00%) | **39/55 (70,91%)** |
| Retrieval Hit@1 | 47/49 (95,92%) | 47/49 (95,92%) |
| Retrieval Hit@3 | 49/49 (100,00%) | 49/49 (100,00%) |
| Answer factual correctness | 36/49 (73,47%) | 42/49 (85,71%) |
| Procedure completeness | 1/5 (20,00%) | 4/5 (80,00%) |
| Multi-topic | 4/4 (100,00%) | 4/4 (100,00%) |
| Comparison | 4/5 (80,00%) | 5/5 (100,00%) |
| Cross-document source coverage | 4/4 (100,00%) | 4/4 (100,00%) |
| Exception | 2/5 (40,00%) | 2/5 (40,00%) |
| False premise | 1/4 (25,00%) | 3/4 (75,00%) |
| Follow-up | 4/4 (100,00%) | 4/4 (100,00%) |
| Topic switch | 4/4 (100,00%) | 4/4 (100,00%) |
| Not-found | 4/4 (100,00%) | 4/4 (100,00%) |
| Helpful not-found | 4/4 (100,00%) | 4/4 (100,00%) |
| Overview | 2/2 (100,00%) | 2/2 (100,00%) |
| Citation availability | 45/49 (91,84%) | 49/49 (100,00%) |
| Citation correctness | 34/49 (69,39%) | 36/49 (73,47%) |
| Citation source coverage | 45/49 (91,84%) | 49/49 (100,00%) |

Denominator49 mengecualikan4not-found dan2overview. Hit@K hanya mengukur filename, bukan seluruh span fakta. Source coverage bukan bukti entailment semua klaim. Helpful not-found pada rubric lama menerima fallback standar; tidak mengukur tingkat bantuan lanjutan. Metrik kategori dapatPASS walau overall kasus gagal citation.

## Per-case delta

**Qwen fail → Luna pass (7):**

| ID | Temuan |
| --- | --- |
| SF01 | Jawaban cuti menjadi kalimat lengkap; selector Qwen yang sama kini bisa memberi evidence, bukan numeric-only tanpa source. |
| PR01 | Approval atasan langsung + Head of Division dan leadtime3hari lengkap. |
| PR03 | Laporan ke Security/ServiceDesk,1jam,blokir akun/sesi danwipe lengkap. |
| PR04 | Verifikasi vendor legalitas,rekening,konflik,layanan sebelumPO lengkap. |
| MT04 | WFH2hari dan reviewApril benar; citation kini lolos. Qwen sebelumnya juga benar pada isi jawaban. |
| FP03 | Premis corporate card boleh untuk pribadi dikoreksi; tenggat5hari tetap benar. |
| CI01 | Citation cuti tersedia dengan jawaban kalimat lengkap. |

**Qwen pass → Luna fail (1): TS04.** Jawaban vendor lengkap, kedua gold facts didukung evidence. Luna menambah klaim benar bahwaPO terbit setelahapproval dan pemilihan vendor lengkap. Citation06p2c3 tepat mendukung klaim tambahan itu, tetapi scorer menolaknya karena bukan gold vendor-verification fact. Ini **raw regression**, dengan audit yang tidak menemukan regresi factual pada klaim tersebut. Skor resmi tetapFAIL.

**Keduanya fail (15):** PR05, MT02, MT03, CP01, CP02, CP04, XD01, XD03, XD04, EX02, EX03, EX04, EX05, FP01, FP02.

**Keduanya pass (32):** SF02, SF03, SF04, SF05, SF06, SF07, SF08, SF09, SF10, PR02, MT01, CP03, CP05, XD02, EX01, FP04, FU01, FU02, FU03, FU04, TS01, TS02, TS03, NF01, NF02, NF03, NF04, OV01, OV02, CI02, CI03, CI04.

## Audit manual dan sisa failure

Audit32kasus mencakup seluruh kasus berubah, seluruh16failure Luna, semua5procedure,5comparison,5exception,4false-premise, serta kasus citation cuti, tender, extra claims dan truncation. Audit tidak melakukan rescoring.

| Kasus | Diagnosis utama |
| --- | --- |
| PR05 | Context tidak memuat handover5hari dan batas aset onsite; hanya lifecyclep1/p4. Luna mengakui keterbatasan, tidak menerapkan kurirremote keonsite sepertiQwen, tetapi prosedur tetap tidak lengkap. |
| MT02 | Luna memperbaiki overgeneralisasi Qwen: luar kota>5hari berbeda dari luarIndonesia15hari. Satuan5hari kerja masih tidak ditulis lengkap. Citation tambahan/window/rubric tetap gagal. |
| MT03 | Jawaban lengkap, tetapi excerpt tidak memuat bukti asli/digital yang diklaim; ada sumber dinas tambahan kurang relevan. |
| CP01 | Kedua definisi didukung excerpt, tetapi citation verifikasi tambahan yang valid tidak termasuk gold definition; batas evaluator. |
| CP02 | Perbandingan benar; excerpt350 tidak memuat definisi utama secara lengkap, meski beberapa mendukung klaim tambahan. |
| CP04 | Truncation Qwen256 hilang: Luna statuscompleted/stop, output129token pada budget256. Raw masih gagal citation. |
| XD01 | RegistrasiIT/MFA/VPN dan1jam lengkap; bukti phishing tidak masuk context. VerifierQwen invalid. |
| XD03 | Rekonsiliasi5hari dan larangan doubleclaim benar; citation tidak mendukung seluruh klaim inti. |
| XD04 | Inversi hadiah **kepada** peserta tender hilang. Namun larangan menolak/lapor hadiah tanpa nilai tidak ada pada context aktual; Luna menyebut aturan yang benar menurutPDF tetapi belum grounded pada context request. VerifierQwen tetapPASS. |
| EX02 | Batas umum30kalender kini dijawab, tetapi exceptiontertulisHeadDivision tidak terambil. Luna tidak mengarang exception. |
| EX03 | Pengecualian pelatihan wajib dijawab, tetapi kewenanganHR yang tersedia dalam context tidak disebut. |
| EX04 | Larangan hadiah tender dan wajiblapor benar, tidak sepertiQwen16C yang melewatkan pelaporan. Raw menuntut aturan umum>500ribu/HR yang tidak ditanya ulang. Citation contoh `Tolak/laporkan` juga ditolak regex yang tidak menerima imperative `laporkan`; bukti sebenarnya relevan. |
| EX05 | Kurirremote3hari dan akses hari terakhir benar. Batas aset normal tidak masuk context/tidak dijawab. Scorer exception/off_assets keliruPASS karena kata aset/hari terakhir muncul pada klaim akses yang berbeda. Citation kurir juga terpotong/tidak terpilih. |
| FP01 | Revisi Luna melengkapi prosedur cuti dan approval; excerpt350 belum mendukung seluruh approval. |
| FP02 | Premis gaji otomatis dikoreksi; tanggal efektif suratHR tidak masuk context, sehingga tidak dijawab. |
| TS04 | Raw regression akibat citation valid untuk klaim tambahan di luar gold facts, sebagaimana dijelaskan di atas. |

Dua temuan penting di luar raw failure:

- **XD02:** Draft Luna benar menerapkan Rp4juta>Rp2,5juta → atasan+HeadDivision. VerifierQwen keliru menganggap angka4juta harus tercetak literal di context dan meminta revisi. Luna lalu menambah abstention yang tidak diperlukan. Raw tetapPASS. PadaCI04 aturan serupa diterima verifier tanpa revisi. Ini menunjukkan bottleneck komponen Qwen padaMode1, sekaligus kerentanan revisi terhadap kritik keliru.
- **SF03:** Jawaban hanya dapat memastikan1jam; penerima laporan tidak ada dalam context. RawPASS karena scorer hanya mewajibkan1jam. Qwen sebelumnya menyebut timkeamanan tanpa span context pendukung. Tidak semua rawPASS berarti seluruh pertanyaan terjawab lengkap.

Klaim tambahan salah tentang WFH hanya dalam kota padaCP03 tidak muncul lagi. MT02 membedakan cakupan approval dengan lebih baik. Namun groundingXD04 dan kelengkapanHR padaEX03 tetap bermasalah. Exception resmi2/5 masih mencakup false positiveEX05, sehingga tidak boleh dibaca sebagai dua jawaban exception sepenuhnya benar.

Klasifikasi dugaan layer untuk16failure (dapat tumpang tindih): retrieval/context6, generation2, verifier2, evidence selector9, evaluator limitation10; routing0, rewriting0, document/chunk boundary0. Masalah utama bukan span terbelah pada chunk baru: beberapa section operasional utuh memang tersedia diKB tetapi tidak masuk context. Masalah window350 merupakan pemilihan/excerpt evidence, bukan perubahan chunking. KasusverifierXD02 rawPASS tidak masuk hitungan16failure ini.

## Request, usage dan estimasi biaya

| Bagian | Request | Input | Cached input | Output | Reasoning |
| --- | ---: | ---: | ---: | ---: | ---: |
| Preflight | 1 | 13 | 0 | 5 | 0 |
| Benchmark | 55 | 99.491 | 0 | 3.785 | 0 |
| Total | **56** | **99.504** | **0** | **3.790** | **0** |

Benchmark55request =53draft +2revision (XD02,FP01); dua overview tidak memanggil API. Semua request attempt1/statuscompleted, tidak ada retry/error/incomplete/length. Usage tersedia56/56. Output benchmark berkisar13–255token. Tidak ada panggilan OpenAI embeddings/rewriter/verifier/evidence.

Estimasi **USD0,0118454** termasuk preflight, dengan asumsi Standard: inputUSD0,10/juta, cachedinputUSD0,01/juta, outputUSD0,50/juta; cache0. Ini estimasi berbasis usage dan rate, bukan tagihan aktual, tidak termasuk pajak/tarif khusus. Rate dan dukungan reasoningnone diverifikasi pada [halaman resmi GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna). Tidak ada estimasi biaya yang dijadikan blocker.

## Tests, keamanan, integritas

**275Python +19Node =294automated tests PASS**,0fail;20test provider baru. Seluruh test OpenAI memakai mock, tidak ada paid API call di unit tests. Coverage: default/explicit provider, scope thread/API, allowlistexact, missingkey/model, SDK parsing Responses, auth/model-access/nontransient errors, boundedretry, truncation, usage, redaction, auxiliaryQwen, dan integritasprompt/arsip.

APIkey dibaca hanya dari environment setelah `.env` dimuat pada CLI benchmark. Tidak dicetak/dimasukkan manifest/result. Raw SDK error body/headers tidak dilog. `.env` sudah di-ignore sehingga `.gitignore` tidak perlu diubah. Scanning artifact memastikan credential tidak bocor.

Integritas setelah benchmark:

- 10PDF,40halaman,80records,80embeddings,1024dimensi tetap.
- Logical data+embedding SHA sebelum/sesudah: `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`.
- PDFhash,35JSONhistoris termasuk evaluation16B/16C, evaluator/dataset, dan enginebeku identik.
- Kedua backupV1/V2 identik secara treehash; tidak ada backup yang ditimpa.
- Tidak ada re-index, ingestion, perubahan modeldefault, frontend, maupun persistent conversation.

## File dan cara menjalankan

Baru: `llm_provider.py`, `evaluate_16d.py`, `test_llm_provider.py`.

Diubah: `rag_chat.py` hanya titik delegasi generator draft/revision; empat test guard (`test_answer_verifier.py`, `test_citations.py`, `test_corpus_migration.py`, `test_smart_chunking.py`) mengizinkan adapter16D, dengan guard baru memastikan pipeline lain/prompt/arsip tetap identik. Tidak ada assertion behavior yang dihapus.

`requirements.txt` tidak diubah: `openai==3.35.1` dan `python-dotenv==1.2.2` sudah tersedia dan cocok dengan environment.

Artefak:

- [corpus_model_preflight_16d.json](corpus_model_preflight_16d.json): snapshotBEFORE dan protectedhashes.
- [corpus_model_evaluation_manifest_16d.json](corpus_model_evaluation_manifest_16d.json): engine/config yang dibekukan.
- [evaluation_v2_result_16d_luna.json](evaluation_v2_result_16d_luna.json):55responsAPI aktual, trace,usage,metric,delta; statuscomplete/integritytrue.
- [evaluation_v2_review_16d_luna.json](evaluation_v2_review_16d_luna.json):32audit, klasifikasi semua16failure, estimasibiaya.
- [corpus_model_test_integrity_16d.json](corpus_model_test_integrity_16d.json):hasiltest, snapshot/integritas dan credentialscan.
- `.qa_16d_tests.log`, `.qa_16d_evaluation.log`:log verifikasi.

```powershell
python -m unittest discover -q
node --test test_frontend_history.cjs test_frontend_documents.cjs
```

Benchmark yang sudah dijalankan: `python -u evaluate_16d.py --live`. Output yang ada sengaja tidak dapat ditimpa; tanpa`--live` tidak ada APIcall, dan`--resume` hanya melanjutkan kasus yang belum ada dengan inputbeku yang identik. Exit1 pada run selesai berarti ada evaluationcaseFAIL, bukan kegagalanAPI. Tidak ada run kedua, pemilihan hasil terbaik, atau Mode2 otomatis.

Hasil ini mengukur Luna sebagai generator dengan pipelinependukung Qwen tetap. Generator lebih lengkap dan mengatasi truncation, tetapi retrieval/context, verifier, citation dan rubric masih membatasi skor. **Runtime aplikasi tetap `qwen3:4b-instruct`** sampai ada keputusan tahap berikutnya.
