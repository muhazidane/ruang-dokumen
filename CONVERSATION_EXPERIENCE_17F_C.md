# Tahap 17F-C — Conversation Experience

Tanggal: 22 Oktober 2026. Target tetap **local portfolio/demo**.

Status: **selesai — 521 automated tests PASS, 0 FAIL** (424 Python, 92 frontend, 5 transport). Baseline 493 tetap lulus, ditambah 28 tes frontend. Tidak ada inference, benchmark, re-index, deployment, atau perubahan backend/RAG/KB aktif.

## 1. Goals dan keputusan UI

User dapat membuat, memilih, mengganti nama, menghapus, dan membuka kembali percakapan setelah reload. Navigasi berupa toolbar kecil dan dropdown native di atas chat, sehingga tidak menambah sidebar baru pada desain 17F-B. Sidebar dokumen tetap terpisah. Tidak ada backend conversation database, account, sync, export, sharing, folder, search, atau model-generated title.

## 2. Conversation storage schema

Modul terpusat `frontend/conversations.js` mengelola satu key localStorage: **`ruang-dokumen.conversations.v1`**.

```json
{
  "version": 1,
  "activeConversationId": "conversation-id",
  "conversations": [{
    "id": "conversation-id",
    "title": "Reimbursement kantor",
    "createdAt": "2026-10-21T16:00:00.000Z",
    "updatedAt": "2026-10-21T16:01:00.000Z",
    "messages": [
      {"id": "question-id", "role": "user", "content": "Bagaimana cara reimbursement?"},
      {
        "id": "answer-id", "role": "assistant", "replyTo": "question-id",
        "content": "Jawaban dari API.",
        "sources": [{"source_file": "Contoh.pdf", "page_number": 1, "chunk_number": 2, "excerpt": "Cuplikan sumber."}]
      }
    ]
  }]
}
```

ID dibuat memakai `crypto.randomUUID()` bila tersedia; fallback memakai waktu, counter, dan random lokal tanpa dependency. ID ini identitas data UI, bukan credential keamanan. `replyTo` menghubungkan jawaban dengan pertanyaan, termasuk saat retry lama berhasil setelah turn lain. Snapshot/restore memakai whitelist, bukan serialisasi objek response/request/config secara utuh.

## 3. Persistence behavior dan migration

Perubahan pesan, judul, active conversation, create/delete disimpan sinkron melalui localStorage. Reload memulihkan percakapan aktif, pesan, dan citation. Tidak ada API/model call untuk switch/rename/delete/restore; page load tetap melakukan GET katalog dokumen existing.

Audit 17F-B: history sebelumnya hanya array di memori halaman. **Tidak ada format persisted lama yang perlu dimigrasikan.** Schema baru memiliki versi eksplisit. JSON rusak, struktur tidak valid, atau versi yang belum dikenal tidak ditimpa otomatis.

Copy normal: “Percakapan tersimpan di browser ini.” Storage berlaku per browser/profile/origin; `localhost` dan `127.0.0.1`, atau port berbeda, mempunyai storage berbeda. Ini penyimpanan browser biasa, tanpa klaim encrypted/private storage.

## 4. Percakapan baru

Action “+ Percakapan baru” membuat dan memilih conversation kosong, mereset composer, lalu menampilkan welcome/suggested prompts. Dokumen, upload selection, dan credential admin di tab tidak direset oleh action ini. Jika active conversation masih kosong, conversation tersebut dipakai lagi; empty conversation lain juga dapat digunakan kembali. Tidak menumpuk entry kosong akibat klik berulang.

## 5. Auto-title

Judul default “Percakapan baru”. Pertanyaan user pertama menjadi judul, dengan whitespace dirapikan dan pemotongan deterministik maksimum 48 karakter termasuk ellipsis. Pertanyaan berikutnya tidak mengganti judul. Rename manual pada conversation kosong juga dipertahankan. Tidak ada LLM request tambahan.

## 6. Switching dan follow-up context

Dropdown native menampilkan judul setiap conversation dan pilihan aktif. Switch merender ulang pesan dan sources dari conversation yang dipilih. Draft composer dan posisi scroll disimpan sementara di memori tab per conversation; pada reload scroll menuju bagian terbaru dan draft tidak dipersist.

History `/chat` berasal **hanya dari conversation aktif**, maksimum 3 turn terjawab/6 message, masing-masing content maksimum 2000 karakter seperti behavior sebelumnya. User question yang belum memiliki jawaban tidak menjadi phantom context. Citation/metadata tidak masuk payload history. Pertanyaan baru tetap field `question` terpisah.

Saat chat pending, new/select/rename/delete conversation disabled dan handler juga memiliki guard. Response tetap diselesaikan pada conversation asal. Tidak menambahkan cancellation model request. Closure retry lama yang sudah lepas dari workspace tidak dapat mengirim ke conversation lain.

## 7. Rename dan delete

Rename menggunakan dialog native dengan input berlabel, trim whitespace, wajib non-empty, maksimum 80 karakter. Invalid input tetap di dialog dengan pesan/focus. Title/content/deskripsi dialog menggunakan `textContent`, sehingga markup/script hanya menjadi teks.

Delete selalu memerlukan confirmation dialog terpisah dari dialog pengelolaan PDF. Fokus awal pada Batal; Batal/Escape tidak menghapus data dan mengembalikan fokus ke pemicu. Setelah active conversation dihapus, pilih conversation lain; jika tidak ada, buat satu empty conversation. Tidak menambahkan “hapus semua” atau undo. Operasi ini hanya mengubah key conversation, tidak memanggil endpoint dokumen.

## 8. Citation persistence

Metadata yang disimpan hanya `source_file`, `page_number`, `chunk_number`, dan `excerpt`. Raw evidence ID, vectors, full context, model response metadata, diagnostics/request trace, serta source URL arbitrary tidak disimpan.

Render ulang memakai fungsi source existing: filename aman di-encode, link `/documents/file/<filename>#page=<n>`, tab baru dengan `noopener noreferrer`. URL dibangun kembali dari metadata. Overview metadata tanpa excerpt/chunk tetap ditampilkan tanpa link factual palsu; not-found dengan `sources: []` tetap tanpa sources/link.

Tidak menyalin/caching PDF. Link conversation lama mengikuti lifecycle PDF existing: replace membuka versi aktif terbaru; deleted PDF dapat menghasilkan404. Conversation bukan snapshot/version archive dokumen.

## 9. Retry, transient error, dan reload pending

Pesan user disimpan saat submit. Permanent assistant answer, termasuk not-found, disimpan sesudah API sukses. Loading, timer, retry closure, safe transient error bubble, dan request trace **tidak dipersist**.

Retry 17B-A tetap memakai question/history snapshot asli, user message/ID yang sama, dan menambahkan satu jawaban saat sukses. Tidak membuat duplicate conversation/user message. SERVICE_BUSY, AI_UNAVAILABLE, network/validation error tetap memakai safe UX dan mengembalikan controls; error assistant tidak masuk model history atau storage.

Jika switch/reload terjadi setelah error, bubble error/retry sementara hilang; pertanyaan user yang belum terjawab tetap ada. Reload saat pending juga menampilkan pertanyaan tanpa phantom loading, dengan controls siap dipakai. User dapat mengirim ulang; tidak ada auto-resume/retry request. Reload tidak menjamin pekerjaan backend yang sudah berjalan dibatalkan, sesuai integrasi existing.

## 10. Storage limits dan pruning

| Batas | Nilai / aturan |
|---|---|
|Conversation|20|
|Pesan per conversation|40; dapat berkurang2 sekaligus saat satu whole turn dipangkas|
|Judul manual / otomatis|80 /48 karakter|
|User / assistant stored content|4000 /24000 karakter|
|Sources per jawaban|20|
|Filename / excerpt stored|255 /2000karakter; excerpt backend normal 350 tetap utuh|
|Serialized payload|Maksimum 1.500.000 code units JSON, sekitar 3 MB payload UTF-16; bukan jaminan quota browser|
|History ke backend|3 turn terjawab, 2000 karakter per message; unchanged|

Pada limit conversation/payload, hapus conversation **non-active** dengan `updatedAt` paling lama, tie-break ID. Saat membuat chat baru, conversation yang baru ditinggalkan juga dilindungi selama operasi tersebut. Active conversation tidak dihapus oleh pruning. Message pruning membuang pesan tertua beserta jawaban terkait agar pasangan history tetap valid.

Status ringan memberitahukan pruning. Jika active data sendiri tidak muat, gunakan fallback memori, bukan menghapus active conversation. Batas frontend ini tidak mengubah generation budgets, prompt, excerpt backend, atau scorer. Jawaban lebih dari 24000 karakter tetap dirender utuh pada respons awal, tetapi versi tersimpan dibatasi; current answer budgets tetap 384/768/1024.

## 11. Corruption/quota fallback

Storage getter/read/write/JSON/schema errors ditangkap. Chat/new/rename/switch tetap dapat bekerja di memori tab. Warning kecil menjelaskan bahwa perubahan hanya tersimpan selama tab terbuka.

Untuk JSON rusak/future schema, value lama dipertahankan agar tidak kehilangan data tanpa alasan. Untuk quota/write failure, snapshot terakhir yang berhasil disimpan tetap ada; perubahan berikutnya hanya memori pada tab tersebut. Tidak melakukan retry storage berulang pada setiap request dan tidak menyentuh key aplikasi lain.

Data lama dapat diperiksa/diperbaiki melalui developer tools. Bila ingin reset data rusak, hapus **hanya key conversation tersebut**, bukan seluruh localStorage. Reset/migration UI tambahan tidak dibuat pada tahap ini.

## 12. Admin token isolation

`frontend/documents.js` tetap **identik byte demi byte**. Token admin tetap hanya closure memori tab dan input password existing, bukan bagian conversation store. Store tidak membaca form admin, header admin, environment, diagnostics, PDF, atau embeddings.

Integration test menjalankan app + documents scripts bersama: apply token fixture, chat, new/switch, persistence, forget, reload. Token tidak ditemukan pada storage/title/rendered chat/history/request chat. Browser juga mengonfirmasi token bertahan saat switch tetapi hilang sesudah reload. Configured secret scan final menghasilkan 0 matches di source/artifact.

## 13. Mobile behavior

Pada 375×812, select menempati baris penuh; New/Ganti nama/Hapus berada di baris berikutnya. Dokumen tetap native disclosure existing, bukan sidebar tambahan. Panel dokumen mobile dibatasi 30dvh agar conversation navigation dan composer tetap muat; tablet mempertahankan 45dvh.

Browser mengukur mobile: page width 375, height 812, composer bottom 722px. Saat panel dokumen terbuka: panel 243.6px dan area baca chat 126px, composer tetap dalam viewport. Rename/delete dialog lebar 337.2px pada layar 375px dan dapat membungkus judul panjang. Panel admin dapat dicapai dengan scroll.

## 14. Accessibility

Navigation berlabel “Kelola percakapan”; select memiliki label “Percakapan aktif” dan native selected option. New/rename/delete adalah keyboard-accessible buttons dengan nama jelas. Rename input memiliki label/error association, validation message dan `aria-invalid`. Dialog memiliki accessible title/description; fokus rename ke input, delete ke Batal, dan Escape mengembalikan fokus.

Status persistence `role=status`, `aria-live=polite`; tidak menggunakan warna saja. Focus-visible dan reduced-motion 17F-B dipertahankan. Teks tetap aman melalui `textContent`, tidak menggunakan `innerHTML` untuk title/message. Tidak mengklaim audit screen-reader menyeluruh.

## 15. Automated tests

| Suite | Sebelum | Sesudah | Fail |
|---|---:|---:|---:|
|Python unittest|424|424|0|
|Frontend Node|64|92|0|
|Historical mock transport|5|5|0|
|Total|493|521|0|

28 tes baru mencakup: first load/empty reuse, auto-title, new-chat reset, switch tanpa API, history isolation/follow-up, reload/citation/history cap, rename trim/max/injection, confirmation/Escape/fallback delete, navigation lock, pending reload, busy/unavailable recovery, retry persistence/detached retry, corrupt/future/invalid schema, quota/read disabled, key isolation, whitelist metadata, admin integration, deterministic pruning/protected active, message/size limits, draft/scroll, accessibility/responsive semantics, serta overview/not-found restore.

Seluruh tes lama tetap dijalankan. Satu nama tes lama diperjelas: browser dengan storage baru mulai kosong; reload dengan storage yang sama sekarang diuji terpisah dan memang memulihkan history. Assertions history cap, retry, progress 0/3/10, scrolling, safe errors, document lifecycle, dan token privacy tetap hijau.

```powershell
python diagnostics/run_conversation_17f_c_tests.py
python diagnostics/check_conversation_17f_c.py
```

Runner merekam receipt tepat 4 asset frontend yang diotorisasi dan menjalankan semua suite offline. Exit code 0 dan log tersedia di `diagnostics/conversation_17f_c_test_runs.json`, `conversation_17f_c_regression.log`, `conversation_17f_c_frontend.log`, `conversation_17f_c_transport.log`.

## 16. Browser QA

Dedicated fixture server `http://127.0.0.1:8892`, Chrome isolated context, tanpa import runtime API/RAG/model dan tanpa active KB writes. Jawaban fixture sintetis digunakan untuk menguji UI/transport history, **bukan quality evaluation**. Tidak ada live inference.

| Pemeriksaan | Hasil |
|---|---|
|Desktop first chat, follow-up, second chat|A mengirim pasangan history sendiri; B mulai `history: []`|
|Switch A/B|Pesan dan citation kembali; jumlah POST/chat tidak bertambah hanya karena switch|
|Rename kosong/HTML/trim|Kosong ditolak; script tampil sebagai teks, tidak dieksekusi; trim benar|
|Delete cancel/confirm|Dialog muncul sebelum mutation; cancel menjaga data/focus; confirm memilih fallback|
|Reload|Active ID/title, 4 pesan dan 2 citation A kembali tanpa loading|
|Mobile navigation + chat|Usable 375×812, no horizontal overflow|
|Mobile delete dialog/Escape|Muat, Batal mendapat fokus, Escape menutup|
|Pending lock +503/retry|Conversation tidak berpindah; loading pulih; retry tidak menggandakan user|
|Document/admin isolation|Panel tetap bekerja; admin token fixture tidak masuk chat/storage; reload melupakan token|
|Malformed localStorage|Warning tampil; value lama tidak ditimpa; jawaban tetap dapat ditampilkan|
|Quota mock|Warning tampil; snapshot lama utuh; jawaban/controls tetap berfungsi|
|Reload saat pending|Tidak memulihkan loading; user question tetap ada; controls siap|

Responsive measurements: 1280×720,1366×768,1440×900,1280×960,768×1024,900×900,375×812; seluruh lebar halaman tidak melebihi viewport. Screenshot utama menggunakan DPR 1. Console pada final clean reload tidak menunjukkan JavaScript/CSP error; HTTP error sengaja dimock pada skenario failure.

Evidence: `diagnostics/conversation_17f_c_browser.json`, [desktop empty](diagnostics/17f_c_empty_desktop.png), [desktop restored citations](diagnostics/17f_c_restored_citations_desktop.png), [mobile conversation](diagnostics/17f_c_conversation_mobile.png), [mobile delete](diagnostics/17f_c_delete_dialog_mobile.png), [mobile corrupt storage](diagnostics/17f_c_corrupt_storage_mobile.png). Dimensi PNG diverifikasi dari file. Browser restart proses penuh/perangkat fisik belum diuji; reload dan storage restore sudah diuji.

Manual review aplikasi lokal existing:

```powershell
python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Buka `http://127.0.0.1:8000`. Buat chat A, kirim pertanyaan, buat B dengan topik lain, lalu kembali ke A dan kirim follow-up. Rename, reload, cek citation, kemudian uji delete/Batal/konfirmasi dan resize mobile. **Mengirim chat pada server aplikasi nyata menjalankan model lokal**; tahap QA ini hanya memakai fixture, bukan server KB aktif. Jangan melakukan upload/replace/delete dokumen untuk sekadar menguji conversation.

## 17. Files changed

- Baru `frontend/conversations.js`: schema/storage/validation/pruning/history whitelist.
- `frontend/app.js`: integrasi store, toolbar, restore, dialog rename/delete, lock saat pending, persist user/success, retry association.
- `frontend/index.html`: script store sebelum app, toolbar/dropdown/dialog berlabel, copy context footer.
- `frontend/style.css`: toolbar/dialog controls, responsive navigation, mobile document panel 30dvh.
- `test_frontend_history.cjs`: harness storage + app/doc integration dan28 tes baru. `test_frontend_documents.cjs` tidak diubah.
- `test_api.py`, `test_twohop_expansion.py`: hanya menambahkan receipt 17F-C pada chain hash guards, termasuk module baru dengan `before: null`. Historical manifests/datasets/scorers tetap.
- Diagnostic helpers baru: `conversation_qa_server_17f_c.py`, `run_conversation_17f_c_tests.py`, `check_conversation_17f_c.py`.
- Report ini, preflight/delta/test/browser/integrity receipts, logs, dan 5 screenshot 17F-C.

Tidak ada backend production Python, requirements, document API, atau document ingestion yang diubah. Tidak menambahkan package/framework.

## 18. Backend/RAG dan data integrity

Preflight merekam 343 existing files. Hanya 6 existing files berubah: 3 frontend dan 3 test/provenance files. Seluruh existing files lain identik SHA256, termasuk `documents.js`, backend/model/prompts/budgets, ingestion, dataset/scorer/benchmark artifacts, `.env`, dan seluruh file PDF/Chroma. Module baru hanya frontend store.

Active PDF/Chroma file tree dan byte identik sebelum/sesudah. Logical validation membuka **salinan temporary** saja; SDK tidak membuka active Chroma. PDF salinan dan existing chunking dicocokkan ke ID/text/metadata/vector, tanpa embedding ulang.

| Invariant | Hasil |
|---|---|
|PDF / pages|10 /40|
|Records / embeddings / unique IDs|80 /80 /80|
|Dimensions|1024|
|Logical fingerprint|`0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`|
|Basic TopK / same-page expansion|3 /±2, unchanged|
|Generation / embedding model|qwen3:4b-instruct /qwen3-embedding:0.6b, unchanged|
|Answer / auxiliary budgets|384/768/1024 dan 256/192/256, unchanged|
|Inference / benchmark / re-index / deployment|Tidak dilakukan|

Evidence final: `diagnostics/conversation_17f_c_validation.json`, preflight `conversation_17f_c_before.json`, authorized frontend receipt `conversation_delta_17f_c.json`. Tidak ada backend semantics compatibility patch yang diperlukan.

## 19. Known limitations

- Satu browser/profile/origin; tidak ada account isolation, cloud sync, encryption, atau multi-device history. Orang lain yang memakai profile/origin yang sama dapat melihat riwayat.
- Tidak ada live synchronization antar-tab. Jika beberapa tab mengubah history bersamaan, penulisan terakhir dapat menggantikan snapshot tab lain. Gunakan satu tab aktif untuk demo.
- Browser data clear/private mode/quota policy dapat menghilangkan atau membatasi persistence. Full browser-process restart belum dijalankan dalam QA ini.
- Draft/scroll/temporary errors/retry UI tidak dipersist. Pertanyaan belum terjawab dapat tetap terlihat setelah reload; tidak dikirim otomatis dan tidak masuk follow-up history.
- Pesan lama/conversation non-active dapat dipangkas sesuai batas terdokumentasi. Fallback memori tidak menjanjikan perubahan survive reload.
- Citation dapat menunjuk PDF yang kemudian diganti/dihapus; tidak ada PDF versioning/cache.
- Cancel backend generation, export, rename via LLM, clear-all, dan diagnostics frontend tidak dibuat.
- Browser QA Chromium emulation, bukan audit Safari/Firefox, physical keyboard/virtual keyboard, atau screen-reader menyeluruh. Tidak ada klaim quality improvement RAG.

## 20. Recommendation for 17F-D dan stop

Review UX conversation dan screenshot terlebih dahulu. Tahap 17F-D dapat membahas panel explainability/diagnostics dengan pembatasan data sensitif dan reuse diagnostic endpoints 17F-A, **hanya setelah persetujuan**. Tahap ini berhenti setelah implementation, regression, browser QA, documentation, dan integrity check. Tidak mulai diagnostics frontend atau deployment.
