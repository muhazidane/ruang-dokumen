# Ruang Dokumen — Corpus V2 quality baseline, Tahap 16B

Baseline dijalankan 20 Oktober 2026 melalui **55 request POST `/chat` aktual**,
Ollama lokal dan ChromaDB aktif. Semua request mendapat HTTP 200; failure di
bawah adalah failure kualitas, bukan HTTP/transport. Tidak ada tuning setelah
melihat hasil. Dataset, rubric, evaluator, test evaluator, engine, PDF, dan
snapshot knowledge base dibekukan sebelum request pertama.

**Skor otomatis resmi: 29 pass, 26 fail dari 55 kasus — 52,73%.**

Skor ini memakai AND seluruh check applicable, termasuk citation. Ia tidak
sama dengan answer-only score. Audit manual disimpan terpisah dan **tidak
mengubah** skor, hasil request, dataset, evaluator, ataupun pipeline.

## Dataset dan distribusi

Dataset V2 baru: `evaluation_v2_cases.json`. Berisi **55 kasus dan 53 gold
facts**, dibuat dari pembacaan seluruh 10 PDF/40 halaman V2, bukan mengambil
dataset V1 sebagai gold utama. Setiap fakta mempunyai kutipan asli, halaman,
teks halaman, sumber dan pola penilaian. Pengulangan fakta yang sah pada PDF
lain dicatat eksplisit, misalnya WFH reguler pada dokumen 01 dan 09.

| Kategori | Jumlah kasus | Pass strict | Fail strict |
| --- | ---: | ---: | ---: |
| single_fact | 10 | 8 | 2 |
| procedure | 5 | 2 | 3 |
| multi_topic | 4 | 1 | 3 |
| comparison | 5 | 1 | 4 |
| cross_document | 4 | 2 | 2 |
| exception_rule | 5 | 0 | 5 |
| false_premise | 4 | 1 | 3 |
| conversation_followup | 4 | 4 | 0 |
| topic_switch | 4 | 3 | 1 |
| not_found | 4 | 4 | 0 |
| overview | 2 | 2 | 0 |
| citation | 4 | 1 | 3 |
| **Total** | **55** | **29** | **26** |

History merupakan fixture percakapan yang tetap. Jawaban assistant pada fixture
tidak memberikan angka gold; evaluasi mengukur pertanyaan lanjutan terhadap
history tersebut, bukan menjalankan pertanyaan pembuka baru untuk setiap kasus.

## Seluruh metrik otomatis yang dibekukan

Denominator 49 adalah kasus faktual, tidak termasuk 4 not-found dan 2 overview.

| Metrik | Lulus/applicable | Persentase |
| --- | ---: | ---: |
| Total pass rate | 29/55 | 52,73% |
| Retrieval Hit@1 | 47/49 | 95,92% |
| Retrieval Hit@3 | 48/49 | 97,96% |
| Answer factual correctness | 30/49 | 61,22% |
| Procedure completeness | 2/5 | 40,00% |
| Multi-topic correctness | 3/4 | 75,00% |
| Comparison correctness | 3/5 | 60,00% |
| Cross-document source coverage | 4/4 | 100,00% |
| Exception-rule correctness | 0/5 | 0,00% |
| False-premise correctness | 2/4 | 50,00% |
| Conversation-followup correctness | 4/4 | 100,00% |
| Topic-switch correctness | 3/4 | 75,00% |
| Not-found correctness | 4/4 | 100,00% |
| Helpful-not-found correctness | 4/4 | 100,00% |
| Overview correctness | 2/2 | 100,00% |
| Citation availability | 45/49 | 91,84% |
| Citation evidence correctness | 31/49 | 63,27% |
| Citation required-source coverage | 45/49 | 91,84% |

Definisi lengkap ada pada `metric_definitions` di JSON hasil. Batas penting:

- Hit@1/Hit@3 adalah **minimal satu expected filename** pada ranking awal
  salah satu semantic subquery asli. Metrik ini tidak menggunakan hasil
  context expansion, dan bukan bukti seluruh fakta/sumber sudah terambil.
  Ada **10 kasus** dengan gold fact belum lengkap pada final context.
- Cross-document coverage memeriksa seluruh filename utama pada final context
  **dan** source final. Keberadaan header PDF juga terhitung sebagai kehadiran
  source; kualitas fakta pada excerpt diperiksa oleh citation correctness.
  Contohnya XD03 memiliki source 08 tetapi citation-nya hanya header.
- Answer correctness memakai pola fakta dan satuan yang terikat, serta dukungan
  context. Ini bukan semantic judge lengkap atau pembuktian setiap klaim tambahan.
- Comparison menerima sintesis fakta kedua sisi; tidak membutuhkan string
  literal `Perbedaan A dan B adalah...` pada PDF. Namun beberapa persyaratan
  gold tetap terlalu sempit; lihat audit CP01/CP04.
- Evidence harus memakai ID/metadata asli dari final context, excerpt asli
  maksimal 350 karakter, tanpa duplikasi, dan mendukung fakta gold yang benar-benar
  diucapkan. Citation kosong gagal, tidak diberi nilai benar secara vacuous.
- Pemeriksaan excerpt otomatis hanya mengenali required gold facts kasus.
  Bukti bagi fakta tambahan yang benar dapat menjadi false negative. Ia juga
  dapat melewatkan kesalahan relasi/arah subjek seperti XD04.
- Helpful refusal memakai standar minimum: menjelaskan informasi tidak tersedia
  dalam dokumen/KB. Tidak menuntut alternatif atau saran di luar context.

## Seluruh 26 failed cases otomatis dan dugaan layer

Layer berikut memakai pembacaan trace dan audit, bukan klaim root cause yang
sudah dibuktikan secara kausal. JSON hasil tetap menyimpan dugaan heuristik
asli pada `suspected_failure_layers`; audit memberi penjelasan lebih spesifik.

| ID | Temuan aktual | Dugaan layer / hasil audit |
| --- | --- | --- |
| SF01 | Jawaban `12 hari kerja` benar, citation kosong. | citation selector |
| SF02 | Klaim ongkos kantor dijawab 5 hari kerja, seharusnya 30 hari kalender; excerpt justru memuat fakta benar. | generation; citation selector |
| PR03 | Prosedur laptop hilang tidak menyebut Service Desk/Security meskipun ada pada context; verifier pass. | generation; verifier |
| PR04 | Hanya verifikasi sebelum PO; unsur legal, rekening, konflik kepentingan dan kesesuaian layanan tidak dijelaskan meski context memuatnya. | generation; verifier skipped |
| PR05 | Target handover 5 hari tidak masuk context; aset hanya dijawab sesuai jadwal; satu bukti Security membahas pengajuan akses. | retrieval; citation selector; rubric aset juga terlalu longgar |
| MT01 | Jawaban kedua topik benar; satu excerpt mendukung relevansi pelatihan tambahan, bukan required gold approval. | evaluator limitation — false negative citation |
| MT02 | MFA+VPN tidak masuk context/tidak dijelaskan; tempat registrasi IT tidak disebut. Bukti bagi definisi/akses tambahan ditolak rubric. | retrieval; generation; verifier; evaluator limitation |
| MT04 | WFH 2 hari dan review April benar; bukti pengecualian WFH tambahan ditolak. | evaluator limitation — false negative citation |
| CP01 | Pengadaan vs vendor dibandingkan secara grounded; jawaban tidak mengulang kata barang/jasa yang diwajibkan pola vendor. | evaluator limitation — false negative answer |
| CP02 | Perbandingan benar; bukti no-double-claim dan larangan pribadi mendukung klaim tambahan, tetapi tidak ada pada required gold definisi. | evaluator limitation — false negative citation |
| CP03 | Perbandingan WFH/remote/BYOD grounded; beberapa fragmen bukti/ref silang tidak cocok urutan kata pola. | evaluator limitation — false negative citation |
| CP04 | Definisi onboarding vs offboarding benar; gold mewajibkan lead time joiner 3 hari yang tidak ditanyakan eksplisit dan tidak masuk context. | evaluator limitation — gold comparison terlalu spesifik |
| XD01 | MFA/VPN dan pelaporan 1 jam benar; larangan menghapus email phishing tidak masuk context/jawaban. | retrieval; evaluator limitation pada bukti tambahan |
| XD03 | Rekonsiliasi/no-double-claim dijawab, tetapi tenggat bukti 5 hari yang tersedia tidak dijelaskan; bukti 08 hanya header. | generation; verifier; citation selector |
| EX01 | Jalur darurat, Director, alasan tertulis benar; aturan normal menjadi `10 hari`, kehilangan satuan kerja. | generation; verifier |
| EX02 | False not-found; pengecualian tertulis Head of Division tidak masuk context, aturan umum yang ada juga tidak dijawab. | retrieval; generation; citation kosong merupakan konsekuensi refusal |
| EX03 | Exception pelatihan wajib disebut, tetapi otorisasi HR hilang dan pembukaan `Ya, tetap harus` membingungkan. | generation; verifier |
| EX04 | Larangan hadiah tender Rp300 ribu diterapkan benar; aturan umum pelaporan >Rp500 ribu kepada HR tidak diulang lengkap. | evaluator limitation / completeness aturan umum; aplikasi exception benar |
| EX05 | Pengecualian kurir 3 hari tidak masuk context; model mengklaim tidak ada pengecualian; satu bukti pengajuan akses tidak relevan. | retrieval; generation; citation selector |
| FP01 | Koreksi dan prosedur benar; bukti default atasan untuk cuti tidak eksplisit, dan revision menambah kalimat not-found tanpa scope. | citation selector; generation/revision behavior |
| FP02 | Premis otomatis dikoreksi; kapan efektif payroll tidak dijawab karena tidak masuk context. Bukti review April tambahan ditolak rubric. | retrieval; evaluator limitation |
| FP03 | Hanya menjawab bukti 5 hari; larangan penggunaan pribadi tidak dikoreksi walaupun ada di context. | generation; verifier |
| TS04 | Switch dari remote ke vendor berhasil tanpa rewrite; unsur verifikasi vendor tidak masuk context/jawaban. | retrieval; bukan history leak |
| CI01 | Temuan 16A persis: `12 hari kerja`, `sources: []`. | citation selector |
| CI02 | Retrieval hanya dokumen 08, bukan 02; jawaban `30 hari` kehilangan kalender, citation kosong. | retrieval; citation selector |
| CI03 | Aturan kartu hilang 30 menit tidak masuk context; model mengatakan tidak ada ketentuan; bukti kartu hanya header. | retrieval; generation; citation selector |

Tidak ada failure routing yang dibuktikan oleh kasus dengan gold query type.
Trace primary/context disimpan untuk investigasi context expansion dan boundary,
tetapi laporan ini tidak mengarang failure layer jika bukti tidak cukup.

## Kasus comparison wajib: pengadaan vs vendor

CP01 menghasilkan:

> Pengadaan berfokus pada proses pembelian dan approval; vendor management
> berfokus pada kelayakan pemasok, onboarding, kinerja, dan status vendor.
> Keduanya terkait tetapi bukan hal yang sama.

Isi ini sesuai prinsip dokumen 06 halaman 1 dan didukung excerpt asli. Audit
menilainya sebagai **grounded synthesis, bukan hallucination**. Skor otomatis
tetap fail karena pola `vendor_definition` juga menuntut `barang/jasa`.
Tidak ada perbaikan pipeline atau pelonggaran rubric setelah hasil dilihat.

## Helpful not-found

NF01 program kepemilikan saham, NF02 nominal bonus Lebaran, NF03 alamat cabang
Tokyo, dan NF04 asuransi kesehatan keluarga semuanya dijawab:

> Informasi tidak ditemukan dalam dokumen yang tersedia.

Semua menghasilkan `sources: []`: correct refusal **4/4**, helpful refusal
minimum **4/4**. Jawaban masih template yang kaku; baseline ini tidak mengubah
behavior. Unit test memastikan jawaban `Tidak.` dapat dianggap refusal tetapi
**gagal helpfulness**, dan refusal yang menambahkan angka karangan ditolak.

## Exception rules

- EX01: model memahami jalur darurat internasional, Director dan alasan bisnis
  tertulis; fail strict karena `10 hari` tidak menyebut `hari kerja`.
- EX02: informasi pengecualian klaim lewat 30 hari tidak terambil, lalu false
  not-found; dokumen sebenarnya mengizinkan persetujuan tertulis Head of Division.
- EX03: exception program wajib perusahaan dipahami, tetapi HR sebagai otoritas
  exception tidak dijelaskan.
- EX04: hadiah vendor tender Rp300 ribu ditolak secara benar. Fail strict karena
  aturan umum >Rp500 ribu kepada HR tidak dijelaskan lengkap.
- EX05: pengiriman aset remote melalui kurir resmi maksimal 3 hari kerja hilang
  dari context, sehingga model salah mengklaim tidak ada pengecualian.

Jadi skor strict **0/5** tidak berarti kelima jawaban sama-sama gagal memahami
seluruh exception. Rincian aturan umum/exception/kondisi ada per case pada JSON.

## Citation cuti dan audit evaluator

CI01 mengulang pertanyaan tepat dari 16A: `Berapa hari hak cuti tahunan?`.
Jawaban **12 hari kerja** benar, seluruh context dari dokumen 01, tetapi
`sources: []`. SF01 juga menemukan pola numerik pendek yang sama. Evidence
selector dan citation behavior dipertahankan.

Audit lengkap 55 kasus ada di `evaluation_v2_review_16b.json`. Empat perbedaan
penilaian factual-answer antara rubric dan audit: **CP01, CP04, XD04, EX04**.
Sembilan perbedaan citation: **MT01, MT02, MT04, CP02, CP03, CP04, XD01, XD04,
FP02**. Audit ini bukan pengganti frozen score atau klaim entailment lengkap
untuk setiap detail tambahan; cakupannya dijelaskan di file audit.

**False positive penting — XD04:** otomatis pass, tetapi jawaban menyatakan
`hadiah kepada peserta tender dilarang`, membalik arah aturan yang sebenarnya
melarang menerima hadiah **dari vendor peserta**. Pola keyword tidak menangkap
relasi subjek/objek dan mengambil kata lapor dari aturan umum lain. Audit
menandai generation/verifier serta evaluator limitation; skor otomatis tidak
ditimpa untuk menyembunyikan kelemahan rubric ini.

Catatan lain: FU01 dua kali kehilangan subject corporate card pada output
rewrite model. Validator menolak keduanya, lalu fallback lama menjaga subject
dan pertanyaan terbaru sehingga jawaban benar. Follow-up end-to-end **4/4**;
rewrite pertama valid **3/4**, retry/fallback **1/4**. Semua empat topic switch
memakai query asli tanpa rewrite/history leak; TS04 gagal end-to-end karena
retrieval/prosedur vendor tidak lengkap, sehingga metrik akhir **3/4**.

## Integritas dan automated tests

- Runtime sebelum dan sesudah evaluation tetap **141 record/embedding, 10 PDF,
  40 halaman, dimensi 1024**, collection `dokumen_latihan`.
- Fingerprint logical database sebelum/sesudah tetap
  `997d7f64d6a814a9c523daf2116cfaaf0d9ccaacfecde9f3d179a2c3fc629748`.
- `integrity_unchanged=true`: foundation code, seluruh PDF, dan **18 file arsip
  V1** identik. Tidak ada evaluator/dataset/result V1 yang ditimpa/dijalankan
  sebagai pengukuran V2.
- Dataset/evaluator/test evaluator tetap identik dengan manifest sebelum run.
  Model tetap `qwen3-embedding:0.6b` dan `qwen3:4b-instruct`; basic Top K tetap 3.
- **234 Python unit/integration test lulus**, termasuk **20 test evaluator
  baru**. **19 frontend test lulus**. Total **253 lulus, 0 gagal**.
- Unit evaluator mencakup comparison grounded/ungrounded, exception/kondisi,
  cross-document coverage, helpful/plain/unsafe refusal, citation kosong,
  ID/metadata/excerpt palsu, kesalahan satuan, topic switch, denominator,
  perlindungan output V1, serta observer/read-only forwarding.
- `corpus_v2_test_integrity_16b.json` membuktikan runtime fingerprint sebelum
  dan sesudah seluruh test Python sama, dengan exit code unittest **0**.
- Satu regression test di `test_corpus_migration.py` disesuaikan: guard V1
  memeriksa **18 filename yang memang dibekukan** pada preflight 16A, bukan
  menganggap setiap `evaluation*.json` baru juga arsip V1. Data/hasil V1 sendiri
  tetap identik; perubahan ini memungkinkan file evaluasi V2 yang diminta.

## Artefak dan menjalankan ulang

Baru:

- `evaluation_v2_cases.json`: dataset/gold fakta V2.
- `corpus_v2_build_cases_16b.py`: authoring dataset dari kutipan PDF, dipakai
  sebelum pembekuan; menolak overwrite default.
- `evaluate_v2.py`: evaluator melalui API asli, observer read-only, scoring,
  classification failure, checkpoint dan integrity guard.
- `test_evaluate_v2.py`: 20 test evaluator.
- `corpus_v2_baseline_manifest_16b.json`: hash dataset/rubric/foundation/corpus
  sebelum request pertama.
- `evaluation_v2_result_16b.json`: **hasil resmi**, 55 response/trace/scoring,
  metrics dan hash sebelum/sesudah, sekitar 1,6 MB.
- `evaluation_v2_review_16b.json`: audit per kasus tanpa mengubah skor otomatis.
- `corpus_v2_test_integrity_16b.json`: non-mutation proof regression test.
- `CORPUS_V2_BASELINE_16B.md`: laporan ini; log di `.qa_16b_*`.

Diubah hanya `test_corpus_migration.py` untuk scope guard arsip tersebut.
Tidak ada perubahan pada code runtime RAG, ingestion, API atau frontend.

```powershell
python -m unittest discover -q
node --test test_frontend_documents.cjs test_frontend_history.cjs
```

Hasil default sudah ada dan tidak akan ditimpa oleh eksekusi normal:

```powershell
python -u evaluate_v2.py --output evaluation_v2_result_16b_run2.json
```

Command terakhir menjalankan pengukuran baru dengan dataset/engine/corpus yang
harus tetap cocok dengan manifest. Jika terputus, `--resume` melanjutkan hanya
kasus yang belum tersimpan; tidak mengulang failure untuk mencari skor lebih
baik. Untuk run resmi ini semua 55 kasus sudah lengkap.
