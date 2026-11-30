# Tahap 16C — Smart chunking dan structured metadata

Tahap selesai pada 20 Oktober 2026. Runtime aktif memakai 80 chunk baru dari 10 PDF/40 halaman Corpus V2. Pengukuran resmi dengan 55 kasus yang sama menghasilkan **33 pass / 22 fail (60,00%)**, dibanding BEFORE **29 pass / 26 fail (52,73%)**. Kenaikan bersih 4 kasus / 7,27 percentage points disertai regresi; hasil tidak menyatakan seluruh jawaban sudah benar.

## Implementasi dan batas perubahan

File runtime yang diubah:

| File | Perubahan |
| --- | --- |
| `chunker.py` | Section → paragraph → sentence; natural overlap; `section_title`; debug section; helper `metadata_chunk`. |
| `document_ingestion.py` | Menggunakan helper metadata saat menyiapkan PDF; alur upload/replace/delete/rollback tetap. |
| `embedder.py` | Meneruskan section pada hasil CLI ingestion; fungsi embedding dan model tetap. |
| `vector_store.py` | Menyimpan metadata section, fallback string kosong. |
| `corpus_migration.py` | Pemindaian rebuild memakai metadata chunk yang sama. |

Tidak ada perubahan pada `main.py`, `api.py`, frontend, retriever, query router/rewriter, context expansion, generation context/prompt/budget, verifier, evidence selector, maupun citation selection. Embedding tetap `qwen3-embedding:0.6b`, generation tetap `qwen3:4b-instruct`, basic Top K tetap 3.

Tool baru: `corpus_smart_index_16c.py` (inspeksi/staging/rebuild) dan `evaluate_16c.py` (adapter pengukuran AFTER). Adapter memanggil `load_dataset`, `run_case`, `score_case`, `suspected_layers`, dan `summarize` dari **evaluate_v2.py yang tidak diubah**. Adapter diperlukan karena entrypoint lama mengunci manifest/index 141 chunk dan nama output 16B. Tidak ada copy dataset baru, perubahan rubric, atau penilaian ulang hasil lama.

Test baru: `test_smart_chunking.py` (18) dan `test_evaluate_16c.py` (3). Tiga assertion lifecycle yang mengunci jumlah chunk karakter lama diperbarui menjadi assertion jumlah aktual dari fixture PDF dan tetap memeriksa replace/rollback/ID/dokumen lain. Guard hash di test verifier/citation/migration mengizinkan lima perubahan runtime di atas; guard 16C tambahan memastikan komponen lain tetap identik dengan preflight.

## Strategi final

1. Setiap halaman diproses sendiri. Tidak ada chunk lintas halaman atau pewarisan heading antarhalaman, sehingga citation halaman tetap tunggal dan dapat dilacak.
2. Heading bernomor (`1.`, `2.1`, dan seterusnya) menjadi batas section kuat. Heading pendek tanpa nomor dikenali lewat pola title case; jika halaman punya heading bernomor, subjudul tanpa nomor tetap berada dalam section induk. Heading yang tidak dikenali menghasilkan `section_title: ""`.
3. Header/preface dan heading induk tanpa isi digabung dengan section pertama. Teks asli tidak dibuang. Nama section berasal dari baris PDF, tidak dibuat dari nama file atau LLM.
4. Paragraf dan bullet dalam section dipaketkan; line wrap dinormalisasi menjadi spasi. Batas paragraf didahulukan. Paragraf terlalu panjang dipecah pada kalimat utuh; batas kata hanya dipakai jika satu kalimat sendiri melewati soft maximum.
5. Rule dan exception yang langsung berdekatan diusahakan tetap bersama jika muat. Ketika exception datang pada batas chunk, rule terakhir dapat dipindahkan bersamanya. Tidak ada hardcode ID kasus evaluasi.
6. Overlap memakai paling banyak **satu kalimat terakhir yang lengkap**, maksimal 160 karakter, kurang dari separuh chunk sebelumnya, dan hanya jika muat. Tidak ada overlap lintas section. Pada corpus ini ada 10 pasangan overlap, panjang 68–107 karakter, total 957 karakter.

Target **900 karakter**, soft maximum **1.200**, threshold penggabungan tail pendek **250**. Angka 250 bukan minimum wajib; section pendek yang bermakna tidak dipaksa bergabung melintasi heading. Inspeksi menemukan section operasional sekitar 300–800 karakter dan tabel aturan/exception sekitar 900–1.100, sehingga angka ini dipilih sebelum evaluation. Token tunggal patologis yang lebih panjang dari soft maximum tidak dipotong.

Metadata disimpan sebagai `source_file`, `page_number`, `chunk_number`, `section_title`. ID tetap `filename|page|chunk`, nomor chunk dimulai dari 1 pada setiap halaman. Ingestion identik menghasilkan ID dan isi yang identik. Neighbor expansion tetap memakai perilaku/batas lama; ID tetangga masih kompatibel. Metadata tambahan dipertahankan oleh lifecycle/snapshot dan evidence candidates; format source API lama tetap kompatibel.

## Inspeksi BEFORE evaluation

Inspeksi lengkap beserta teks tiga contoh lama dan lima contoh baru sudah dibuat **sebelum** rebuild/evaluation: [CORPUS_SMART_CHUNKS_16C.md](CORPUS_SMART_CHUNKS_16C.md), dengan snapshot [corpus_smart_inspection_16c.json](corpus_smart_inspection_16c.json).

| Ukuran | BEFORE | AFTER |
| --- | ---: | ---: |
| PDF / halaman | 10 / 40 | 10 / 40 |
| Chunk | 141 | 80 |
| Rata-rata karakter | 447,79 | 673,26 |
| Minimum aktual | 101 | 316 |
| Maximum aktual | 500 | 1.172 |
| Section dikenali | belum tersedia | 80/80 (100%) |
| Embedding | 141 | 80 baru |
| Dimensi | 1.024 | 1.024 |

Rata-rata di bawah target 900 karena batas section dihormati. Tidak semua chunk dibesarkan sampai target.

Contoh lama `01_SOP_Cuti_dan_Kehadiran.pdf|1|2` dimulai `an, keterlambatan...` dan berakhir `Hak cuti tahunan teta`: kata/kalimat terpotong. Contoh baru:

| ID (prefix file disingkat) | Section / isi yang tetap bersama |
| --- | --- |
| `02…pdf|2|2` | `2.2 Perjalanan Dinas`: domestik 5 hari, internasional 10 hari, approval, pengecualian darurat dengan Director, pertanggungjawaban uang muka 7 hari. |
| `06…pdf|2|2` | `2.2 Vendor Onboarding dan Evaluasi`: verifikasi sebelum PO; legalitas/rekening/konflik/layanan; evaluasi/status; akses vendor mengacu security. |
| `09…pdf|2|2` | `2.2 BYOD dan Keamanan`: registrasi IT, MFA, VPN, data sensitif dan perangkat pribadi. |
| `10…pdf|2|3` | `2.3 Offboarding`: handover, pencabutan akses, batas aset normal dan pengecualian kurir remote, reimbursement/final clearance. |
| `05…pdf|2|3` | `2.3 Konflik Kepentingan dan Hadiah`: aturan hadiah Rp500 ribu/HR serta larangan vendor peserta selama tender, terlepas nilainya. |

## Backup, rebuild dan integritas

Backup V2 lama dibuat dan diverifikasi byte sebelum perubahan runtime:

`chroma_data_backup_corpus_v2_char_chunking_20261020_161536/`

Backup V1 lama tetap:

`chroma_data_backup_corpus_v1_20261020_150251_4099ff1d/`

Rebuild memakai collection baru dalam staging. Seluruh 80 embedding dihitung ulang, bukan upsert campuran dengan 141 chunk lama. Validasi mencakup ID unik, metadata halaman/section, teks identik dengan fresh chunking, embedding nonkosong dan dimensi seragam, serta reopen dari proses baru. Staging baru diaktifkan setelah valid; proses aktivasi menyediakan pemulihan index lama bila swap/validasi gagal. Setelah aktivasi dilakukan reopen/validasi lagi. Staging sementara sudah tidak tersisa.

Runtime: `chroma_data/`, collection `dokumen_latihan`, 8 chunk per PDF. Logical SHA-256 aktif:

`0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`

Sepuluh PDF tidak berubah. Dataset, evaluator, rubric, hasil/review/manifest 16B dan arsip evaluation historis tetap identik dengan hash preflight. Regression guard V1 juga lulus. GET `/documents` melalui TestClient mengembalikan 10 dokumen / 80 chunk. Bukti: [corpus_smart_reindex_16c.json](corpus_smart_reindex_16c.json) dan [corpus_smart_test_integrity_16c.json](corpus_smart_test_integrity_16c.json).

## Hasil EXACT SAME 55 cases

Tidak ada tuning kedua setelah hasil terlihat. Manifest [corpus_smart_evaluation_manifest_16c.json](corpus_smart_evaluation_manifest_16c.json) membekukan engine, adapter, dataset, PDF dan index sebelum AFTER. Pemeriksaan akhir evaluation dan regression menyatakan semuanya tidak berubah.

| Metrik resmi | BEFORE 16B | AFTER 16C |
| --- | ---: | ---: |
| Overall pass | 29/55 (52,73%) | 33/55 (60,00%) |
| Retrieval Hit@1 | 47/49 (95,92%) | 47/49 (95,92%) |
| Retrieval Hit@3 | 48/49 (97,96%) | 49/49 (100,00%) |
| Answer factual correctness | 30/49 (61,22%) | 36/49 (73,47%) |
| Procedure completeness | 2/5 (40,00%) | 1/5 (20,00%) |
| Multi-topic | 3/4 (75,00%) | 4/4 (100,00%) |
| Comparison | 3/5 (60,00%) | 4/5 (80,00%) |
| Cross-document source coverage | 4/4 (100,00%) | 4/4 (100,00%) |
| Exception | 0/5 (0,00%) | 2/5 (40,00%) |
| False premise | 2/4 (50,00%) | 1/4 (25,00%) |
| Follow-up | 4/4 (100,00%) | 4/4 (100,00%) |
| Topic switch | 3/4 (75,00%) | 4/4 (100,00%) |
| Not-found | 4/4 (100,00%) | 4/4 (100,00%) |
| Helpful not-found | 4/4 (100,00%) | 4/4 (100,00%) |
| Overview | 2/2 (100,00%) | 2/2 (100,00%) |
| Citation availability | 45/49 (91,84%) | 45/49 (91,84%) |
| Citation evidence correctness | 31/49 (63,27%) | 34/49 (69,39%) |
| Citation required source coverage | 45/49 (91,84%) | 45/49 (91,84%) |

Denominator 49 mengecualikan 4 not-found dan 2 overview. Hit@K mengukur ditemukannya salah satu filename yang diharapkan, bukan kelengkapan seluruh factual span. Cross-document source coverage juga mengukur sumber, bukan entailment semua klaim. Metrik kategori dapat naik tanpa keseluruhan kasus pass jika citation gagal.

### Tujuh kasus fail → pass

| ID | Perubahan teramati |
| --- | --- |
| SF02 | Batas reimbursement berubah dari 5 hari kerja menjadi 30 hari kalender setelah transaksi, citation valid. |
| MT01 | Reimbursement + cuti lengkap; citation terpilih kini memenuhi rubric (2 evidence). Audit BEFORE sudah menganggap beberapa citation tambahannya valid, jadi ini juga perbaikan skor pemilihan citation. |
| CP03 | Rubric perbandingan WFH/BYOD dan citation lulus; ada klaim tambahan tidak didukung tentang WFH hanya dalam kota, lihat audit. |
| EX01 | Pengecualian internasional darurat: Director dan alasan bisnis tertulis, bukan otomatis ditolak. |
| TS04 | Verifikasi vendor kini meliputi legalitas, rekening, konflik kepentingan, dan layanan sebelum PO. |
| CI02 | Reimbursement kini eksplisit 30 hari kalender setelah transaksi dengan source benar. |
| CI03 | Corporate card hilang 30 menit ke issuer/Finance dan laptop hilang 1 jam ke Security, evidence keduanya tersedia. |

### Tiga regresi pass → fail

| ID | Dugaan layer / bukti |
| --- | --- |
| PR01 | Generation menghilangkan approval atasan langsung; Head of Division dan lead time 3 hari ada. Fact yang hilang tersedia dalam context. |
| MT03 | Jawaban corporate card/reimbursement benar, tetapi excerpt maksimum 350 karakter tidak mencakup bukti asli/digital yang berada di bagian lain chunk lebih panjang. Pemilihan/excerpt citation tetap seperti sebelumnya. |
| XD04 | Context tidak memuat span lengkap larangan hadiah dan citation gagal. Model tetap membalik pelaku menjadi hadiah **kepada** peserta tender; masalah inversi ini sudah dicatat audit16B meski raw BEFORE pass. |

### Sembilan belas kasus tetap fail dan diagnosis

| ID | Temuan utama AFTER |
| --- | --- |
| SF01, CI01 | Jawaban 12 hari kerja benar, tetapi numeric-only evidence selection tetap menghasilkan sources kosong. |
| PR03 | Penerima laporan Service Desk/Security tidak disebut walau ada dalam context. |
| PR04 | Jawaban hanya verifikasi sebelum PO; unsur verifikasi tidak dijelaskan walau context memuatnya. |
| PR05 | Handover 5 hari tidak terambil; jawaban onsite bercampur ketentuan aset remote; citation belum lengkap. |
| MT02 | Citation tambahan belum lolos rubric; jawaban juga menggeneralisasi approval15hari/IT luar Indonesia menjadi termasuk luar kota. |
| MT04 | Jawaban WFH/reviewApril benar; excerpt/gold matching pada citation tambahan belum lulus. |
| CP01 | Definisi vendor/procurement benar; excerpt350 tidak mencakup seluruh definisi vendor yang disyaratkan. |
| CP02 | Definisi reimbursement/card dan tenggat benar; excerpt lebih memilih aturan lanjutan daripada kedua definisi utama; beberapa sumber tambahan kurang relevan. |
| CP04 | HTTP502: `done_reason=length`, budget256. BEFORE definisi benar namun gagal rubric lead time yang tidak ditanya. AFTER menjadi kegagalan generation baru dalam kasus yang raw-nya memang sudah fail. Tidak ada retry/tuning budget. |
| XD01 | Bukti phishing tidak masuk context. Pendaftaran perangkat disebut tanpa eksplisit IT; verifier mengembalikan invalid-JSON/error, bukan verdict normal. |
| XD03 | Jawaban rekonsiliasi5hari dan larangan double claim benar; citation/excerpt belum mendukung seluruh fakta dan beberapa sumber tambahan tidak relevan. |
| EX02 | Pengecualian klaim terlambat tidak masuk context; model memberi not-found meski aturan umum tersedia. |
| EX03 | Pengecualian program wajib disebut, tetapi otoritas HR tidak disebut meski tersedia dalam context. |
| EX04 | Larangan hadiah tender benar, tetapi kewajiban melapor tidak eksplisit. Rubric juga meminta aturan umum500ribu/HR. BEFORE sudah menyebut tolak/lapor. |
| EX05 | Rule/exception tersedia tetapi model menjadikan3hari sebagai batas normal dan menyangkal pengecualian; citation juga gagal. Scorer secara keliru meluluskan answer/exception karena kata-kata cocok dari klaim yang berbeda. |
| FP01 | Premis30hari dikoreksi menjadi12hari, tetapi prosedur3hari dan approval tidak dijawab walau context lengkap. BEFORE prosedur lebih lengkap namun citation gagal. |
| FP02 | Premis otomatis naik dikoreksi; tanggal efektif sesuai suratHR tidak masuk context dan tidak dijawab. Citation tambahan menimbulkan gold matching fail. |
| FP03 | Tenggat5hari dijawab tetapi premis penggunaan pribadi tidak dibantah walau larangan ada dalam context. |

Audit [evaluation_v2_review_16c.json](evaluation_v2_review_16c.json) mencakup seluruh kasus berubah dan seluruh failure (30 kasus termasuk satu stable pass pembanding). Skor resmi tidak ditimpa audit. Selain regresi raw, audit menemukan **CP03**, **MT02**, dan **EX05** mengandung generalisasi/kondisi salah; CP04 menjadi truncated generation dan FP01 kehilangan prosedur. Khusus exception resmi 2/5, salah satunya EX05 merupakan false positive semantik. Karena itu kenaikan angka otomatis tidak sama dengan semua aspek kualitas membaik. Variasi keluaran model juga dapat berkontribusi; satu run ini tidak membuktikan penyebab tunggal setiap perubahan.

## Pengujian dan artefak

Setelah evaluation dijalankan lagi seluruh regression suite: **255 Python tests + 19 Node tests = 274 pass, 0 fail**. Dua puluh satu test baru mencakup batas kalimat, paragraf, heading/fallback, ukuran besar, rule/exception, overlap, ID/page deterministik, preservasi token PDF, ingestion/Chroma retrieval/neighbor/evidence/snapshot metadata, integritas runtime dan adapter pembanding. Tidak ada test corpus lama yang dilewati.

Snapshot aktif sebelum dan sesudah test identik (80 record/embedding, dimensi1024, SHA di atas). Semua fixture upload/replace/delete menggunakan temporary store. Bukti pengujian: `.qa_16c_tests_post_evaluation.log` dan `corpus_smart_test_integrity_16c.json`.

Artefak utama:

- `corpus_smart_preflight_16c.json`: backup, BEFORE141 dan hash yang dilindungi.
- `corpus_smart_inspection_16c.json` / `CORPUS_SMART_CHUNKS_16C.md`: inspeksi yang dibekukan sebelum evaluation.
- `corpus_smart_reindex_16c.json`: validasi staging, aktivasi, reopen.
- `corpus_smart_evaluation_manifest_16c.json`: input AFTER yang dibekukan.
- `evaluation_v2_result_16c.json`: 55 respons API aktual, trace retrieval/generation/verifier/evidence, skor dan comparison.
- `evaluation_v2_review_16c.json`: audit manual tanpa mengubah rubric.
- `corpus_smart_test_integrity_16c.json`: hasil regression dan nonmutation proof.

Perintah regression:

```powershell
python -m unittest discover -q
node --test test_frontend_history.cjs test_frontend_documents.cjs
```

Perintah evaluator AFTER adalah `python -u evaluate_16c.py`; output yang sudah ada sengaja ditolak agar tidak menimpa pengukuran ini. `--resume` hanya menjalankan kasus yang belum ada dengan input beku yang sama. Tidak perlu rebuild/evaluation ulang untuk membaca laporan.

Corpus V2 aktif dan arsip V1 tetap aman; backup char chunking tersedia. Tidak dilakukan tuning tahap lain, pergantian model, atau pengukuran kedua untuk memilih hasil yang lebih baik.
