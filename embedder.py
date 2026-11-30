import json
import math
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from chunker import chunk_halaman
from pdf_reader import baca_pdf, cari_pdf
from runtime_config import RUNTIME_CONFIG


OLLAMA_URL = RUNTIME_CONFIG.ollama_base_url + "/api/embed"
MODEL = "qwen3-embedding:0.6b"
JUMLAH_PREVIEW = 3


def kumpulkan_chunk():
    # Gunakan kembali proses baca PDF dan chunking dari Tahap 2 dan Tahap 3.
    semua_chunk = []
    for file_pdf in cari_pdf():
        try:
            teks_halaman = baca_pdf(file_pdf)
        except Exception as error:
            print(f"Gagal membaca PDF {file_pdf.name}: {error}")
            continue

        for nomor_halaman, teks in enumerate(teks_halaman, start=1):
            semua_chunk.extend(chunk_halaman(teks, file_pdf.name, nomor_halaman))
    return semua_chunk


def buat_embedding(teks):
    if not teks.strip():
        raise ValueError("Teks chunk kosong.")

    # Satu teks dikirim dalam satu request; truncate=False mencegah pemotongan.
    data = {"model": MODEL, "input": teks, "truncate": False}
    request = Request(
        OLLAMA_URL,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=300) as response:
        hasil = json.loads(response.read().decode("utf-8"))

    # API mengembalikan daftar vector. Satu chunk harus mendapat tepat satu.
    if not isinstance(hasil, dict):
        raise ValueError("Respons Ollama harus berupa objek JSON.")
    vectors = hasil.get("embeddings")
    if not isinstance(vectors, list) or len(vectors) != 1:
        raise ValueError("Satu chunk harus mendapatkan tepat satu embedding.")

    vector = vectors[0]
    if not isinstance(vector, list) or not vector:
        raise ValueError("Embedding kosong atau bukan daftar angka.")
    if any(type(angka) not in (int, float) or not math.isfinite(angka)
           for angka in vector):
        raise ValueError("Embedding harus berisi angka valid dan terbatas.")
    return vector


def main():
    semua_chunk = kumpulkan_chunk()
    hasil_embedding = []  # Hanya di memori; tidak ditulis ke file atau database.
    jumlah_gagal = 0
    dimensi = None

    print(f"Model embedding lokal: {MODEL}")
    print(f"Memproses {len(semua_chunk)} chunk melalui {OLLAMA_URL} ...", flush=True)

    for chunk in semua_chunk:
        try:
            vector = buat_embedding(chunk["teks"])
            if dimensi is not None and len(vector) != dimensi:
                raise ValueError(
                    f"Dimensi embedding {len(vector)} berbeda dari {dimensi}."
                )
        except (HTTPError, URLError, OSError, ValueError) as error:
            jumlah_gagal += 1
            print(
                f"Gagal: {chunk['nama_file']} | halaman {chunk['nomor_halaman']}"
                f" | chunk {chunk['nomor_chunk']}: {error}",
                flush=True,
            )
            if isinstance(error, HTTPError) and error.code == 404:
                print(f"Periksa model lokal dengan 'ollama list': {MODEL}.")
            elif isinstance(error, URLError):
                print("Pastikan Ollama berjalan di localhost:11434 (ollama serve).")
            continue

        dimensi = len(vector)
        # Petakan nama metadata Tahap 3 ke format hasil embedding yang diminta.
        hasil_embedding.append({
            "source_file": chunk["nama_file"],
            "page_number": chunk["nomor_halaman"],
            "chunk_number": chunk["nomor_chunk"],
            "text": chunk["teks"],
            "embedding": vector,
            "section_title": chunk.get("section_title") or "",
        })

        if len(hasil_embedding) <= JUMLAH_PREVIEW:
            preview_teks = " ".join(chunk["teks"].split())
            if len(preview_teks) > 150:
                preview_teks = preview_teks[:150] + "..."
            print(f"\nFile: {chunk['nama_file']}")
            print(f"Halaman: {chunk['nomor_halaman']} | Chunk: {chunk['nomor_chunk']}")
            print(f"Preview teks: {preview_teks}")
            print(f"Dimensi embedding: {len(vector)}")
            print(f"Preview 10 angka pertama: {vector[:10]}", flush=True)

    print("\n" + "=" * 60)
    print("Ringkasan embedding")
    print(f"Jumlah chunk: {len(semua_chunk)}")
    print(f"Embedding berhasil: {len(hasil_embedding)}")
    print(f"Embedding gagal: {jumlah_gagal}")
    print(f"Dimensi embedding: {dimensi if dimensi is not None else 'belum tersedia'}")

    # Embedding kosong dan dimensi berbeda sudah ditolak sebelum disimpan.
    if not semua_chunk:
        print("Validasi belum dapat dilakukan: tidak ada chunk untuk diproses.")
    elif len(hasil_embedding) == len(semua_chunk):
        print("Validasi LULUS: setiap chunk mendapat satu embedding,")
        print("semua dimensi sama, dan tidak ada embedding kosong.")
    else:
        print("Validasi GAGAL: belum setiap chunk mendapatkan embedding valid.")

    # Bisa digunakan kembali lewat hasil = embedder.main() selama Python berjalan.
    return hasil_embedding


if __name__ == "__main__":
    main()
