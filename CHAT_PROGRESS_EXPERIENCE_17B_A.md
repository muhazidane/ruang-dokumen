# Tahap 17B-A — Chat Progress Experience

Tahap selesai: progress frontend ditambahkan tanpa token streaming, endpoint baru atau perubahan backend/RAG. **347 automated tests lulus**, seluruh integrity check lulus. Benchmark terakhir tetap **Full Qwen 35/55** dari 16F-B; tidak dievaluasi ulang.

## UX sebelum dan sesudah

Sebelumnya pesan user sudah muncul segera dan tombol Kirim dikunci selama request. Assistant hanya menampilkan satu titik dengan teks statis “Sedang mencari jawaban...”. Auto-scroll selalu menuju bagian paling bawah, termasuk setelah citation ditambahkan. Error 17A mengembalikan pertanyaan ke input, tetapi belum menyediakan tombol retry.

Sekarang pesan user tetap muncul sebelum response backend; input dikosongkan dan placeholder assistant langsung menampilkan tiga titik. Teks status berubah berdasarkan waktu tunggu. Setelah berhasil, placeholder diganti dengan jawaban final dan sumber existing; awal jawaban terlihat bila user masih mengikuti percakapan terbaru. Setelah gagal, placeholder diganti dengan error aman 17A dan tombol **Coba lagi**. Tidak ada draft intermediate, persentase, polling, atau indikasi tahap pipeline yang tidak diketahui.

## Progress states dan timing

| Waktu request masih pending | Teks |
|---|---|
| Segera / 0–3 detik | Sedang memproses pertanyaan... |
| Mulai 3 detik | Ruang Dokumen sedang mencari informasi dan menyusun jawaban... |
| Mulai 10 detik | Masih memproses. Terima kasih sudah menunggu. |

Hanya ada dua `setTimeout` per attempt. Status terakhir tidak menjanjikan ETA, tidak mengklaim retrieval/verifier/selector telah selesai, dan tidak berubah lagi sampai response diterima. Waktu ini adalah microcopy UX, bukan telemetry atau progress aktual backend.

Response cepat tidak ditahan dengan minimum delay. Semua timer dibersihkan saat sukses/error dan sekali lagi melalui cleanup idempotent di `finally`. Timer lama tidak boleh mengubah request baru. Animasi hanya memakai CSS existing `breathe` dengan stagger kecil pada tiga titik.

## Duplicate submit, input, success dan error lifecycle

`isSending` diperiksa sebelum request baru, termasuk jalur submit, Enter berulang, dan klik retry. Tombol Kirim serta semua tombol retry dikunci selama satu request aktif. Textarea tetap bisa dipakai menulis draf berikutnya, sesuai perilaku sebelumnya; Enter tidak mengirim request kedua selama pending. `aria-busy` pada form mengikuti request.

Success: hentikan timer → hapus placeholder → render final answer dan citation existing → perbarui history terbatas tiga turn → pulihkan tombol/form. Tampilan dan URL citation tetap sama. Perubahan pada `addSources` hanya memindahkan kontrol auto-scroll ke akhir render jawaban, tanpa perubahan isi/schema/link source.

Error: hentikan timer → hapus placeholder → tampilkan pesan aman → pertahankan pesan user → tawarkan retry → pulihkan tombol/form. `503 AI_UNAVAILABLE` tetap menampilkan **“Layanan AI sedang tidak tersedia.”**. Respons dependency non-JSON/legacy, kode error dokumen, dan validasi input tetap ditangani oleh contract 17A. Request gagal tidak ditambahkan ke history. Input dikembalikan ke pertanyaan gagal hanya jika tidak menimpa draf user.

Satu attempt tetap hanya memakai satu `POST /chat`. Tidak ada request progress, health polling, SSE, WebSocket, atau perubahan body API selain history existing yang dikirim sebagai snapshot.

## Retry

Tombol **Coba lagi** mengirim pertanyaan yang sama menggunakan snapshot history request aslinya. Pesan user tidak digandakan; error yang dicoba ulang dihapus, kemudian placeholder baru tampil. Jika gagal lagi, tampil error dan tombol retry baru. Jika berhasil, pasangan user/assistant masuk history satu kali.

Retry lama juga menggunakan history asal bila telah ada turn lain sesudahnya. History snapshot tetap dibatasi oleh batas tiga turn yang sudah ada. Draf pertanyaan baru tidak dikosongkan oleh retry. Double click/Enter/retry saat pending tetap menghasilkan satu request aktif. Tidak ada retry otomatis.

## Auto-scroll

Saat submit/retry eksplisit, conversation diarahkan ke progress terbaru. Listener scroll sederhana menandai apakah user masih dekat bagian bawah (jarak <80 px). Saat final answer/error muncul, scroll menuju awal bubble hanya jika user masih mengikuti pesan terbaru. Jika user menggulir ke pesan lama, perubahan status dan final answer tidak memaksa scroll ke bawah. `finally` tidak lagi melakukan unconditional scroll-bottom.

Perhitungan anchor memakai posisi bubble relatif terhadap container; tidak ada scroll manager atau library baru.

## Accessibility dan responsive

Status memiliki `role="status"`, `aria-live="polite"`, dan `aria-atomic="true"`. Titik dekoratif diberi `aria-hidden="true"`. Tombol retry memakai elemen button native dengan label pertanyaan yang jelas. Focus outline existing tetap berlaku.

Aturan `prefers-reduced-motion: reduce` existing tetap menghentikan seluruh animasi titik. Teks status memakai `min-width: 0` dan `overflow-wrap: anywhere`, sehingga microcopy panjang membungkus pada layar sempit. Warna, typography, layout utama dan frontend pengelolaan dokumen tidak didesain ulang.

Pemeriksaan browser Chrome dilakukan pada viewport **1280×960** dan **375×812** dengan respons `/chat` dimock di browser. Tidak ada overflow horizontal: body width 1280/375 sesuai viewport; container chat masing-masing clientWidth=scrollWidth **1038/350**. Pada mobile dengan reduced-motion, computed animationName adalah `none`. Screenshot desktop/mobile dilihat langsung saat QA; tidak disimpan karena batas filesystem tool browser. Pengujian DOM browser juga mengonfirmasi initial progress, error 503, tombol pulih, retry tidak menggandakan pesan user, dan link citation pada jawaban sukses. Tidak ada request chat QA yang diteruskan ke Ollama.

## Automated tests

| Suite | Hasil |
|---|---:|
| Python unittest discovery, termasuk backend reliability 17A dan regresi RAG | 309 PASS |
| Node frontend history/chat/document tests | 33 PASS |
| Mock transport historis | 5 PASS |
| **Total** | **347 PASS, 0 FAIL** |

Ada **11 test frontend baru** dengan fake clock dan deferred response. Cakupannya memenuhi seluruh skenario yang diminta: pesan user sebelum response; progress pending/teks awal/dua transisi; success/error cleanup; button/input pulih; duplicate submit dan Enter; safe 503; timer dibersihkan dan tidak bocor ke request berikutnya; citation; history; response cepat; retry; draf; scroll; reduced-motion dan wrapping status. Seluruh test dokumen upload/replace/delete existing tetap lulus. Tidak ada sleep wall-clock atau panggilan Ollama dalam test UX.

Jalankan verifikasi lengkap:

```powershell
python diagnostics/check_chat_progress_17b_a.py
```

Command yang dijalankan helper:

```powershell
python -m unittest discover -q
node --test test_frontend_history.cjs test_frontend_documents.cjs
python diagnostics/test_json_transport_candidate.py
```

Receipt: [chat_progress_validation_17b_a.json](diagnostics/chat_progress_validation_17b_a.json). Log: `.qa_chat_progress_17b_a.log`.

## File yang dibuat/diubah dan integrity

- Produksi diubah: `frontend/app.js`, `frontend/style.css`.
- Test diubah: `test_frontend_history.cjs` (fake clock dan UX tests), `test_api.py` (guard hash mengakui rantai delta 17A lalu tepat dua file frontend 17B-A).
- Baru: `diagnostics/check_chat_progress_17b_a.py`, snapshot `diagnostics/chat_progress_preflight_17b_a.json`, delta `diagnostics/chat_progress_delta_17b_a.json`, receipt validation, log test, dan laporan ini.

`api.py` identik byte per byte dengan 17A. Semua foundation file selain dua file frontend sama dengan snapshot sebelum tahap ini, termasuk `rag_chat.py`, model/provider, prompt, generator, verifier, selector, router, rewriter, retrieval, ±2 context expansion, chunking, ingestion, embedding serta dataset/scorer. Test guard memakai exact hash delta; manifest dan guard benchmark produksi lama tidak diubah.

Corpus tetap **10 PDF, 40 halaman, 80 records, 80 embeddings, dimensi 1024**. Database logical fingerprint tetap:

```text
0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683
```

Seluruh PDF hash, kedua backup, artifact benchmark 16B/16C/16D/16E/16F-B, manifest, laporan serta diagnostic yang telah ada sebelum 17B-A identik. Snapshot preflight menyimpan hash artifact lama dan kode frontend sebelum perubahan. Receipt validation memverifikasi data aktif, historical files, protected diagnostics dan bahwa delta runtime sejak 17A hanya dua file frontend. Tidak ada re-index, benchmark baru, atau pengubahan database.

## Pengujian manual dan keterbatasan

Jalankan `python -m uvicorn api:app --reload`, buka `http://127.0.0.1:8000`, lalu kirim pertanyaan. Pesan user dan progress harus langsung muncul. Jika request cukup lama, periksa status 3/10 detik. Coba Enter berulang; hanya satu request `/chat` boleh aktif. Scroll ke pesan lama selama pending dan pastikan response tidak menarik posisi baca. Periksa citation setelah sukses. Ketika Ollama tidak tersedia, periksa pesan 17A dan coba tombol Coba lagi setelah layanan pulih.

Status hanya berdasarkan waktu; tidak mengetahui tahap pipeline atau sisa waktu. Timer browser dapat terlambat saat tab berada di background. Respons instan dapat selesai sebelum placeholder sempat dilukis browser, tanpa delay buatan. Retry mengulangi request penuh; tidak melanjutkan generation yang gagal. Tidak ada pembatalan request, timeout baru, token streaming, memory persistent atau dukungan reload saat pending. Screen reader diuji melalui atribut/DOM, bukan pembacaan dengan pembaca layar fisik. QA layout memakai respons chat sintetis, bukan evaluasi kualitas model.

Tahap berhenti setelah implementasi, regression test dan integrity. Tidak ada implementasi tahap lanjutan.
