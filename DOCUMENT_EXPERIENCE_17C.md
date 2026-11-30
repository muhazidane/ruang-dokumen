# Tahap 17C — Upload & Document Experience

Status: selesai. Perubahan dibatasi pada UX dokumen, pesan error, logging operasi, dan pengujian. Tidak ada token streaming, model call baru selama QA, benchmark baru, atau tuning RAG.

## 1. Audit flow sebelum perubahan

Backend sudah menyediakan upload, replace, delete, katalog, dan pembukaan PDF aktif. Upload memvalidasi file, membuat staging sementara, mengekstrak teks per halaman, memakai chunker serta embedding existing, lalu menulis record deterministik ke collection existing. Replace menyiapkan seluruh pengganti sebelum commit; replace/delete menyimpan snapshot PDF dan record untuk rollback.

Mekanisme tersebut dipertahankan. Kekurangan awal terutama berada pada pengalaman pengguna: informasi file terpilih terbatas, batas ukuran diduplikasi di frontend, duplicate hanya menjadi error, delete memakai browser `confirm`, replace dari picker belum meminta konfirmasi eksplisit, dan beberapa pesan kegagalan dapat membawa detail teknis.

## 2. Perubahan UX upload

- Pilihan file menampilkan nama, ukuran, dan “Siap diproses” setelah validasi awal lulus.
- Selama request tampil “Mengunggah dan memproses …”, tanpa persentase atau klaim tahapan ingestion.
- Control dokumen dikunci selama operasi dan refresh katalog. Control chat tidak ikut dikunci.
- Klik ganda dicegah dengan pending state. Success/error/network failure mengembalikan control melalui `finally` setelah refresh selesai.
- Success menyebut nama dokumen dan bahwa dokumen siap ditanyakan. Input file dan ringkasan pilihan direset; katalog dibuka dan dimuat ulang tanpa reload halaman.

## 3. Validasi upload dan keamanan filename

Frontend memeriksa ekstensi, MIME jika tersedia, file kosong, dan batas ukuran yang diterima dari backend. Pemeriksaan frontend adalah bantuan awal; backend tetap menentukan apakah file dapat diterima.

Validasi backend existing tetap dipakai:

- Ekstensi `.pdf`, MIME yang diizinkan, header `%PDF-`, ukuran, dan keberhasilan parsing.
- `validasi_nama`: panjang maksimum 180 karakter, karakter nama terbatas, penolakan nama perangkat Windows yang dicadangkan, separator path/karakter khusus, serta nama akhir yang tidak aman.
- `target_aman`: menolak symbolic link dan memastikan resolved parent berada di folder dokumen yang diizinkan.
- Duplicate case-insensitive diperiksa terhadap file dan knowledge base.
- Embedding harus terisi, numerik finite, dan memiliki dimensi yang sesuai collection.

Tidak ada pelonggaran path traversal atau penggunaan filename sebagai path arbitrary.

## 4. Batas ukuran: satu sumber backend

Konstanta existing `document_ingestion.MAX_PDF_BYTES = 10 * 1024 * 1024` dipertahankan: 10 MiB (10.485.760 byte). Tidak ditambahkan konfigurasi ukuran lain.

`GET /documents` sekarang menambahkan `upload_limit_bytes`. Frontend menggunakan nilai ini untuk label dan validasi, sehingga tidak lagi menyimpan angka batas upload tersendiri. Label UI menggunakan satuan MB berbasis 1024.

Contoh bentuk katalog:

```json
{
  "documents": [
    {"source_file": "Panduan.pdf", "chunk_count": 8, "page_count": 4}
  ],
  "total": 1,
  "upload_limit_bytes": 10485760
}
```

File terlalu besar ditolak HTTP 413 dengan `PDF_TOO_LARGE` dan pesan “Ukuran file melebihi batas yang diizinkan.”

## 5. Duplicate handling

Upload duplicate mengembalikan HTTP 409 dengan `code: DOCUMENT_EXISTS`. Frontend mempertahankan file pilihan dan menawarkan dialog **Batal / Ganti dokumen**. Tidak ada overwrite otomatis.

Hanya konfirmasi penggantian yang mengirim `PUT /documents/{filename}` memakai file pilihan tersebut. Tidak ada POST kedua atau salinan dokumen dengan identitas baru. Conflict 409 selain `DOCUMENT_EXISTS` tidak otomatis menawarkan replace. Pembandingan nama tetap case-insensitive; backend mempertahankan nama kanonis dokumen aktif.

## 6. Replace lifecycle

Flow: pilih PDF dari tombol Ganti atau terima duplicate → validasi pilihan → dialog dengan nama/ukuran dan penjelasan penggantian → Batal atau konfirmasi → PUT existing → feedback → GET katalog.

Pada pending, item terkait menampilkan “Memproses pengganti...”. Batal/Escape tidak mengirim PUT. Penggantian mempertahankan source identity sehingga citation URL existing tetap membuka dokumen dengan nama yang sama.

Backend tetap menyiapkan parse, chunks, dan seluruh embedding pengganti sebelum mengubah data aktif. Commit mengganti PDF dan record, menghapus chunk ekor versi lama, lalu memverifikasi hasil. Mekanisme ini tidak dibangun ulang pada 17C.

## 7. Delete lifecycle

Tombol Hapus membuka dialog berlabel `Hapus “nama-file.pdf”?` dengan penjelasan bahwa dokumen dihapus dari basis pengetahuan. Fokus awal ada pada Batal; Escape membatalkan. Ini memakai elemen HTML `<dialog>` yang diberi style existing, bukan `window.confirm` atau modal framework.

Konfirmasi mengirim DELETE existing, menampilkan “Menghapus...” pada item, lalu memuat ulang katalog. Success menyebut dokumen berhasil dihapus. Failure menampilkan pesan aman, memulihkan control, dan membaca kembali katalog; dalam skenario backend berhasil rollback, item lama tetap tersedia. Cancel tidak melakukan mutation.

## 8. Staging dan rollback ingestion

Algoritma ingestion/rollback existing tidak berubah. Upload baru disiapkan di staging sebelum commit. Replace/delete mengambil snapshot PDF, teks, metadata, ID, dan vector lama. Jika commit gagal, rollback mencoba pemulihan file dan database secara terpisah; record dipulihkan dari vector snapshot tanpa membuat ulang embedding lama.

Pembersihan menggunakan union ID lama dan ID yang direncanakan agar batch parsial atau chunk tambahan pengganti tidak tertinggal. Verifikasi memeriksa ID, teks, metadata, embedding, dan file terkait. Pengujian existing menyuntikkan kegagalan embedding, penulisan Chroma parsial, batch kedua, verifikasi, file commit, serta rollback.

Rollback bersifat **best effort**, bukan transaksi atomik lintas filesystem dan Chroma. Jika pemulihan sendiri gagal, response bukan success: HTTP 500 `DOCUMENT_ROLLBACK_INCOMPLETE`, dengan pesan agar pengguna memeriksa daftar dokumen sebelum mencoba lagi. Tidak ada jaminan pemulihan otomatis setelah proses server crash.

## 9. Empty state, PDF rusak, dan PDF tanpa teks

- Katalog kosong menampilkan “Belum ada dokumen” disertai arahan menambahkan PDF.
- File kosong ditolak sebelum ingestion.
- File non-PDF/header palsu ditolak; parser PDF gagal menghasilkan HTTP 422 `PDF_UNREADABLE` dengan instruksi aman memeriksa kerusakan/password.
- PDF valid tanpa teks usable menghasilkan HTTP 422 `PDF_NO_TEXT`: “PDF tidak memiliki teks yang dapat diproses.” Tidak ada OCR atau empty record yang dimasukkan.
- Kegagalan persiapan pengganti tidak mengubah PDF, record, atau katalog lama; ini diuji dengan snapshot.

## 10. Katalog dan refresh

Katalog menampilkan filename dan jumlah **halaman berteks**, bukan Chroma ID, dimensi embedding, raw metadata, atau path internal. Angka ini berasal dari distinct halaman record terindeks, bukan klaim jumlah seluruh halaman fisik PDF.

Setelah upload/replace/delete selesai, UI melakukan GET katalog tanpa full page reload dan tanpa polling berkala. Pada error mutation, refresh juga membantu memeriksa hasil yang belum pasti. Duplicate yang sedang menunggu konfirmasi tidak memicu mutation/refresh tambahan.

Jika mutation sudah berhasil tetapi GET berikutnya gagal, status mutation tetap sukses dan kegagalan refresh ditampilkan tersendiri. Daftar terakhir dapat tetap terlihat sampai berhasil dimuat kembali; UI tidak mengklaim refresh berhasil.

## 11. Error aman dan logging operasi

Wrapper `api.document_response` dipakai oleh list/upload/replace/delete. Endpoint dan payload success existing dipertahankan, kecuali tambahan metadata batas upload pada katalog. Kegagalan mengandung `detail`, `code`, `request_id`; response menyertakan header `X-Request-ID` yang sama.

Contoh dependency failure:

```json
{
  "detail": "Layanan AI sedang tidak tersedia.",
  "code": "AI_UNAVAILABLE",
  "request_id": "<request-id>"
}
```

Dependency Ollama tidak terhubung/model embedding tidak tersedia dipetakan ke pesan aman. Status dependency mengikuti penyebab existing: 503 untuk unavailable, 502 untuk error upstream lain, 504 untuk timeout. `/chat` dan kontrak error 17A tidak diubah.

Unknown 5xx memakai pesan layanan dokumen generik. Frontend juga memasker unknown 5xx/non-JSON dan menampilkan arahan koneksi jika fetch gagal. Detail exception/PyPDF/Chroma tidak ditampilkan kepada pengguna.

Log operasi mencatat operation, result, request_id, safe filename, serta pada failure code, kelas exception/cause, dan lokasi stack. Payload/message exception tidak dicetak oleh logger operasi ini agar isi PDF, vector, atau credential tidak terbawa. Nama tidak valid diganti marker log. Pembatasan ini berarti diagnosis tertentu memerlukan pemeriksaan lokasi kode, bukan raw exception message.

## 12. Accessibility dan pemeriksaan browser

- File selection/status memakai status/aria-live; item pending memakai `aria-busy`.
- Disabled menggunakan properti `disabled`, bukan tampilan saja.
- Dialog memakai judul/deskripsi yang terhubung, fokus awal Batal, dukungan Escape, dan pemulihan fokus pada cancel.
- Filename/status panjang dibungkus; action dan dialog tetap berada dalam viewport.

QA browser memakai request mutation yang dimock; tidak mengunggah, mengganti, atau menghapus PDF aktif:

| Pemeriksaan | Hasil |
| --- | --- |
| Mobile 375 × 812 | `body.scrollWidth = 375`; katalog clientWidth/scrollWidth sama-sama 318; tidak ada overflow horizontal yang teramati |
| Filename sekitar 115 karakter | Nama terpilih/katalog membungkus; tombol dan status tetap terlihat |
| Dialog mobile | Batas kiri 18 dan kanan sekitar 357 dalam viewport 375; fokus pada Batal |
| Duplicate → cancel → konfirmasi | Cancel tanpa PUT; konfirmasi mengirim satu PUT lalu GET; pilihan direset pada sukses |
| Desktop 1280 × 960 | Dialog delete, cancel, konfirmasi, feedback, dan empty state berfungsi |

Interaksi Escape, pending control, dan chat/history juga diuji otomatis. Pembacaan dengan screen reader fisik belum diuji; ini pemeriksaan accessibility dasar.

## 13. Hasil automated test

**364 test lulus, 0 gagal:**

| Suite | Hasil |
| --- | --- |
| `python -m unittest discover -q` | 317 lulus |
| `node --test test_frontend_history.cjs test_frontend_documents.cjs` | 42 lulus: 20 dokumen, 22 chat/history/progress/citation |
| `python diagnostics/test_json_transport_candidate.py` | 5 mock transport regression lulus |

Ditambahkan 8 test Python khusus 17C dan 9 test frontend. Test existing disesuaikan untuk kontrak pesan aman/konfirmasi baru serta hash delta produksi yang tepat; tidak ada penghapusan pemeriksaan RAG untuk meloloskan perubahan di luar scope.

Coverage mencakup seluruh 22 skenario minimum: pilihan valid, non-PDF, oversize, kosong, corrupt, no-text, submit ganda, upload refresh, duplicate/replace eksplisit, cancel replace, replace refresh, rollback pengganti, konfirmasi/cancel/success/failure delete, cleanup loading, masking traceback, empty catalog, nama panjang, clickable PDF, serta chat/history. Failure injection memakai temporary PDF/Chroma dan mock embedding; tidak mematikan Ollama dan tidak memanggil model.

Log lengkap: [.qa_document_experience_17c.log](.qa_document_experience_17c.log). Receipt: [document_experience_validation_17c.json](diagnostics/document_experience_validation_17c.json).

## 14. File yang dibuat/diubah

| File | Perubahan |
| --- | --- |
| `api.py` | Wrapper response/log operasi dokumen, request_id, metadata batas upload; `/chat` tetap |
| `document_ingestion.py` | Kode/pesan error aman; algoritma ingestion, chunking, staging/commit/rollback tetap |
| `frontend/documents.js` | Pilihan file, konfigurasi batas, dialog, pending, duplicate/replace, feedback/katalog |
| `frontend/index.html` | Status pilihan, label batas dinamis, dialog berlabel |
| `frontend/style.css` | Wrapping nama/status dan style dialog responsif |
| `test_document_experience.py` (baru) | Validasi, safe error/log, duplicate, integritas failure |
| `test_frontend_documents.cjs` | Regression dokumen dan test UX baru |
| `test_document_upload.py` | Ekspektasi kode/pesan aman baru |
| `test_api.py`, `test_twohop_expansion.py` | Pengakuan delta hash 17C yang eksak; guard non-scope tetap ketat |
| `diagnostics/check_document_experience_17c.py` (baru) | Full regression dan integrity check tanpa benchmark/model call |
| `diagnostics/document_experience_preflight_17c.json` (baru) | Hash sebelum perubahan |
| `diagnostics/document_experience_delta_17c.json` (baru) | Hash before/after lima file produksi yang diizinkan |
| `diagnostics/document_experience_validation_17c.json` (baru) | Receipt test/integrity dan physical database delta |
| `.qa_document_experience_17c.log`, `.qa_documents_targeted_17c.log` (baru) | Log regression final dan percobaan targeted awal; hasil resmi final memakai log pertama |
| `DOCUMENT_EXPERIENCE_17C.md` (baru) | Laporan ini |

Tidak diperlukan dependency baru. `main.py`, RAG runtime, model, prompt, router, rewriter, ±2 expansion, Top K, selector, verifier, citation, dataset, scorer, serta artifact benchmark historis tidak diubah.

## 15. Bukti integritas baseline

Semua check pada receipt final bernilai `true`: database logical snapshot, PDF, historical files, backup, harness, dataset, scorer, approved production delta, file existing di luar izin, serta hash hasil resmi 16F-B.

Isi corpus tetap **10 PDF, 40 halaman, 80 record, 80 embedding, dimensi 1024**, 80 ID unik, masing-masing 8 record per PDF. Fresh chunks cocok dengan baseline. Fingerprint ID/teks/metadata/vector tetap:

```text
0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683
```

**Catatan physical database:** dua file internal Chroma berubah secara byte selama QA katalog yang mencakup pembacaan GET `/documents`: `chroma.sqlite3` dan segment `length.bin`. Hash before/after dicatat di `database_binary_delta` pada receipt. Penyebab internal storage yang persis tidak dibuktikan; ini tidak disamakan dengan jaminan byte-identical database. Pemeriksaan seluruh isi logis setelahnya tetap cocok dengan snapshot beku. Tidak dilakukan ingestion/reindex/mutation corpus aktif, dan file fisik tersebut tidak dipulihkan secara paksa.

PDF, backup, serta artifact benchmark historis tetap identik menurut pemeriksaan hash. Hasil quality terakhir tetap 16F-B **35/55**; angka ini berasal dari artifact lama, bukan benchmark baru. QA 17C melakukan **0 live AI call dan 0 benchmark**. Server sementara QA sudah dihentikan; Ollama pengguna tidak dimatikan.

## 16. Batasan dan cara pengujian manual

- Lock backend bersifat process-local; bukan distributed lock. Chat tidak memakai lock operasi dokumen dan dapat membaca ketika commit berlangsung. Tidak ditambahkan isolasi transaksi chat pada tahap ini.
- Snapshot rollback berada di RAM; crash recovery durable atau transaksi atomik lintas PDF/Chroma belum tersedia.
- Pending control dibersihkan setelah request/refresh selesai atau gagal. Request yang tidak pernah selesai masih menunggu timeout lapisan jaringan/dependency existing; tidak ditambahkan cancellation/deadline baru.
- Jika katalog/config awal gagal dimuat, frontend belum mengetahui batas byte; backend tetap menolak oversize. Batas ini memvalidasi file di ingestion, bukan menambah limit request multipart pada reverse proxy.
- Network disconnect dapat membuat hasil mutation belum pasti. UI meminta memeriksa daftar sebelum mencoba kembali; refresh yang juga gagal dapat meninggalkan daftar lama dengan pesan error.
- Tidak ada OCR, batch upload, queue, auth, rate limiting, preview baru, polling, atau streaming.

Jalankan aplikasi:

```powershell
python -m uvicorn api:app --reload
```

Buka `http://127.0.0.1:8000`. Untuk latihan mutation tanpa mengubah baseline resmi, gunakan salinan workspace/knowledge base uji. Pilih PDF teks milik sendiri dan periksa nama/ukuran/ready, upload sukses/katalog, duplicate lalu Batal dan Ganti, penggantian valid, delete lalu Batal dan konfirmasi, serta katalog kosong. Coba file kosong/non-PDF/rusak/no-text/oversize dan pastikan error aman serta control kembali aktif. Periksa nama panjang pada layar sempit. Kirim chat dan buka citation PDF untuk memeriksa flow existing tetap tersedia.

Untuk mengulang regression offline dan integrity check:

```powershell
python diagnostics/check_document_experience_17c.py
```

Tahap 17C berhenti di sini. Tidak dilanjutkan ke implementasi tahap berikutnya.
