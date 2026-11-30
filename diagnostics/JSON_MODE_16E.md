# Diagnosis lanjutan 16E — 21 Oktober 2026

**Catatan historis sebelum persetujuan perbaikan.** Setelah catatan ini dibuat, user secara eksplisit mengizinkan patch transport dan benchmark baru dari awal. Patch kini sudah diterapkan, manifest baru dibekukan dan seluruh55kasus selesai. Hasil terkini: [MODEL_CEILING_16E.md](../MODEL_CEILING_16E.md). Uraian diagnosis dan status awal di bawah dipertahankan sebagai riwayat, bukan status runtime saat ini.

Benchmark masih **incomplete: 0 kasus resmi selesai, 55 pending**. Ini bukan skor 0/55.

Pada resume dengan engine/config beku, draft SF01 kembali selesai. Selector kembali mendapat HTTP 400 nontransient pada attempt pertama. Observer hanya mencatat pesan aman, bukan credential, headers, atau raw request.

Pesan API yang terverifikasi:

> Response input messages must contain the word 'json' in some form to use 'text.format' of type 'json_object'.

Parameter yang ditolak: `input`. Instruksi selector sudah meminta JSON, tetapi berada di field `instructions`; `input` hanya memuat data pertanyaan, jawaban, dan candidate chunks. Probe minimal terpisah berhasil (`gpt-6-luna`, JSON mode, `done_reason=stop`, input 23/output 12 token). Jadi JSON mode sendiri didukung; masalahnya lokasi instruksi dalam payload.

## Patch yang siap ditinjau

Lihat `json_transport_16e_proposed.patch`. Hanya transport verifier dan selector yang diusulkan berubah:

```python
# Sebelum
instructions=system, input=prompt

# Usulan, hanya untuk verifier/evidence
input=[
    {"role": "system", "content": system},
    {"role": "user", "content": prompt},
]
```

Teks system dan user tetap persis sama, masing-masing dikirim sekali. JSON mode, model, temperature, reasoning, store, budget, validator, fallback, dan logic pipeline tetap. Payload generation/revision/rewriter/preflight tidak berubah.

**Patch belum diterapkan.** Lima mock test pada kandidat lulus, tanpa paid API call. Source beku dan manifest masih identik. Untuk melanjutkan dengan transport baru diperlukan persetujuan perubahan freeze karena instruksi benchmark semula melarang perubahan input/config saat resume. Snapshot result dan manifest sebelum perubahan sudah disimpan terpisah.

Perintah mock test kandidat:

```powershell
python diagnostics/test_json_transport_candidate.py
```

## Infrastruktur dan usage

Ollama tidak aktif saat awal sesi. Lima percobaan sebelum retrieval/LLM diarsipkan pada `local_outage_16e_20261021.json`, tanpa request OpenAI tambahan dan tanpa dihitung sebagai skor model. Ollama lokal sudah dipulihkan; model embedding tetap sama, tanpa re-index.

Usage benchmark termasuk upaya gagal sebelumnya dan resume: 5 request, input diketahui 3.029, output 53, cached 0, reasoning 0; dua selector HTTP 400 tidak menyediakan usage. Probe diagnosis terpisah: satu request, input 23/output 12.

Subtotal biaya yang diketahui berdasarkan rate laporan awal: USD 0,0003294 untuk benchmark, USD 0,0000083 untuk probe, gabungan USD 0,0003377. Bukan tagihan penuh; usage dua request gagal tidak tersedia.

Semua pemeriksaan integritas setelah resume tetap lulus: 10 PDF/40 halaman, 80 records/embeddings berdimensi 1024, fingerprint DB/PDF, historical results/reports, backup dan `.env`. Default runtime tetap Qwen. Tidak ada skor/delta/audit 55 kasus yang dapat disimpulkan sampai benchmark selesai.
