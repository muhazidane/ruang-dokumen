import math
from pathlib import Path

import chromadb
from chromadb.config import Settings

from embedder import kumpulkan_chunk, main as buat_semua_embedding
from runtime_config import RUNTIME_CONFIG


# Lokasi tetap di sebelah script, meskipun dijalankan dari folder lain.
CHROMA_FOLDER = RUNTIME_CONFIG.chroma_dir
COLLECTION_NAME = "dokumen_latihan"


def buat_id(record):
    # File, halaman, dan nomor chunk yang sama selalu menghasilkan ID yang sama.
    return f"{record['source_file']}|{record['page_number']}|{record['chunk_number']}"


def simpan_embedding(hasil_embedding, folder=CHROMA_FOLDER):
    if not hasil_embedding:
        raise ValueError("Tidak ada chunk dan embedding untuk disimpan.")

    ids = []
    documents = []
    embeddings = []
    metadatas = []
    dimensi = None

    # Periksa seluruh data sebelum menulis apa pun ke database.
    for record in hasil_embedding:
        if not isinstance(record["source_file"], str) or not record["source_file"].strip():
            raise ValueError("Metadata source_file harus berisi nama file.")
        for key in ("page_number", "chunk_number"):
            if type(record[key]) is not int or record[key] < 1:
                raise ValueError(f"Metadata {key} harus berupa bilangan bulat positif.")
        if not isinstance(record["text"], str) or not record["text"].strip():
            raise ValueError("Teks chunk tidak boleh kosong.")

        vector = record["embedding"]
        if not isinstance(vector, list) or not vector:
            raise ValueError("Embedding tidak boleh kosong dan harus berupa list.")
        if dimensi is None:
            dimensi = len(vector)
        if len(vector) != dimensi:
            raise ValueError("Semua embedding harus memiliki dimensi yang sama.")
        if any(type(angka) not in (int, float) or not math.isfinite(angka)
               for angka in vector):
            raise ValueError("Embedding harus berisi angka valid dan terbatas.")

        ids.append(buat_id(record))
        documents.append(record["text"])
        embeddings.append(vector)
        metadatas.append({
            "source_file": record["source_file"],
            "page_number": record["page_number"],
            "chunk_number": record["chunk_number"],
            "section_title": record.get("section_title") or "",
        })

    if len(set(ids)) != len(ids):
        raise ValueError("Ada ID chunk duplikat dalam data masukan.")

    client = chromadb.PersistentClient(
        path=str(folder),
        settings=Settings(anonymized_telemetry=False),
    )
    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        # Vector sudah dibuat oleh Ollama; Chroma tidak membuat embedding lagi.
        embedding_function=None,
    )

    # Jangan menghapus record lama secara otomatis jika kumpulan PDF berubah.
    ids_lama = set(collection.get(include=[])["ids"])
    if ids_lama - set(ids):
        raise ValueError("Collection berisi ID di luar chunk saat ini. Data lama tetap disimpan.")

    # upsert menambah ID baru atau memperbarui ID yang sudah ada, tanpa duplikat.
    collection.upsert(
        ids=ids,
        documents=documents,
        embeddings=embeddings,
        metadatas=metadatas,
    )

    # Baca kembali berdasarkan ID untuk memvalidasi penyimpanan, tanpa pencarian.
    tersimpan = collection.get(ids=ids, include=["documents", "metadatas", "embeddings"])
    jumlah_record = collection.count()
    if jumlah_record != len(ids) or set(tersimpan["ids"]) != set(ids):
        raise ValueError("Jumlah atau ID record tersimpan tidak sesuai dengan chunk.")

    data_awal = {buat_id(record): record for record in hasil_embedding}
    vectors = tersimpan["embeddings"]
    if vectors is None or len(vectors) != len(ids):
        raise ValueError("Embedding tersimpan tidak lengkap.")
    for index, record_id in enumerate(tersimpan["ids"]):
        record = data_awal[record_id]
        metadata = tersimpan["metadatas"][index]
        if metadata != {key: record[key] for key in ("source_file", "page_number", "chunk_number")}:
            raise ValueError(f"Metadata tersimpan berbeda untuk {record_id}.")
        if tersimpan["documents"][index] != record["text"]:
            raise ValueError(f"Teks tersimpan berbeda untuk {record_id}.")
        if len(vectors[index]) == 0 or len(vectors[index]) != dimensi:
            raise ValueError(f"Embedding kosong atau dimensi berbeda untuk {record_id}.")

    print("\n" + "=" * 60)
    print("Ringkasan penyimpanan ChromaDB")
    print(f"Jumlah chunk diproses: {len(ids)}")
    print(f"Jumlah record dalam collection: {jumlah_record}")
    print(f"Collection: {COLLECTION_NAME}")
    print(f"Lokasi persistent database: {Path(folder).resolve()}")
    print("Validasi LULUS: jumlah record sesuai, metadata utuh, embedding tidak kosong.")

    print("\nContoh 3 record tersimpan:")
    for index, record_id in enumerate(tersimpan["ids"][:3]):
        print(f"\nID: {record_id}")
        print(f"Metadata: {tersimpan['metadatas'][index]}")
        preview = " ".join(tersimpan["documents"][index].split())
        print(f"Preview teks: {preview[:150]}{'...' if len(preview) > 150 else ''}")
        print(f"Dimensi embedding: {len(vectors[index])}")

    return collection


def main():
    # Hasil Tahap 4 sebelumnya hanya ada di memori, jadi buat ulang lewat embedder.
    jumlah_chunk = len(kumpulkan_chunk())
    if jumlah_chunk == 0:
        raise ValueError("Tidak ada chunk untuk disimpan.")
    hasil_embedding = buat_semua_embedding()
    if len(hasil_embedding) != jumlah_chunk:
        raise ValueError("Embedding belum lengkap. Penyimpanan ke ChromaDB dibatalkan.")
    return simpan_embedding(hasil_embedding)


if __name__ == "__main__":
    main()
