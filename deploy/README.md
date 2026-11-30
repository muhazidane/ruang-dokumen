# Native Linux packaging — template, belum deployment

Satu server, Python **3.11**, native Ollama, **satu worker Uvicorn**, Caddy satu edge, embedded Chroma. Tidak ada Docker, Redis, frontend build atau cloud dependency baru. Jangan menjalankan instruksi server berikut pada workspace Windows sebagai deployment otomatis.

## Konfigurasi dan filesystem

Code: `/opt/ruang-dokumen/app`, venv: `/opt/ruang-dokumen/venv`. Persistent PDFs: `/var/lib/ruang-dokumen/documents`, index: `/var/lib/ruang-dokumen/chroma`. Environment: `/etc/ruang-dokumen/environment`. Semua path contoh server harus disiapkan operator pada tahap deployment terotorisasi.

`DOCUMENTS_DIR`, `CHROMA_DIR`, `OLLAMA_BASE_URL`, `MAX_CONCURRENT_CHATS` dibaca sebelum import. Default development tetap `documents/`, `chroma_data/` di sebelah source, `http://localhost:11434`, dan 1 chat. Relative path override selalu relatif project root, bukan CWD. Tidak otomatis membuat direktori DB: mount/path salah harus gagal startup, bukan membuat KB kosong. Kedua direktori harus terpisah/tidak nested, tersedia dan writable. Startup melakukan write/delete probe kecil; tidak membuka Chroma/memuat model. Readiness memeriksa akses storage dan membuka existing collection.

Copy pasangan dataset ke storage server secara offline, jangan reindex. Dedicated user `ruang-dokumen` memiliki read/write data dan read-only code/frontend/venv. Jika memakai path selain template, ubah **environment dan `ReadWritePaths` systemd** agar cocok. Folder staging upload berada pada filesystem PDF yang sama; OS tmp juga harus writable. Jangan menyalin venv Windows atau memberi app akses root/home pribadi.

Salin `environment.example` sebagai konfigurasi server, bukan `.env` lokal. Isi **actual HTTPS origin** pada `ALLOWED_ORIGINS`; nilai kosong sengaja tidak mengizinkan browser POST sampai diisi. `DOCUMENT_ADMIN_TOKEN` kosong berarti mutation dinonaktifkan (403); jika admin aktif, isi secret kuat melalui editor/secret process yang aman. Batasi permission file environment (misalnya root-only 0600 dibaca systemd). Jangan tempel token ke command line, frontend, URL atau log. App tidak otomatis memuat `.env`; development dapat menggunakan `--env-file .env`, sedangkan unit systemd memakai `EnvironmentFile`.

Model tetap **`qwen3:4b-instruct` dan `qwen3-embedding:0.6b`**, tidak configurable pada tahap ini agar freeze terjaga. Bawa exact manifest/template/params/blob lokal; tag instruct mungkin model lokal khusus. Jangan menggantinya dengan tag lain. `OLLAMA_BASE_URL` harus origin http/https tanpa auth/path/query; URL bind wildcard ditolak. Untuk same-host server contoh memakai 127.0.0.1:11434. Environment daemon Ollama terpisah dari app; **jangan listen 0.0.0.0**. Verifikasi model store dan service owner Linux secara eksplisit. Tidak perlu credential OpenAI untuk runtime default.

## Menjalankan aplikasi (contoh untuk server nanti)

Environment harus sudah dimasukkan ke proses. Command setara unit:

```sh
cd /opt/ruang-dokumen/app
/opt/ruang-dokumen/venv/bin/python -m uvicorn api:app \
  --host 127.0.0.1 --port 8000 --workers 1 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1 \
  --timeout-graceful-shutdown 540
```

Tanpa `--reload`. Unit `ruang-dokumen.service` memakai dedicated user, WorkingDirectory, protected EnvironmentFile, restart/backoff, filesystem restrictions dan journald. `Wants/After=ollama.service` hanya ordering/attempt start, bukan readiness model. `/health` tetap dapat hidup saat Ollama mati. Restart tidak melanjutkan request dan tidak menjamin rollback mutation yang dihentikan paksa. Hentikan mutation/traffic serta tunggu operasi selesai sebelum maintenance/backup; graceful timeout 540s bukan jaminan seluruh pipeline selesai dalam waktu tersebut.

## Trusted proxy dan public network

Internet hanya ke Caddy 80/443, Uvicorn 8000 dan Ollama 11434 loopback. Embedded Chroma tidak mempunyai port. Firewall/ACL baru disiapkan pada deployment nanti. Jangan gunakan `--forwarded-allow-ips='*'`. Template Caddy menimpa X-Forwarded-For/Proto/Host dari koneksi edge, dan Uvicorn hanya percaya peer 127.0.0.1. Jangan membuka backend langsung atau menambahkan CDN di depan tanpa meninjau trust chain. Rate limiter memakai scope client yang telah diproses Uvicorn; app tidak membaca header IP sendiri. Uji spoofed forwarding dan dua IP berbeda saat deployment.

`Caddyfile.example` memakai reserved `example.com` semata placeholder; operator menggantinya dengan domain yang memang dimiliki sebelum validasi. Caddy mengelola HTTPS sesuai domain/certificate prerequisites; tidak dijalankan di tahap packaging. Proxy meneruskan request/token/range tanpa caching atau replay POST. Body edge max 10 MiB+64 KiB, sementara app tetap membatasi ordinary body 128 KiB, file 10 MiB, body receive 30s. Bila mengubah limit env, selaraskan template. Tidak melayani `documents` langsung melalui file_server karena active registry dan validasi harus tetap berlaku.

Tidak memasang timeout header respons proxy 60s: pipeline non-streaming dapat berisi beberapa call, masing-masing timeout 300s. Template menggunakan `response_header_timeout 0`; tidak ada total RAG deadline baru. Satu slot tetap menahan request mahal sampai pipeline benar-benar kembali. Ini trade-off reliability/UX yang perlu dipahami dan diukur pada server, bukan janji setiap chat maksimal 300s. Tidak melakukan retry otomatis. Access logging tidak diaktifkan pada template untuk mencegah credential/body/URL mentah masuk log; safe app errors berada di journald. Tinjau minimal redacted status/latency logging dan retention ketika deploy; jangan enable debug prompt/context.

## Health, readiness, capacity

- `GET /health`: 200 `{"status":"ok"}`, liveness tanpa Ollama/Chroma.
- `GET /ready`: 200 `{"status":"ready"}` bila lifespan initialized, direktori accessible, collection existing tidak kosong, GET Ollama `/api/tags` berhasil dan dua model required terdaftar. Metadata timeout 3s, maksimum payload 1 MiB. Tidak generation/embed. Jika gagal: 503 `SERVICE_NOT_READY`, pesan umum, request_id dan Retry-After; logs hanya tipe exception. Probe tidak menjamin peak VRAM cukup, inference sukses, atau seluruh citation PDF matching.
- `POST /chat`: nonblocking `BoundedSemaphore`, default `MAX_CONCURRENT_CHATS=1` (valid 1–16). Slot meliputi open DB dan **seluruh** pipeline rewrite/retrieval/QC/selector; dilepas dalam finally, termasuk timeout/error. Tidak ada waiting queue aplikasi: overflow langsung 503 `SERVICE_BUSY`, teks `Layanan sedang sibuk. Silakan coba lagi sebentar.`, request_id, Retry-After 3. Thread pool/network tetap dapat memiliki scheduling/connection backlog; ini bukan antrean inference tak terbatas.
- Rate limiter per-IP/per-process tetap berjalan **sebelum** admission; request sibuk tetap menggunakan quota. Satu worker wajib untuk batas agregat/lock yang dimaksud. Upload/replace embedding tidak termasuk slot chat; jadwalkan mutation saat maintenance agar tidak bersaing compute/lock/data dengan chat.
- `/ready` menggunakan client Chroma seperti runtime existing; SDK read dapat memperbarui internal storage. Jangan memanggilnya untuk audit byte-identical active data. Monitoring misalnya setiap 30–60s pada server cukup untuk awal; jangan probe inference atau memakai readiness sebagai alasan restart app setiap kali Ollama unavailable.

Browser tetap fetch relative `/chat` dan `/documents`. SERVICE_BUSY memakai progress cleanup/retry 17B yang sama: timer bersih, tombol aktif, pesan gagal tidak masuk history, retry snapshot pertanyaan/history sama tanpa duplicate user message. Tidak ada polling `/ready`, streaming atau perubahan normal chat UI.

## Backup offline, tidak dijadwalkan

Gunakan [RESTORE.md](RESTORE.md) untuk restore. **Backup bukan transaksi online.** Operator harus stop app/mutation, semua worker/CLI writer, dan pastikan tidak ada proses lain membuka storage. RLock in-process tidak cukup untuk script backup. Flag konfirmasi adalah pernyataan operator; script tidak membuktikan service sudah berhenti atau menghentikannya otomatis.

Contoh perintah setelah service dan semua writer benar-benar berhenti, **untuk server nanti**:

```sh
/opt/ruang-dokumen/venv/bin/python /opt/ruang-dokumen/app/deploy/backup.py \
  --documents /var/lib/ruang-dokumen/documents \
  --chroma /var/lib/ruang-dokumen/chroma \
  --output /var/backups/ruang-dokumen \
  --confirm-application-stopped
```

Script menyalin **seluruh** Chroma bersama PDF ke satu snapshot dengan manifest timestamp+SHA256. Membandingkan source before/after dengan salinan, menolak symlink/direktori nested, stale staging atau secret files, dan hanya menerbitkan nama snapshot sukses setelah validasi. Kegagalan copy/disk full membuang staging dan tidak mengubah source. Pemeriksaan perubahan mengurangi risiko salah operasi tetapi **tidak menggantikan syarat offline**. Tidak ada .env/admin token/API key dibackup; konfigurasi/secret disimpan melalui mekanisme terpisah. Sisakan ruang untuk satu copy utuh dan staging; batasi akses backup, buat salinan off-host, tetapkan retention secara manual. Jangan hapus backup lama otomatis dari script ini.

## Validasi dan hal yang masih diperlukan di server

Mock/temp automated tests dapat dijalankan lokal tanpa network/model:

```sh
python -m unittest discover -q
node --test test_frontend_history.cjs test_frontend_documents.cjs
python diagnostics/test_json_transport_candidate.py
```

Pada server terotorisasi kelak, validasi versi Linux/driver/Ollama/Python/dependencies; template melalui `systemd-analyze verify` dan `caddy validate` pada salinan yang sudah diisi actual domain. Tidak mengklaim template sudah dieksekusi pada Linux/Caddy saat packaging Windows. Perlu DNS/TLS/firewall, provisioning exact models dan dataset, actual origin/admin secret, restore drill terisolasi, readiness/Ollama-down smoke, PDF range, restart/reboot dan latency/VRAM capacity validation terkontrol. Tidak ada quality tuning/benchmark baru sebagai bagian packaging.

Dokumen/katalog/PDF tetap public. Confidential corpus membutuhkan authorization tambahan lebih dahulu. Satu host bukan HA; quota fixed-window per proses bukan DDoS protection. Jangan menambah worker sebelum mendesain shared quota, mutation locking dan embedded Chroma ownership.

Upstream references (diperiksa saat packaging): [Caddy reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [Caddy request body limit](https://caddyserver.com/docs/caddyfile/directives/request_body), [systemd service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html). Konfigurasi Caddy overwrite forwarding dan body-size mengikuti kemampuan upstream tersebut; belum diterapkan pada server.
