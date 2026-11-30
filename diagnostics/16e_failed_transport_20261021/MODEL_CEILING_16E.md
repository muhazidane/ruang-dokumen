# Tahap 16E — FULL_LUNA: benchmark terhenti pada API error

**Pembaruan 21 Oktober 2026:** resume dengan konfigurasi beku kembali berhenti pada selector SF01. Penyebab HTTP 400 kini terverifikasi: JSON mode mensyaratkan kata `json` berada dalam `input messages`, sedangkan instruksi JSON selector dikirim melalui field `instructions`. Probe terpisah membuktikan JSON mode didukung. Patch transport sudah disiapkan dan 5 mock test kandidat lulus; patch belum diterapkan karena perlu persetujuan perubahan freeze. Lihat [diagnosis dan patch yang diusulkan](diagnostics/JSON_MODE_16E.md). Tetap 0 kasus resmi selesai / 55 pending, tanpa skor 16E. Usage terkini dan error aman ada di review JSON. Bagian berikut menyimpan catatan run awal 20 Oktober, sehingga angka usage dan keterangan diagnosis awal di bawah bersifat historis.

**Status: INCOMPLETE, bukan hasil model ceiling.** Implementasi mode Full-Luna dan automated tests selesai, tetapi benchmark dihentikan pada SF01 karena request evidence selector mendapat **HTTP400 nontransient pada attempt1**. Tidak ada retry, penggantian model, perubahan konfigurasi, atau run kedua.

**Belum ada kasus resmi yang tersimpan: 0 dari 55 selesai, 55 pending. Skor 16E tidak tersedia; ini bukan skor 0/55 atau 0%.**

## Konfigurasi

Adapter16D diperluas, tanpa adapter OpenAI baru. OpenAI SDK **3.35.1**, Responses API, requested model **`gpt-6-luna`**, temperature0, reasoning.effort=none, storefalse. Timeout120detik, maksimal3attempt hanya transient, backoff1/2detik. Auth/model-access/nontransient langsung menghentikan benchmark tanpa model fallback.

| Komponen | Model dalam scope FULL_LUNA | Budget / behavior |
| --- | --- | --- |
| Rewriter | gpt-6-luna | 256; hanya jika heuristik lama memerlukan rewrite |
| Rewriter retry | gpt-6-luna | 256; validator, maksimal2logicalattempt dan deterministic fallback lama |
| Generator draft | gpt-6-luna | 256/384/512 adaptif seperti baseline |
| Generator revision | gpt-6-luna | Budget jawaban yang sama, maksimal1revisi |
| Verifier | gpt-6-luna | 192; trigger/prompt/validasi/fallbackdraft lama |
| Evidence selector | gpt-6-luna | 256; candidatefinalcontext saja, validasiID/fallback/excerpt350 lama |
| Embedding | qwen3-embedding:0.6b lokal | Tidak menggunakan OpenAI embedding |

Default aplikasi tetap Qwen. Scope menggunakan ContextVar yang sama dengan16D; modegenerator_only tetap tersedia. Tidak ada perubahan prompt, schema citation, retrieval, TopK3, metric, expansion, routing, aliases, heuristik rewrite, checklist, chunking, metadata, PDF, frontend atau ingestion. Tidak dilakukan re-index. `.env` tidak diubah.

ModeJSON Ollama pada verifier/selector dipetakan ke `text={"format":{"type":"json_object"}}`, tanpa schema/prompt tambahan. Dokumentasi umum Responses API memuat mapping tersebut: [JSON mode](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses). Dukungan dokumentasi umum tidak memastikan alasan penolakan request aktual ini.

## Preflight dan kejadian aktual

1. Preflight satu request: `Balas hanya dengan kata: OK`, maxoutput32. Authentication berhasil, requested/returned model tepat`gpt-6-luna`, respons **OK**, usage input13/output5/cached0/reasoning0.
2. SF01 memakai embedding lokal dan context existing. Draft Luna selesai normal (`done_reason=stop`, budget256, input1508/output24): **“Jatah cuti tahunan adalah 12 hari kerja setelah melewati masa kerja 3 bulan.”** Jawaban sesuai context.
3. Request selector dengan prompt lama dan JSON mode mendapatHTTP400. Tidak ada output selector yang bisa dinilai. Adapter langsung menandai fatalerror dan tidak melakukan retry atau berpindah model.
4. Fallback evidence lama sempat menghasilkan sourcecuti sehingga respons `/chat` internal200. Benchmark secara eksplisit mendeteksi fatalerror dan **tidak menyimpan SF01 sebagai kasus resmi Full-Luna**. Error infrastruktur tidak dihitung sebagai kesalahan model.

Status result: `incomplete_api_error`, pendingcaseSF01, `cases: []`. Trace parsial tersimpan pada`incomplete_case` dan usage request tetap dicatat. Preflight/draft sukses menunjukkan akses model tersedia; kegagalan ada pada request selector.

**Root cause detail belum terverifikasi.** Sanitizer16D menyimpan statusHTTP/kategori aman, bukan rawerrorbody/code/param. Perlu memeriksa kompatibilitas parameterJSON pada selector, tetapi tidak ada bukti yang cukup untuk menyatakan JSON mode pasti penyebabnya. Tidak dilakukan livecall tambahan untuk menebak parameter atau mengubah configbeku.

Instruksi bagianT meminta nontransient langsungfail. Konfigurasi tidak diubah setelah penolakan. Untuk melanjutkan diperlukan diagnosis terpisah; `--resume` hanya boleh menjalankan missingcase dengan input/config beku yang sama, bukan mencoba konfigurasi baru untuk memperoleh skor lebih baik.

## Perbandingan tiga mode

| Metrik | Full Qwen 16C | Generator-only Luna 16D | Full Luna 16E |
| --- | ---: | ---: | --- |
| Overall | 33/55 (60,00%) | 39/55 (70,91%) | belum tersedia |
| Retrieval Hit@1 | 47/49 | 47/49 | belum tersedia |
| Retrieval Hit@3 | 49/49 | 49/49 | belum tersedia |
| Answer factual correctness | 36/49 | 42/49 | belum tersedia |
| Procedure completeness | 1/5 | 4/5 | belum tersedia |
| Multi-topic | 4/4 | 4/4 | belum tersedia |
| Comparison | 4/5 | 5/5 | belum tersedia |
| Cross-document coverage | 4/4 | 4/4 | belum tersedia |
| Exception | 2/5 | 2/5 | belum tersedia |
| False premise | 1/4 | 3/4 | belum tersedia |
| Follow-up | 4/4 | 4/4 | belum tersedia |
| Topic switch | 4/4 | 4/4 | belum tersedia |
| Not-found | 4/4 | 4/4 | belum tersedia |
| Helpful not-found | 4/4 | 4/4 | belum tersedia |
| Overview | 2/2 | 2/2 | belum tersedia |
| Citation availability | 45/49 | 49/49 | belum tersedia |
| Citation correctness | 34/49 | 36/49 | belum tersedia |
| Citation source coverage | 45/49 | 49/49 | belum tersedia |

Tidak ada per-case delta16D→16E yang valid; fail→pass, pass→fail, keduanyafail, keduanyapass belum dapat ditentukan. XD02 verifier, procedure, exception, falsepremise, comparison, XD04 hadiah/tender, serta kualitas evidence selector belum dapat diaudit dari benchmark ini. Draftcuti parsial tidak cukup untuk menyimpulkan peningkatan Full-Luna.

Dataset55kasus, expectedanswers, rubric, regex, scorer dan caseclassification tidak berubah. Tidak ada score hasil audit yang menggantikan score resmi.

## Usage aktual per komponen

| Komponen | Request | Input | Cached input | Output | Reasoning |
| --- | ---: | ---: | ---: | ---: | ---: |
| Preflight | 1 | 13 | 0 | 5 | 0 |
| Rewriter | 0 | 0 | 0 | 0 | 0 |
| Rewriter retry | 0 | 0 | 0 | 0 | 0 |
| Generator draft | 1 | 1.508 | 0 | 24 | 0 |
| Generator revision | 0 | 0 | 0 | 0 | 0 |
| Verifier | 0 | 0 | 0 | 0 | 0 |
| Evidence selector | 1 (HTTP400) | tidak tersedia | tidak tersedia | tidak tersedia | tidak tersedia |

Total **3request**,2response denganusage,1tanpausage. Totalusage **yang diketahui**: input1.521, cached0, output29, reasoning0. Angka0 pada aggregatefield untuk request tanpausage bukan bukti request gagal menggunakan0token; `usage_missing_requests=1` menandai ketidaktersediaan ini.

EstimasiStandard dari usage yang tersedia: preflightUSD0,0000038; rewriterUSD0; generatorUSD0,0001628; verifierUSD0; evidence-selectorbelumdiketahui. **Subtotal diketahuiUSD0,0001666; totalbiaya penuh belum dapat dihitung.** Rate inputUSD0,10/juta, cachedUSD0,01/juta, outputUSD0,50/juta dari [halaman GPT-6 Luna](https://developers.openai.com/api/docs/models/gpt-6-luna). Ini estimate berbasis tarifStandard, bukan tagihan aktual; tidak memengaruhi scoring.

## Automated tests

**291 Python + 19 Node = 310 test PASS**, 0 fail. Enam belas test baru memakai mock OpenAI; unit tests tidak melakukan paid call. Semua regression test lama tetap dijalankan.

Coverage baru: HTTPscope untuk draft/verifier/revision/selector, rewriteHTTP sebelumretrieval, logicalrewriterretry danfallback, pertanyaanstandalone/topicswitch tidakrewrite, invalidverifierfallbackdraft, invalidID/lengthselectorfallback, embeddingtetaplokal/TopK3, defaultQwen dan scopereset, hardguardmodel, credential-safeerror, fatalerrorlatch, preflightusage dan agregasi tujuhkomponen.

Mock tests membuktikan routing dan kontrak program, **tidak membuktikan seluruh parameter diterima layanan live**. Live verifier/rewrite belum teruji pada run ini dan live selector ditolakAPI.

## Integritas dan keamanan

Setelah run dihentikan, pemeriksaan menyatakan:

- 10 PDF identik, 40 halaman, 80 records/80 embeddings, dimensi 1024.
- Databasefingerprint sama: `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`.
- 40JSONhistoris termasuk evaluation16B/16C/16D, lima laporan historis, dataset/evaluator dan enginebeku identik.
- Kedua backupV1/V2 tidak ditimpa dan treehashidentik.
- `.env` identik, `.env` tetap di-ignore, defaultmodelQwen.
- Credential tidak disimpan dalam result/log. ErrorbodySDK tidak dicetak. Hasil credentialscan tersedia pada artifactintegritas.

## File

Baru:

- `evaluate_16e.py`: runnerFullLuna, freeze/resume missingcase, originalscorer, usageperkomponen dan deteksi errorinfrastruktur.
- `test_full_luna.py`:16testscope/contract/integritas.
- `corpus_full_luna_preflight_16e.json`:snapshotawal dan hash yang dilindungi.
- `corpus_full_luna_evaluation_manifest_16e.json`:config/enginebeku.
- `evaluation_v2_result_16e_full_luna.json`:runincomplete dan traceSF01, tanpa skorresmi.
- `evaluation_v2_review_16e_full_luna.json`:auditparsial, hal yang belum teruji, estimasiparsial.
- `corpus_full_luna_test_integrity_16e.json`:test dan buktintegritas.
- `MODEL_CEILING_16E.md`, `.qa_16e_tests.log`, `.qa_16e_evaluation.log`.

Diubah: `llm_provider.py` (modefull,JSONtransport,strictreturnedmodel,fatalerrorlatch) dan `rag_chat.py` (delegasicallbackauxiliary). Tidak ada perubahan prompt atau logicrewriter/verifier/selector. Filebenchmark16D dan seluruh testlama tidak diubah. Requirements/frontend/.gitignore/.env tidak diubah.

Perintahtest:

```powershell
python -m unittest discover -q
node --test test_frontend_history.cjs test_frontend_documents.cjs
```

Satu run yang dihentikan dijalankan dengan`python -u evaluate_16e.py --live`. Tidak dijalankan lagi. Default aplikasi tetap`qwen3:4b-instruct`; belum ada kesimpulan modelceiling16E.
