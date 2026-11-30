# Catatan menjelaskan Ruang Dokumen

Ini catatan teknis untuk membantu menjelaskan implementasi aktual, bukan naskah klaim keberhasilan pribadi. Gunakan contoh yang benar-benar Anda pahami dan akui hasil yang belum sempurna.

## Inti project

Ruang Dokumen membantu pengguna menemukan jawaban di PDF kebijakan latihan melalui chat lokal. Jawaban dilengkapi rujukan PDF yang dapat diperiksa. Fokus portfolio adalah merangkai retrieval, quality control, traceability, reliability, dan UI yang mudah didemokan.

## Mengapa keputusan ini dipilih?

- **RAG:** model menerima potongan dokumen yang relevan pada setiap pertanyaan. Dokumen dapat diperbarui tanpa melatih ulang model. Retrieval yang kurang lengkap tetap dapat membuat jawaban salah.
- **FastAPI:** satu backend Python melayani JSON API dan file frontend; fungsi RAG yang sama digunakan tanpa menyalin pipeline ke browser.
- **Chroma embedded:** menyimpan vector/text/metadata secara persistent di disk lokal. Sederhana untuk portfolio satu proses; bukan klaim cocok untuk multi-tenant skala besar.
- **Qwen/Ollama:** menjalankan generation dan embedding di mesin lokal dengan dua model terpisah. Runtime tidak memerlukan API key cloud. Hardware memengaruhi latency, dan model exact perlu diprovision.
- **Vanilla frontend:** tidak memerlukan toolchain build. `fetch` menerima final JSON; progress UI menutup masa tunggu tanpa menampilkan draft yang bisa direvisi.

## Cara menjelaskan pipeline dalam satu menit

Pertanyaan mandiri langsung diroute; follow-up ambigu bisa ditulis ulang memakai tiga turn lengkap terakhir. Single-topic mencari Top 3, multi-topic mencari per sub-query lalu menggabungkan tanpa duplikat, sedangkan overview membaca katalog. Chunk tetangga ±2 pada halaman yang sama melengkapi context. Qwen menghasilkan draft; kasus tertentu diverifikasi dan bisa direvisi satu kali. Evidence dipilih terhadap jawaban final, lalu UI menampilkan jawaban dan citation yang dapat dibuka.

**Verifier** adalah lapisan pemeriksaan kondisional, bukan pembuktian kebenaran. Status skipped/pass/revise/invalid dan fallback harus dijelaskan sesuai metadata, bukan diasumsikan semua jawaban lolos QC.

**Evidence selector** memilih chunk pendukung klaim akhir dari kandidat context; bukan retrieval baru. Excerpt maksimal 350 karakter dapat memotong detail penting. Citation memudahkan pengecekan, tetapi tidak menjamin seluruh klaim terdukung.

## Tantangan yang terlihat dari artefak

1. **Context tidak lengkap:** chunking dan ranking memengaruhi fakta apa yang terlihat oleh generator. Same-page expansion membantu, tetapi tidak dapat memperbaiki semua kegagalan lintas halaman/dokumen.
2. **Kualitas dan budget berbeda:** adaptive budget 384/768/1024 adalah kemampuan produk; skor current runtime 34/55 berada di bawah 16F-B 35/55. Jangan menyebutnya peningkatan kualitas.
3. **Draft bukan jawaban final:** verifier/revision dan evidence memerlukan tahap akhir yang konsisten. Karena itu belum ada token streaming.
4. **State UI:** riwayat browser-local harus tetap terpisah antarpercakapan, retry tidak menduplikasi user message, dan diagnostic trace global tidak boleh disalahpasangkan ke jawaban lain.
5. **Reliability:** Ollama mati, model hilang, busy dan error dokumen membutuhkan pesan aman; detail penyebab berada di log lokal/request ID.

## Cara membaca hasil evaluasi secara jujur

| Tahap | Pass/55 | Yang dibandingkan |
|---|---:|---|
| 16B | 29 | Baseline Corpus V2 |
| 16C | 33 | Smart chunking |
| 16D | 39 | Luna generator-only; eksperimen terbaik |
| 16E | 38 | Full Luna |
| 16F-B | 35 | Qwen + context expansion ±2 |
| 17C-1 | 34 | Qwen + adaptive answer budget; skor artefak current runtime |

Angka berasal dari file hasil existing yang ditautkan di README. Eksperimen Luna memakai API historis; **runtime demo tetap Qwen lokal**. Tidak ada benchmark baru setelah packaging ini. 554 tes otomatis memeriksa perilaku software dengan mock/unit/fixture, bukan menjanjikan 554 jawaban model benar. Evaluator/rubric sendiri punya keterbatasan.

## Yang sebaiknya diperlihatkan saat interview

- Satu pertanyaan faktual, jawaban aktual, lalu PDF sumbernya.
- Follow-up dan percakapan baru untuk menunjukkan state management browser.
- Panel explainability dengan request ID yang cocok: budget vs actual, QC/evidence, timing yang tersedia; bukan chain-of-thought.
- Artefak kualitas beserta failure diagnostic, bukan hanya screenshot jawaban terbaik.
- Safe error/retry melalui fixture berlabel; jangan mematikan daemon orang lain atau memutasi corpus aktif untuk presentasi.

## Batasan dan arah berikutnya

Local demo, default satu active chat, shared admin token, tidak ada multi-user auth/cloud sync/OCR/streaming. Percakapan hanya di browser; trace diagnostics hanya request terakhir. Corpus adalah kebijakan simulasi, bukan dokumen rahasia perusahaan. Setup mesin baru membutuhkan model exact dan pasangan PDF/index; belum ada paket distribusi model yang mandiri.

Future work yang masuk akal: perbaikan retrieval/reranker berbasis failure diagnostic, evaluator yang lebih baik, model lebih kuat setelah evaluasi, OCR, auth, atau trace per request. Deployment bisa dipertimbangkan bila tujuan berubah. Semua itu **belum diimplementasikan** dan memerlukan scope/persetujuan baru.
