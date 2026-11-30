# Tahap 17F-B — Frontend Portfolio Polish

Status: **selesai**, local portfolio/demo. **493 automated tests PASS, 0 FAIL**: 424 Python, 64 frontend, 5 transport. Baseline 485 tetap lulus; tambahan 8 tes frontend. Browser QA menggunakan fixture HTTP lokal, tanpa inference. Backend dan active knowledge base tetap identik.

## 1. Design goals

Identitas Ruang Dokumen adalah chatbot dokumen lokal berbasis Qwen. Fokus pada percakapan yang mudah dibaca dan sumber yang mudah ditelusuri. Warna kertas hangat, hijau hutan, serta heading serif mempertahankan karakter aplikasi. Tidak menambah framework, CDN, font download, streaming, atau fitur backend.

## 2. Design decisions dan before/after

Sebelumnya panel upload, admin, dan katalog berada di atas percakapan. Konten administratif memakan ruang vertikal sebelum user sampai ke chat. Sekarang desktop menggunakan sidebar dokumen 290px dan workspace chat yang lebih dominan. Tablet/mobile menggunakan disclosure dokumen native yang tertutup pada awal tampilan.

Header berisi nama, subtitle “Chat dengan dokumen lokal”, dan label netral “Qwen · Local”. Dot abu-abu menunjukkan identitas teknologi, **bukan readiness/online indicator**. Tidak ada claim privasi/production readiness, polling status baru, atau diagnostics panel.

## 3. Layout structure

- Header aplikasi → workspace dua kolom → footer singkat.
- Sidebar: referensi dokumen, katalog dan jumlah aktual dari `/documents`, disclosure akses admin, lalu upload.
- Chat: heading ringan, area percakapan yang dapat digulir, composer, dan petunjuk keyboard.
- Sidebar mempunyai scroll sendiri saat admin dibuka atau layar pendek; katalog dibatasi tingginya. Composer tetap berada di bawah workspace chat.

Browser QA menemukan label tersembunyi yang dapat memperpanjang overflow halaman. Posisi label diperjelas tanpa menghilangkan accessible name. Sesudah koreksi, tinggi halaman sama dengan viewport pada seluruh tujuh ukuran audit.

## 4. Chat visual hierarchy

Pesan user berada di kanan dengan bubble hijau pucat yang ringkas. Jawaban assistant memakai bidang baca terbuka dengan label kecil, tanpa badge “BERHASIL” atau alert box untuk jawaban normal. Lebar pesan maksimum 720px dan teks maksimum 68ch. Line-height jawaban 1.85; semua teks membungkus dengan aman.

## 5. Empty state

Judul “Dokumen Anda, jawaban yang jelas.” diikuti penjelasan singkat dan empat suggested prompts: cuti, reimbursement, remote work, serta perbandingan reimbursement/corporate card. Klik mengisi dan memfokuskan composer; user tetap memilih kapan mengirim. Tidak ada jawaban hardcoded dalam frontend produksi.

## 6. Long-answer behavior

Jawaban tetap dirender memakai `textContent`, `white-space: pre-wrap`, dan `overflow-wrap: anywhere`. Paragraf kosong, nomor/bullet literal, serta teks mirip kode tetap utuh dan tidak dieksekusi sebagai HTML. Fixture panjang 1.338 karakter diuji di browser mobile; tes otomatis juga memeriksa teks yang lebih panjang beserta markup literal.

Scroll 17B-A dipertahankan: ketika user mengikuti percakapan, completion menampilkan awal jawaban; ketika membaca pesan lama, completion tidak memaksa scroll. Sumber berada setelah seluruh jawaban dan dapat dicapai dengan scroll.

## 7. Citation design

Bagian “Sumber dokumen” dipisahkan garis halus. Setiap sumber memiliki filename, halaman, nomor chunk sekunder, excerpt, dan link “Buka sumber”. Evidence/chunk ID mentah tidak menjadi heading user-facing.

URL tetap dibangun oleh fungsi existing dengan filename ter-encode dan `#page=<n>`, `target="_blank"`, serta `rel="noopener noreferrer"`. Validasi metadata/link tidak berubah. Overview metadata lama tetap ditampilkan; tidak dipaksakan menjadi factual evidence. `sources: []` tidak menghasilkan section/link.

Browser memeriksa URL dan mengklik link fixture; endpoint mock membalas HTTP200 `application/pdf`. Tampilan native PDF viewer/tab baru **tidak diverifikasi secara visual** oleh harness ini. Endpoint PDF produksi, validasi filename, traversal, replace/delete, dan content type tetap dicakup regression backend existing.

## 8. Loading, answer status, dan error UX

Progress tetap generic sesuai 17B-A:

| Waktu | Status |
|---|---|
| Awal | Sedang memproses pertanyaan... |
| Sekitar 3 detik | Ruang Dokumen sedang mencari informasi dan menyusun jawaban... |
| Sekitar 10 detik | Masih memproses. Terima kasih sudah menunggu. |

Tidak ada fake pipeline stages, minimum waiting delay, atau token streaming. Timer dan indikator dibersihkan pada success/error. Jawaban not-found exact memakai warna teks tenang, tanpa sumber tambahan.

Error tetap memakai pesan aman dan tombol retry. Browser fixture menguji 503 `SERVICE_BUSY`, 503 `AI_UNAVAILABLE`, 422, 429, dan 413. Semua mengembalikan controls ke keadaan usable, tidak membocorkan pesan internal fixture, dan menghapus loading. Retry memakai question/history snapshot yang sama tanpa duplicate user message. Request ID tidak ditambahkan ke UI; kontrak logging backend tetap.

## 9. Composer

Textarea mendukung multiline dan autoresize sampai 144px. Enter mengirim; Shift+Enter membuat baris baru; IME tidak memicu submit. Batas native `maxlength=4000` dilengkapi guard JavaScript sebelum request/loading/message jika input programatik melewati batas. Tidak menambahkan counter permanen. Placeholder dipendekkan agar muat pada 375px dan diberi warna dengan kontras lebih kuat.

Send button memiliki disabled state selama pending. User tetap dapat menulis draf baru selama request, sesuai behavior lama. Retry tidak menimpa draf berbeda. History tetap hanya memori halaman, maksimum 3 turn/6 message dengan batas konten existing.

## 10. Document panel dan upload

Katalog terbuka di desktop dan menampilkan jumlah/nama dokumen serta metadata ringan halaman berteks. Tidak menonjolkan jumlah embedding/dimensi. Filename panjang membungkus; Ganti/Hapus berupa tombol kecil dengan penekanan ringan. Katalog dan sidebar dapat digulir; katalog dapat dilipat untuk memberi ruang pada admin/upload.

Upload tetap satu PDF: selected filename lengkap, ukuran, limit backend, validasi, status processing, duplicate dialog, dan konfirmasi replace. Native picker tetap digunakan. Catalog refresh dan semua request mutation tidak berubah. Chat tetap dapat digunakan saat document operation berjalan.

## 11. Admin section

Disclosure “Akses admin dokumen” tertutup secara default. Copy menjelaskan bahwa ini akses perubahan dokumen, bukan login user. Input tetap password tanpa field `name`; submit menghapus nilai input. Credential hanya memori tab, hanya masuk header mutation; tidak masuk chat/history/storage/URL/visible text. Lupakan token dan 403 tetap menghapus credential serta memulihkan controls/focus. Browser menggunakan token fixture, bukan credential konfigurasi.

## 12. Responsive behavior

Breakpoint 960px mengubah sidebar menjadi disclosure dokumen di atas chat. Mobile ≤600px memakai satu kolom suggested prompts, composer ringkas, dan metadata citation bertumpuk. Panel dokumen terbuka dibatasi 45dvh dan dapat digulir. Perubahan breakpoint mengatur open/closed sesuai layout; toggle manual tetap bertahan selama tidak melintasi breakpoint. Tidak membuat drawer/framework baru.

Hasil pengukuran browser sesudah perbaikan overflow, termasuk saat disclosure admin terbuka pada desktop:

| Viewport CSS, DPR1 | Lebar dokumen | Tinggi halaman | Bawah composer | Hasil |
|---|---:|---:|---:|---|
|1280×720|1280|720|631px|PASS|
|1366×768|1366|768|679px|PASS|
|1440×900|1440|900|805px|PASS|
|1280×960|1280|960|865px|PASS|
|768×1024|768|1024|933px|PASS|
|900×900|900|900|809px|PASS|
|375×812|375|812|722px|PASS|

Tidak ada horizontal overflow. Mobile dengan panel terbuka juga tetap 375px/812px; panel 365.4px tinggi dan composer tetap terjangkau. Admin di dalam panel dapat dicapai dengan scroll. Textarea tiga baris terukur 92px dan tidak mendorong composer keluar viewport.

## 13. Accessibility

Bahasa dokumen `id`, semantic main/aside/section, skip link ke pertanyaan, label textarea/file/password, button names, `role=log`, status live, dan input error alert dipertahankan/diperjelas. Dialog native tetap memiliki judul/deskripsi terhubung. Fokus awal pada Batal; Escape menutup dan fokus kembali ke pemicu. Source link menyebut filename/halaman serta tab baru.

Focus-visible diberi outline; composer memiliki focus-within. Status/error selalu memiliki teks, bukan warna saja. Perhitungan kontras untuk pasangan utama: body 12.33:1, muted di sidebar 4.69:1, source excerpt 5.94:1, tombol utama 9.70:1, teks error 6.80:1. Ini pemeriksaan pasangan warna, **bukan sertifikasi aksesibilitas menyeluruh**. Screen reader, high zoom, dan keyboard virtual perangkat fisik belum diuji.

## 14. Motion dan organisasi CSS

CSS memakai variables untuk palette, surface, typography, border, dan radius, dengan bagian layout/message/document/responsive yang terkelompok. Tidak ada CSS framework. Animasi hanya tiga dot progress dan hover ringan; `prefers-reduced-motion` mematikan animasi/transisi. Browser mengonfirmasi computed animation `none` saat preferensi reduce aktif.

## 15. Files changed

Production frontend:

- `frontend/index.html`: hierarchy/sidebar, identity, empty state, semantic labels, placeholder.
- `frontend/style.css`: visual system, responsive grid/disclosures, messages/sources/dialog/composer, scrolling, focus/reduced motion.
- `frontend/app.js`: guard 4000 karakter dan class visual not-found; logika history/progress/retry/citation existing dipertahankan.
- `frontend/documents.js`: sinkronisasi disclosure dengan breakpoint; logika upload/replace/delete/admin tidak berubah.

Tests/provenance:

- `test_frontend_history.cjs`: 6 tes baru untuk empty/suggestions, limit, long answer, not-found, keyboard, dan struktur/privacy UI.
- `test_frontend_documents.cjs`: 2 tes baru untuk mobile toggle/breakpoint dan desktop/admin semantics.
- `test_api.py`, `test_twohop_expansion.py`: hanya menambahkan receipt frontend 17F-B pada historical hash guards. Assertions lama tetap; manifest/dataset/scorer historis tidak diedit.
- `diagnostics/frontend_polish_delta_17f_b.json`: hash sebelum/sesudah tepat 4 asset frontend.
- Diagnostic helpers baru: `frontend_qa_server_17f_b.py`, `run_frontend_polish_17f_b_tests.py`, `check_frontend_polish_17f_b.py`.
- Report ini, preflight/validation/browser/test-run receipts, log, serta screenshot QA di `diagnostics/`.

**Tidak ada backend production Python, API semantics, dependencies/requirements, model, prompt, atau database yang diubah.**

## 16. Automated tests

| Suite | Baseline | Sesudah | Fail |
|---|---:|---:|---:|
|Python unittest discover|424|424|0|
|Node frontend|56|64|0|
|Historical mock transport|5|5|0|
|Total|485|493|0|

Coverage lama tetap: history, citation/PDF validation, progress timers, scroll, duplicate request protection, retry snapshot, busy/unavailable cleanup, 429/413/422, upload/multipart, duplicate cancel, replace/delete confirmation, admin enter/forget/403/privacy, refresh, dan filename aman. Tambahan 8 tes frontend dijelaskan di atas.

Perintah reproduksi offline:

```powershell
python diagnostics/run_frontend_polish_17f_b_tests.py
python diagnostics/check_frontend_polish_17f_b.py
```

Runner pertama merekam ulang receipt untuk empat asset yang disetujui lalu menjalankan seluruh suite. Checker kedua memverifikasi hash protected files dan logical state dari salinan temporary. Log lengkap: `frontend_polish_17f_b_regression.log`, `frontend_polish_17f_b_frontend.log`, `frontend_polish_17f_b_transport.log`. Semua exit code 0 tercatat di `frontend_polish_17f_b_test_runs.json`.

## 17. Browser QA dan screenshot

Chrome terisolasi memakai `http://127.0.0.1:8891`, dedicated stdlib fixture server yang menyajikan frontend asli. Tidak mengimpor API/RAG, tidak membuka active Chroma, tidak memanggil Ollama, dan tidak menyimpan PDF. Jawaban, operasi mutation, serta PDF kosong di route fixture adalah **data QA sintetis**, bukan hasil inference/ingestion. Server/page QA dihentikan setelah pemeriksaan.

| Alur | Hasil |
|---|---|
|Empty + suggested prompt + Enter|Prompt mengisi/fokus; request hanya saat dikirim|
|User/loading0/3/10s/success|Pesan segera, status generic berubah, controls pulih|
|Long answer + citation mobile|Paragraf/daftar utuh, scroll dan link terjangkau|
|503busy/AI unavailable,422,429,413|Pesan aman berbeda; tidak stuck; retry tersedia|
|Retry|Payload sama, jumlah pesan user tidak bertambah, citation kembali|
|Not-found tanpa source|State tenang, tidak ada link|
|PDF link|Klik diinisiasi, URL/fragment/rel benar; mock PDF HTTP200|
|Upload selection + mock success|Nama/ukuran/ready, selection reset, GET katalog ulang|
|Duplicate cancel/confirm|Escape/batal mempertahankan pilihan; confirm menggunakan PUT|
|Replace/delete dialogs|Konfirmasi eksplisit; status dan refresh sesuai; cancel mengembalikan fokus|
|Admin apply/forget/403|Input kosong setelah apply,403 melupakan token, controls/focus pulih|
|Long filename + mobile panel|Membungkus, tidak overflow; panel dapat digulir|
|Reduced motion + multiline|Animasi none; tiga baris92px; composer usable|

Console tidak menunjukkan uncaught JavaScript/CSP error; log resource403/409/503 muncul sesuai skenario HTTP error yang sengaja dimock. Rincian pengukuran dan request **tanpa credential**: `diagnostics/frontend_polish_17f_b_browser.json`.

Screenshot portfolio utama, PNG1280×960/DPR1:

1. [Empty/landing](diagnostics/17f_b_empty_desktop.png)
2. [Answered question + citation](diagnostics/17f_b_answer_citation_desktop.png)
3. [Document management](diagnostics/17f_b_document_management_desktop.png)

Bukti tambahan: [desktop1280×720](diagnostics/17f_b_empty_desktop_1280x720.png), [progress1280×960](diagnostics/17f_b_progress_desktop.png), [tablet768×1024](diagnostics/17f_b_empty_tablet.png), [mobile answer](diagnostics/17f_b_answer_citation_mobile.png), [mobile long answer](diagnostics/17f_b_long_answer_mobile.png), [mobile duplicate dialog](diagnostics/17f_b_duplicate_dialog_mobile.png), [mobile AI unavailable](diagnostics/17f_b_ai_unavailable_mobile.png). Semua mobile375×812/DPR1. Dimensi PNG diverifikasi dari header file.

[Before](diagnostics/17f_b_before_desktop.png) berukuran1600×915, CSSviewport1280×732/DPR1.25. Bukti ini dipakai untuk penjelasan hierarchy sebelum/sesudah, bukan pixel comparison atau perbandingan luas dengan viewport identik.

## 18. Known limitations

- Tidak ada live-model/manual ingestion pada KB aktif; tidak mengklaim peningkatan kualitas jawaban atau latency.
- Browser mutation fixture mengembalikan hasil dan memicu refresh, tetapi katalog fixture tetap10item. Real mutation/rollback dan katalog berubah diverifikasi oleh regression isolated temporary storage existing.
- Native PDF viewer/page navigation dan popup behavior dapat berbeda antarbrowser; visual PDF viewer asli belum diuji pada tahap ini.
- Browser QA berbasis Chromium/emulasi; belum Safari/Firefox, perangkat fisik, keyboard virtual, high zoom, atau screen-reader audit menyeluruh.
- Markdown tabel/code tidak diparse; numbered/bullet content berupa teks aman. Tidak menambahkan renderer yang berisiko XSS.
- Layar pendek/mobile empty state mungkin perlu inner scroll untuk seluruh suggested prompts. Katalog dan sidebar memakai scroll terpisah; admin/upload dapat dicapai melalui scroll/disclosure.
- Readiness tidak ditampilkan; label teknologi tidak menyatakan layanan hidup. Tidak ada frontend diagnostics, request-ID badge, persistent history, conversation manager, atau streaming baru.

## 19. Evidence RAG/backend unchanged dan integrity

Preflight `diagnostics/frontend_polish_17f_b_before.json` merekam 320 existing files. Sesudah pekerjaan, hanya 8 existing files berubah: 4 frontend, 2 tes frontend, 2 provenance guards. Seluruh existing file lainnya identik SHA256, termasuk backend/runtime, ingestion, router/rewriter, context, generation budgets, verifier, selector, prompts/model configuration, requirements, `.env`, dataset/scorer/benchmark artifacts dan PDF/Chroma.

Active PDF/Chroma **file tree dan seluruh byte** identik. Logical validation hanya membuka salinan temporary, mengekstrak PDF salinan dan membandingkan ID/text/metadata/embedding ke existing chunking. Tidak re-index, tidak membuka SDK pada DB aktif.

| Invariant | Hasil |
|---|---|
|PDF aktif|10|
|Halaman|40|
|Records / embeddings / unique IDs|80 /80 /80|
|Dimensi|1024|
|Logical fingerprint|`0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`|
|Context expansion / basic TopK|±2 /3, unchanged|
|Answer budget / auxiliary budgets|384/768/1024 dan256/192/256, unchanged|
|Generation / embedding|qwen3:4b-instruct /qwen3-embedding:0.6b, unchanged|
|Configured secret scan|0matches; token tidak disimpan persistent|

Receipt final: `diagnostics/frontend_polish_17f_b_validation.json`. Tidak ada inference, quality benchmark, re-index, active KB mutation, dependency install, atau deployment.

## 20. Recommended next step dan stop

Tahap 17F-B berhenti di sini. Langkah berikutnya adalah review tampilan dan pilihan screenshot untuk portfolio. Conversation management maupun frontend diagnostics/demo panel memerlukan instruksi tahap berikutnya; tidak diimplementasikan otomatis.

Untuk meninjau aplikasi lokal melalui server existing:

```powershell
python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Buka `http://127.0.0.1:8000`. Review empty state, resize layar, pilih PDF untuk melihat selection tanpa submit, buka disclosure admin, dan cek citation pada jawaban existing. Mengirim pertanyaan baru memanggil model lokal; upload/replace/delete nyata mengubah KB, sehingga tidak dilakukan sebagai bagian QA frozen tahap ini.
