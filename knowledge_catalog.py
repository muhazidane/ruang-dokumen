import re
from pathlib import Path

from document_ingestion import UPLOAD_LOCK


def label_dokumen(filename):
    label = Path(filename).stem
    label = re.sub(r"^\d+[\s_-]+", "", label)
    label = re.sub(r"^SOP(?:[\s_-]+|$)", "", label, flags=re.I)
    words = re.sub(r"[_-]+", " ", label).split()
    penghubung = {"dan", "atau", "di", "ke", "dari", "untuk"}
    return " ".join(word.lower() if index and word.lower() in penghubung
                    else word if word.isupper() else word[:1].upper() + word[1:]
                    for index, word in enumerate(words)) or Path(filename).stem


def buat_catalog(collection):
    """Metadata dokumen aktif adalah sumber kebenaran; tidak menyimpan cache."""
    with UPLOAD_LOCK:
        data = collection.get(include=["metadatas"])
    halaman_awal = {}
    for metadata in data["metadatas"]:
        filename, page = metadata["source_file"], metadata["page_number"]
        halaman_awal[filename] = min(halaman_awal.get(filename, page), page)
    return [{"topic": label_dokumen(filename), "source_file": filename, "page_number": page}
            for filename, page in sorted(halaman_awal.items(), key=lambda item: item[0].casefold())]
