# Demo lokal Ruang Dokumen

Target: memperlihatkan alur pertanyaan → jawaban → bukti sumber, bukan mengklaim semua pertanyaan terjawab sempurna. Gunakan corpus latihan V2 yang sudah ada. Tidak ada model call/benchmark baru untuk menyusun panduan ini.

## Persiapan

- [ ] Python 3.11/venv dan requirements tersedia; Node jika ingin menjalankan tes UI.
- [ ] Ollama sudah terpasang dan berjalan di loopback; `ollama list` memuat kedua model exact.
- [ ] `.env` telah ditinjau, tanpa secret di source/screenshot; diagnostics opt-in.
- [ ] Pasangan `documents/` + `chroma_data/` siap: 10 PDF/40 halaman/80 record, bukan DB kosong.
- [ ] Jalankan `.\run_local_demo.ps1 -CheckOnly -OfflineCheck` untuk prasyarat tanpa network.
- [ ] Untuk demo **inference nyata yang dipilih operator**, jalankan `.\run_local_demo.ps1 -Diagnostics`, buka http://127.0.0.1:8000.
- [ ] `/health` hidup. `/ready` opsional memeriksa dependency tanpa inference, tetapi membuka SDK Chroma seperti runtime normal; jangan gunakan untuk audit byte-identical.
- [ ] Pakai profil browser/origin tetap; percakapan lama bisa dihapus melalui UI jika memang dikehendaki.

Menjalankan pertanyaan di bawah melakukan inference lokal. Panduan ini **tidak mengeksekusinya otomatis**. Periksa jawaban aktual/citation, jangan menempelkan jawaban contoh seolah hasil model.

## Tujuh skenario

| # | Pertanyaan/aksi | Asal pertanyaan | Yang diperlihatkan |
|---|---|---|---|
| 1 — Factual | `Berapa jatah cuti tahunan setelah masa kerja tiga bulan?` | SF01, dataset V2 | Jawaban singkat, satuan hari kerja, sumber SOP cuti; bandingkan langsung dengan PDF. |
| 2 — Prosedur | `Bagaimana prosedur reimbursement Rp1,5 juta, bukti apa dan batas pengajuannya?` | PR02 | Kelengkapan prosedur, bukti, persetujuan, tenggat; cek apakah excerpt mendukung tiap klaim. |
| 3 — Perbandingan | `Apa bedanya reimbursement dengan corporate card?` | CP02 | Bedakan dua kebijakan dan sumbernya; kasus ini pernah sulit, jangan menjanjikan pasti lulus. |
| 4 — Pengecualian | `Perjalanan internasional saya tinggal 4 hari lagi. Apakah otomatis tidak bisa diajukan?` | EX01 | Aturan umum vs pengecualian; cek dukungan context, status verifier/revision jika dipanggil. |
| 5 — Multi-topic | `Jelaskan promosi dan pelatihan.` | MT01 | Routing multi-topic, jumlah chunk/context, sumber tiap topik. Jangan menganggap semua trace memuat filename/ranking. |
| 6 — Follow-up + percakapan | `Bagaimana cara reimbursement?` lalu `Kalau batas waktunya?` | Skenario follow-up project; kebijakan terkait SF02/PR02 | Pertanyaan kedua mempertahankan makna reimbursement. Buat percakapan baru, tanyakan cuti, ganti nama, kembali ke percakapan pertama. Riwayat lokal tetap terpisah. |
| 7 — Explainability + PDF | Setelah jawaban baru, klik `Buka sumber`, kembali lalu `Lihat proses RAG` | Panel 17F-D | PDF/file/halaman/excerpt; budget vs actual token, tahap QC yang benar-benar berjalan, waktu yang tersedia. Buka sebelum request lain/reload agar request ID masih cocok. |

Overview tambahan bila dibutuhkan: `Topik apa saja yang bisa saya tanyakan?` memakai katalog dokumen, bukan generation faktual biasa; verifier/evidence dapat tidak berlaku. Bukan skenario kedelapan yang harus dijalankan.

## Alur presentasi yang reproducible

1. Tampilkan corpus latihan pada sidebar dan jelaskan perusahaan fiktifnya.
2. Gunakan pertanyaan di tabel tanpa mengubah model, prompt, index atau budget. Output model dapat bervariasi; reproducible di sini berarti langkah dan corpus konsisten, bukan janji output identik.
3. Prioritaskan skenario 1 → 6 → 7 untuk demo pendek. Gunakan 2–5 untuk diskusi teknis/limitasi.
4. Buka sumber setelah jawaban, bukan hanya menunjukkan nama citation. Jika viewer tidak mengikuti `#page=`, pindah halaman secara manual.
5. Jelaskan diagnostics bukan chain-of-thought. Timeline bertingkat dapat saling mencakup; jangan menjumlahkannya sebagai latency total baru.
6. Tunjukkan safe state bila trace sudah tergantikan request lain. Setelah reload, chat/citation tersimpan tetapi binding diagnostics hilang secara sengaja.
7. Akhiri dengan batasan: skor artefak current runtime 34/55, bukan eksperimen Luna 39/55. Tidak ada tuning saat demo.

## Demo tanpa Ollama / tanpa inference

Untuk presentasi UI yang eksplisit berlabel **fixture**, gunakan infrastruktur existing:

```powershell
.\.venv\Scripts\python.exe diagnostics/explainability_qa_server_17f_d.py
```

Buka **http://127.0.0.1:8893**, bukan port aplikasi 8000. Server ini menyajikan asset frontend asli dengan jawaban, katalog, trace/timing/token dan PDF kosong **sintetis**; tidak menjalankan RAG atau membuka active Chroma. Gunakan skenario UI reimbursement/cuti, conversation switching, citation dan panel. Ctrl+C menghentikan server.

Fixture **tidak membuktikan** ketepatan jawaban, keberhasilan ingestion atau performa model. PDF mock kosong juga bukan PDF corpus asli. Port berbeda memiliki localStorage terpisah. Jangan mempresentasikan angka timing fixture sebagai real latency. [Screenshot berlabel](SCREENSHOTS.md) dapat dipakai tanpa menyalakan server apa pun.

## Administrasi dokumen tanpa mengubah corpus benchmark

Tunjukkan disclosure admin, pemilih PDF, tombol Upload/Ganti/Hapus, serta status. Untuk mutation demo, pakai fixture 8893 atau pasangan PDF/Chroma disposable yang sudah disiapkan secara offline dan diarahkan lewat `DOCUMENTS_DIR`/`CHROMA_DIR` sebelum startup. Jangan menyalin data saat aplikasi/writer masih aktif.

Fixture mutation hanya mensimulasikan respons; katalog mock tidak mencerminkan ingestion nyata. Jangan menjalankan delete/replace/upload pada corpus aktif untuk screenshot. Tidak ada langkah mutation yang dieksekusi pada tahap 17F-E.

## Bila demo bermasalah

| Gejala | Langkah operator |
|---|---|
| `Layanan AI sedang tidak tersedia.` / 503 `AI_UNAVAILABLE` | Periksa Ollama dan model exact; safe error memang menyembunyikan detail. Tinjau log/request ID lokal tanpa membagikan credential. |
| 503 `SERVICE_BUSY` | Tunggu request aktif selesai; default satu slot, tidak auto-retry. Gunakan retry UI setelah siap. |
| 429 | Tunggu jendela rate limit; jangan melakukan loop request. |
| Admin ditolak | Token kosong = read-only; masukkan secret lokal yang benar di tab. Bukan login user. |
| Panel tidak tersedia | Pastikan `-Diagnostics`, akses loopback, ada jawaban baru dan ID cocok. Reload/trace global terganti bukan alasan membuat trace palsu. |
| Citation lama 404 | Sumber dapat sudah dihapus; replace nama sama menunjuk versi terbaru. Riwayat bukan arsip versi PDF. |
| Browser tidak punya history | Pastikan profil/origin sama dan storage tersedia; fallback UI tetap bisa dipakai. |

Retry mengirim pertanyaan/history snapshot yang sama tanpa user message duplikat. Jangan menambahkan timeout/auto-retry/model switching selama presentasi. Tidak ada jaminan semua request selesai dalam 300 detik: beberapa call dapat berjalan berurutan.
