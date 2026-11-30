"""Lengkapi context lewat ID tetangga; tidak melakukan similarity search baru."""
from document_ingestion import UPLOAD_LOCK
from vector_store import buat_id


MAX_CONTEXT_CHUNKS = 16
MAX_CONTEXT_CHARACTERS = 10000


def perluas_context(collection, primary, debug=False, max_chunks=MAX_CONTEXT_CHUNKS,
                    max_characters=MAX_CONTEXT_CHARACTERS):
    """Pertahankan semua primary, lalu next/previous bergiliran antar seed.

    Primary dari multi-topic sudah disusun round-robin oleh router. Semua seed
    direservasi lebih dulu agar neighbor tidak menyingkirkan topik lain.
    Final context diurutkan file/page/chunk untuk membaca fragmen berurutan;
    urutan similarity primary tidak diubah.
    """
    records = {}
    seeds = []
    distances = primary.get("distances", [[]])[0]
    for index, record_id in enumerate(primary["ids"][0]):
        if record_id in records:
            continue
        metadata = primary["metadatas"][0][index]
        records[record_id] = {"id": record_id, "text": primary["documents"][0][index],
            "metadata": dict(metadata), "origin": "primary", "parent_ids": [],
            "distance": distances[index] if index < len(distances) else None}
        seeds.append(record_id)
    used_characters = sum(len(record["text"]) for record in records.values())
    if len(records) > max_chunks or used_characters > max_characters:
        raise ValueError("Batas context tidak cukup untuk mempertahankan seluruh primary retrieval.")

    candidates = {}
    # Dahulukan next untuk melengkapi akhir kalimat yang terpotong. Setiap seed
    # mendapat giliran sebelum seed pertama mendapat previous. Selesaikan
    # tetangga ±1 lebih dulu, lalu ±2 dari seed yang sama (bukan lintas halaman).
    for offset in (1, -1, 2, -2):
        for seed_id in seeds:
            metadata = records[seed_id]["metadata"]
            chunk_number = metadata["chunk_number"] + offset
            if chunk_number < 1:
                continue
            neighbor = {**metadata, "chunk_number": chunk_number}
            record_id = buat_id(neighbor)
            if record_id in records:
                continue
            candidate = candidates.setdefault(record_id, {"metadata": neighbor, "parent_ids": []})
            if seed_id not in candidate["parent_ids"]:
                candidate["parent_ids"].append(seed_id)

    if candidates:
        with UPLOAD_LOCK:
            data = collection.get(ids=list(candidates), include=["documents", "metadatas"])
        found = {}
        for record_id, text, metadata in zip(data["ids"], data["documents"], data["metadatas"]):
            candidate = candidates.get(record_id)
            # ID saja tidak cukup: jangan menerima metadata dari file/page lain.
            if not candidate or not isinstance(text, str) or not text.strip() or not metadata:
                continue
            if any(metadata.get(key) != candidate["metadata"][key]
                   for key in ("source_file", "page_number", "chunk_number")):
                continue
            found[record_id] = {"id": record_id, "text": text, "metadata": dict(metadata),
                "origin": "adjacent", "parent_ids": candidate["parent_ids"], "distance": None}
        for record_id in candidates:
            if len(records) >= max_chunks:
                break
            record = found.get(record_id)
            if record and used_characters + len(record["text"]) <= max_characters:
                records[record_id] = record
                used_characters += len(record["text"])

    ordered = sorted(records.values(), key=lambda record: (
        record["metadata"]["source_file"], record["metadata"]["page_number"], record["metadata"]["chunk_number"], record["id"]))
    result = {
        "ids": [[record["id"] for record in ordered]],
        "documents": [[record["text"] for record in ordered]],
        "metadatas": [[record["metadata"] for record in ordered]],
        "distances": [[record["distance"] for record in ordered]],
        "origins": [[record["origin"] for record in ordered]],
        "parent_ids": [[record["parent_ids"] for record in ordered]],
    }
    if debug:
        print("\nCONTEXT EXPANSION:", flush=True)
        for record in ordered:
            if record["origin"] == "adjacent":
                print(f"  adjacent: {record['id']} | seed={record['parent_ids']} | bukan similarity ranking", flush=True)
        print(f"[context] primary={len(seeds)} | adjacent={len(records) - len(seeds)}"
              f" | total={len(records)}/{max_chunks} | text characters={used_characters}/{max_characters}", flush=True)
        print(f"[context] final context chunk IDs: {result['ids'][0]}", flush=True)
    return result
