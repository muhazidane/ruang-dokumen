# Restore matching PDF + Chroma — manual, offline

Tidak ada restore otomatis, tidak menjalankan ingestion/embedding ulang dan tidak menjalankannya pada active local state untuk tahap 17E-B.

1. **Stop traffic/mutation dan aplikasi**, tunggu seluruh request selesai. Pastikan seluruh app worker/CLI/backup writer berhenti; jangan hanya menutup browser. Chroma embedded tidak punya daemon terpisah. Jika app crash saat mutation, perlakukan state sekarang sebagai bahan diagnosis; jangan langsung menimpa.
2. **Preserve current data**: simpan satu pasangan current PDF+Chroma di lokasi terpisah (termasuk state gagal bila relevan), catat waktu/versi/permission. Pastikan ruang cukup untuk preserve, staging dan restored copy. Jangan menghapus current data sebagai langkah pertama.
3. Pilih **satu** snapshot selesai dengan `manifest.json`, folder `documents` dan `chroma`. Salin snapshot ke **staging terisolasi**, bukan ke active mount. Periksa SHA256 seluruh file dan set nama file terhadap manifest; tidak cukup hanya jumlah. Contoh validasi non-destructive pada staging:

   ```sh
   python - /path/to/staged-snapshot <<'PY'
   import json, pathlib, sys
   from deploy.backup import inventory
   root = pathlib.Path(sys.argv[1])
   manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
   assert manifest["format"] == 1
   for name in ("documents", "chroma"):
       assert inventory(root / name, name == "documents") == manifest["files"][name]
   print("Snapshot file hashes match")
   PY
   ```

   Jalankan dari app directory/venv agar helper import tersedia. Hash manifest tidak membuktikan authenticity arsip dari pihak asing; gunakan backup tepercaya/akses terbatas.

4. **Logical validation di staging**: dengan versi Chroma/aplikasi yang tercatat, buka existing collection `dokumen_latihan`, validasi count ID unik, document/text/metadata tersedia, embedding nonempty/finite/dimensi sesuai, jumlah source serta pasangan PDF sesuai. Untuk baseline tahap ini: 10 PDF/40 halaman, 80 record/80 embeddings/dim1024, logical fingerprint `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`. Jumlah itu bukan hardcoded invariant untuk backup setelah upload masa depan; gunakan manifest/provenance KB yang sesuai snapshot tersebut. SDK bisa mengubah internal byte saat membaca; simpan snapshot asli tetap utuh dan lakukan pemeriksaan SDK pada **salinan staging**.
5. **Restore kedua direktori sebagai satu maintenance operation**, dari snapshot matching yang sama, dengan app tetap stop. Jangan menyalin DB tanpa PDF atau sebaliknya. Tetapkan ownership dedicated user/permissions dan env DOCUMENTS_DIR/CHROMA_DIR ke pasangan itu; cocokkan ReadWritePaths unit. Pergantian dua folder bukan satu transaksi filesystem lintas direktori: jika salah satu gagal, jangan start app, pulihkan pasangan preserved atau ulangi restore lengkap.
6. **Restart aplikasi** melalui supervisor setelah pasangan/permission tervalidasi. Periksa `/health`, lalu `/ready`; readiness tidak menggantikan logical validation/PDF integrity. Periksa citation PDF/Range; lakukan chat smoke terkontrol bila tahap deployment mengizinkan model call. Periksa log safe/request_id tanpa secret.
7. Buka traffic hanya setelah validasi. Pertahankan current-data preserve dan backup lama sampai operator menyetujui pembersihan. Tidak ada auto-delete/auto-reindex. Model manifests/blobs dan protected environment tidak berada di snapshot PDF+Chroma, provision keduanya melalui alur tersendiri.
