# Ruang Dokumen — migrasi Corpus V2, Tahap 16A

Migrasi dilaksanakan 20 Oktober 2026. Status: **selesai**. Ini laporan migrasi
dan smoke test, bukan evaluation dataset atau skor kualitas baseline V2.

## Backup, rebuild, dan aktivasi

- Database sebelum migrasi: **42 record, 6 sumber, dimensi 1024**.
- Backup unik: `chroma_data_backup_corpus_v1_20261020_150251_4099ff1d/`.
  Seluruh file backup dibandingkan SHA-256 dengan database lama setelah
  worker snapshot menutup koneksi. Tidak ada backup lama yang ditimpa.
- Rebuild memakai direktori staging baru dan `create_collection`, bukan
  `upsert` collection lama. Collection tetap bernama `dokumen_latihan`.
- Pipeline yang dipakai kembali: `document_ingestion.prepare_pdf`,
  `write_records`, `verify_records`, `pdf_reader`, `chunker`, dan `embedder`.
- Chunk size tetap **500**, overlap **100**; satu halaman di-chunk terpisah.
  Embedding tetap `qwen3-embedding:0.6b`; generation tetap `qwen3:4b-instruct`.
- Seluruh PDF selesai di-ingest dan diverifikasi di staging. Staging dibuka
  kembali oleh proses Python baru, lalu diaktifkan sebagai `chroma_data/`.
  Database aktif dibuka dan dibandingkan lagi dari proses baru.
- Jika ingestion gagal, database aktif lama tetap tersedia, staging parsial
  dibersihkan, dan backup dipertahankan. Jika aktivasi/validasi aktif gagal,
  folder lama dipulihkan. Cleanup tidak pernah menghapus backup historis.
- Pergantian folder dilakukan saat tidak ada server API berjalan. Worker
  terpisah memastikan handle ChromaDB Windows tertutup sebelum rename.

## Hasil verifikasi runtime V2

**10 PDF, 40 halaman, 141 chunk, 141 embedding, 1024 dimensi, 141 ID unik.**
Semua vector tidak kosong dan berisi angka finite dengan dimensi konsisten.
Seluruh metadata `source_file`, `page_number`, `chunk_number`, dan teks tersedia.

| source_file aktif di ChromaDB | Halaman | Chunk |
| --- | ---: | ---: |
| `01_SOP_Cuti_dan_Kehadiran.pdf` | 4 | 16 |
| `02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf` | 4 | 15 |
| `03_SOP_Keamanan_Akses_dan_Perangkat.pdf` | 4 | 14 |
| `04_SOP_Kinerja_dan_Pengembangan.pdf` | 4 | 13 |
| `05_SOP_Komunikasi_dan_Etika_Kerja.pdf` | 4 | 14 |
| `06_SOP_Pengadaan_dan_Vendor.pdf` | 4 | 13 |
| `07_Kebijakan_Kompensasi_dan_Promosi.pdf` | 4 | 14 |
| `08_Kebijakan_Corporate_Card_dan_Pengeluaran_Bisnis.pdf` | 4 | 14 |
| `09_Kebijakan_Remote_Work_dan_BYOD.pdf` | 4 | 13 |
| `10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf` | 4 | 15 |

Pemeriksaan stale record mencocokkan **seluruh himpunan ID**, teks setiap
chunk, dan metadata dengan ekstraksi ulang 10 PDF aktif. Pemeriksaan ini
juga mencakup enam filename yang sama dengan V1. Tidak ada ID tambahan,
teks lama yang berbeda dari ekstraksi V2, atau sumber di luar 10 PDF aktif.
Seluruh PDF juga dicocokkan digest-nya agar perubahan file saat ingestion
terdeteksi. Embedding dibandingkan dengan hasil yang baru dibuat saat ingest.

Fingerprint logical database V2 setelah persist/reopen:
`997d7f64d6a814a9c523daf2116cfaaf0d9ccaacfecde9f3d179a2c3fc629748`.

Bukti lengkap tersimpan di
`corpus_v2_migration_16a_20261020_150251_4099ff1d.json`:
`exact_fresh_chunks_match=true`, `persistence_verified_new_process=true`,
`stale_records_absent=true`, dan seluruh digest PDF.

## Router dan katalog

Topik lama dipertahankan. Alias baru dibagi menjadi:

- Kompensasi: `gaji`, `salary`, `upah`, `kompensasi`, `remunerasi`.
- Promosi: `promosi`, `naik jabatan`, `kenaikan jabatan`.
- Corporate card: `corporate card`, `kartu perusahaan`, `kartu korporat`,
  `pengeluaran bisnis`.
- Remote work/BYOD: `remote work`, `kerja remote`, `kerja jarak jauh`, `BYOD`,
  `bring your own device`, `perangkat pribadi`, `laptop pribadi`.
- Lifecycle: `onboarding`, `karyawan baru`, `mutasi`, `offboarding`, `resign`,
  `pengunduran diri`, `keluar perusahaan`, `keluar dari perusahaan`.

Pencocokan generik mengutamakan frasa lebih spesifik: alias `perangkat`
di dalam `perangkat pribadi` tidak menciptakan topik keamanan tambahan.
Penyebutan keamanan secara independen tetap dikenali. Alias yang sama
otomatis dipakai explicit-topic detection dan topic-switch detection
melalui router yang sudah digunakan oleh query rewriter.

Dynamic catalog tetap membaca metadata collection, tanpa daftar statis atau
cache. Query overview aktual menampilkan **seluruh 10 dokumen** pada tabel
di atas, dengan label topik yang berasal dari nama file.

## Sembilan smoke test aktual

Nomor dokumen merujuk prefix filename pada tabel di atas. Kolom retrieval
adalah dokumen dalam primary Top 3 (per topik untuk multi-topic), bukan
klaim bahwa setiap dokumen tersebut dipilih sebagai citation final.

| # | Pertanyaan | Routing | Primary retrieval | Ringkasan jawaban aktual |
| --- | --- | --- | --- | --- |
| 1 | Berapa hari hak cuti tahunan? | single_topic | 01 | `12 hari kerja` |
| 2 | Bagaimana aturan perjalanan dinas internasional? | single_topic | 02 | Minimal 10 hari kerja; atasan dan Head of Division; pengecualian darurat melalui Director. |
| 3 | Apa informasi tentang gaji atau kompensasi? | single_topic | 07 | Review reguler April; kompensasi mempertimbangkan grade/performa/anggaran; promosi tidak menjamin kenaikan tertentu. |
| 4 | Apa aturan penggunaan corporate card? | single_topic | 02, 08 | Hanya biaya bisnis, bukan transaksi pribadi; bukti maksimal 5 hari kerja dan rekonsiliasi. |
| 5 | Apa aturan penggunaan perangkat pribadi saat remote work? | single_topic | 01, 09 | BYOD terdaftar, kontrol keamanan, kanal disetujui, dan managed profile. |
| 6 | Apa yang dilakukan ketika karyawan keluar dari perusahaan? | single_topic | 01, 10 | Offboarding: pencabutan akses, aset, handover, administrasi; akses paling lambat akhir hari kerja terakhir. |
| 7 | Jelaskan promosi dan pelatihan. | multi_topic | 04, 07 | Syarat promosi termasuk 12 bulan pada role dan evaluasi; pelatihan diajukan 10 hari kerja sebelumnya. |
| 8 | Jelaskan remote work dan keamanan perangkat. | multi_topic | 03, 09 | BYOD terdaftar/kontrol keamanan; password minimal 12 karakter; kehilangan perangkat dilaporkan maksimal 1 jam. |
| 9 | Topik apa saja yang bisa saya tanyakan? | overview | katalog, tanpa semantic query | Seluruh 10 dokumen/topik V2. |

Observasi: **9/9 routing sesuai**, dan **8/8 query faktual** memuat dokumen
yang diminta pada primary retrieval. Delapan generation berakhir
`done_reason=stop`; eval_count berturut-turut **6, 147, 179, 152, 85, 82,
199, 173**. Dua verifier multi-topic juga berhenti normal (7 token masing-masing).
Overview tidak memanggil generation.

**Catatan yang belum diperbaiki:** smoke #1 menghasilkan jawaban pendek
`12 hari kerja`, tetapi citation selector/fallback lama mengembalikan
`sources: []` dengan error `Evidence terpilih tidak memiliki kecocokan fakta
jawaban.` Primary retrieval dan context sudah berasal dari dokumen 01.
Temuan ini dicatat apa adanya; evidence/citation logic tetap dipertahankan
sesuai lingkup Tahap 16A. Karena itu hasil ini tidak disebut sebagai
"semua kualitas/citation V2 lulus".

Jawaban lengkap, metadata sumber final, routing/subquery, ID primary/context,
distance, trace citation, serta penggunaan token tersedia di
`corpus_v2_smoke_16a_20261020_150854_9537ff8d.json` dan `.qa_16a_smoke.log`.
Fingerprint database sebelum/sesudah smoke sama; engine dan arsip juga sama.

## Pengujian dan pemisahan histori V1

- `python -m unittest discover -q`: **214 lulus, 0 gagal**, terdiri dari
  198 regression test lama dan 16 test migration/router baru.
- `node --test test_frontend_documents.cjs test_frontend_history.cjs`:
  **19 lulus, 0 gagal**. Total **233 automated test lulus**.
- Runtime API melalui FastAPI TestClient: `/health` 200; `/documents` 200
  dengan total 10 dan 141 chunk; endpoint PDF dokumen 10 mengembalikan
  200, `application/pdf`, dan signature `%PDF-`.
- Test baru menguji backup identik/tidak overwrite, batas direktori aman,
  switch sukses, rollback kegagalan rename/validasi, cleanup ingestion gagal,
  stale teks dengan filename/ID sama, ID tambahan, embedding kosong,
  persistence proses baru, alias/topic switch, katalog dinamis, dan hash arsip.
- Dua test hash fondasi di `test_answer_verifier.py` dan `test_citations.py`
  disesuaikan: alias `query_router.py` kini boleh berkembang sesuai 16A.
  Semua komponen lain pada pemeriksaan hash lama tetap diperiksa. Test baru
  membandingkan seluruh quality pipeline dengan snapshot sebelum migrasi,
  dengan hanya router sebagai perubahan yang diizinkan.
- Fixture V1 yang menyebut 5/6 dokumen, 42 record, atau fakta V1 tetap
  dipakai untuk **logic test historis**, bukan ukuran kualitas runtime V2.
  Tidak ada perubahan membabi buta pada angka expected fixture tersebut.
- **18 file** dataset/evaluator/result/contoh historis dicatat SHA-256-nya
  sebelum migrasi dan diperiksa tetap identik. Semua hasil 14A–15B yang ada
  tetap tersimpan sebagai **Corpus V1 historical baseline**.
- Evaluator V1 tidak dijalankan sebagai pengukuran kualitas V2. Belum ada
  evaluation dataset atau baseline quality V2 baru yang dibuat.

## File yang dibuat/diubah

Baru:

- `corpus_migration.py`: backup unik, clean staging, validasi, switch/rollback.
- `smoke_corpus_v2.py`: sembilan query pengguna, observasi tanpa mutation/tuning.
- `test_corpus_migration.py`: 16 automated test baru.
- `corpus_v2_preflight_16a.json`: inventory/digest dan fondasi sebelum perubahan.
- `corpus_v2_migration_16a_20261020_150251_4099ff1d.json`: bukti migrasi.
- `corpus_v2_smoke_16a_20261020_150854_9537ff8d.json`: hasil smoke aktual.
- `CORPUS_V2_MIGRATION_16A.md`: laporan ini.

Diubah: `query_router.py`, `test_answer_verifier.py`, `test_citations.py`,
dan isi database runtime `chroma_data/`. Backup historis baru disimpan
terpisah. Log `.qa_16a_*` dan snapshot worker `.corpus_*` menyimpan jejak QA.
File ingestion, chunking, embedding, retrieval, generation, rewriting,
context expansion, verifier, evidence selector, API, frontend, dan evaluator
tetap memiliki hash yang sama seperti sebelum tahap ini.

## Pengujian manual

Database V2 sudah siap; tidak perlu menjalankan ingestion lagi.

```powershell
python -m uvicorn api:app --reload
```

Buka `http://127.0.0.1:8000`, periksa daftar 10 dokumen, ajukan pertanyaan
domain baru dan overview, lalu buka citation PDF jika tersedia. Catatan
`sources: []` pada smoke cuti di atas tetap berlaku sebagai observasi 16A.

Untuk mengulang smoke tanpa mengubah database:

```powershell
python -u smoke_corpus_v2.py
```

`python -u corpus_migration.py` adalah operasi rebuild offline; hentikan
server API sebelum menggunakannya. Setiap eksekusi memakai backup/staging
dan nama laporan baru sehingga artefak sebelumnya tidak ditimpa.
