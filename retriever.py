from urllib.error import HTTPError, URLError

import chromadb
from chromadb.config import Settings
from chromadb.errors import ChromaError, NotFoundError

from embedder import MODEL, buat_embedding
from vector_store import CHROMA_FOLDER, COLLECTION_NAME


TOP_K = 3


def buka_collection(folder=CHROMA_FOLDER):
    # Periksa dulu agar PersistentClient tidak membuat database baru.
    if not folder.is_dir():
        raise FileNotFoundError(f"Folder ChromaDB tidak ditemukan: {folder}")
    if not (folder / "chroma.sqlite3").is_file():
        raise FileNotFoundError(f"File database chroma.sqlite3 tidak ditemukan di {folder}")

    client = chromadb.PersistentClient(
        path=str(folder),
        settings=Settings(anonymized_telemetry=False),
    )
    # Hanya buka collection yang ada; jangan memanggil proses penyimpanan Tahap 5.
    return client.get_collection(COLLECTION_NAME, embedding_function=None)


def cari_chunk(collection, pertanyaan):
    pertanyaan = pertanyaan.strip()
    if not pertanyaan:
        raise ValueError("Pertanyaan tidak boleh kosong.")

    # Hanya pertanyaan yang diubah menjadi embedding, memakai model Tahap 4.
    vector = buat_embedding(pertanyaan)
    return collection.query(
        query_embeddings=[vector],
        n_results=TOP_K,
        include=["documents", "metadatas", "distances"],
    )


def tampilkan_hasil(hasil):
    # Query dikirim untuk satu pertanyaan, jadi ambil kelompok hasil pertama.
    if not hasil["ids"][0]:
        print("Tidak ada chunk yang ditemukan.")
        return

    for index, _ in enumerate(hasil["ids"][0]):
        metadata = hasil["metadatas"][0][index] or {}
        distance = hasil["distances"][0][index]
        print("\n" + "=" * 60)
        print(f"Ranking #{index + 1}")
        print(f"File sumber: {metadata.get('source_file', 'tidak tersedia')}")
        print(f"Halaman: {metadata.get('page_number', 'tidak tersedia')}")
        print(f"Nomor chunk: {metadata.get('chunk_number', 'tidak tersedia')}")
        print(f"Distance: {distance:.6f}")
        print("Isi teks chunk:")
        print(hasil["documents"][0][index])


def main():
    try:
        collection = buka_collection()
        jumlah_record = collection.count()
        if jumlah_record == 0:
            print(f"Collection {COLLECTION_NAME} kosong. Belum ada chunk untuk dicari.")
            return
    except FileNotFoundError as error:
        print(error)
        return
    except NotFoundError:
        print(f"Collection {COLLECTION_NAME} tidak ditemukan di {CHROMA_FOLDER}.")
        return
    except (ChromaError, OSError, ValueError) as error:
        print(f"Gagal membuka ChromaDB: {error}")
        return

    print(f"Retrieval lokal | Model embedding: {MODEL}")
    print(f"Collection: {COLLECTION_NAME} | Record: {jumlah_record} | Top K: {TOP_K}")
    print("Distance lebih kecil berarti embedding chunk lebih dekat dengan pertanyaan.")
    print("Ketik pertanyaan, atau ketik 'keluar' untuk berhenti.\n")

    while True:
        try:
            pertanyaan = input("Pertanyaan: ").strip()
            if pertanyaan.lower() == "keluar":
                break
            if not pertanyaan:
                print("Pertanyaan tidak boleh kosong.\n")
                continue

            print("Membuat embedding pertanyaan dan mencari chunk...", flush=True)
            hasil = cari_chunk(collection, pertanyaan)
            tampilkan_hasil(hasil)
            print()
        except HTTPError as error:
            if error.code == 404:
                print(f"Model embedding {MODEL} tidak ditemukan.")
                print(f"Periksa 'ollama list'. Jika belum tersedia: ollama pull {MODEL}\n")
            else:
                print(f"Ollama mengembalikan error HTTP {error.code}: {error.reason}\n")
        except URLError:
            print("Tidak dapat terhubung ke Ollama lokal di localhost:11434.")
            print("Pastikan Ollama aktif. Jika belum, jalankan: ollama serve\n")
        except TimeoutError:
            print("Ollama terlalu lama merespons. Silakan coba lagi.\n")
        except (ChromaError, OSError, ValueError) as error:
            print(f"Retrieval gagal: {error}\n")
        except (KeyboardInterrupt, EOFError):
            print("\nProgram dihentikan.")
            break


if __name__ == "__main__":
    main()
