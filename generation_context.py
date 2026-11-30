"""Budget dan penyajian context; tidak menjalankan atau mengubah retrieval."""
import re

from query_router import deteksi_topik
from answer_verifier import perlu_verifikasi


# Maksimum output jawaban/revision; bukan target panjang atau budget auxiliary.
ANSWER_BUDGETS = {"simple": 384, "medium": 768, "complex": 1024}


def budget_generation(question, route):
    if route["query_type"] == "multi_topic" or len(route.get("subqueries", [])) > 1:
        return ANSWER_BUDGETS["complex"], "multi_topic / beberapa subquery"
    # Permintaan lengkap tetap medium untuk satu prosedur. Naik ke complex
    # jika secara eksplisit lintas dokumen atau meminta banyak aspek sekaligus.
    text = re.sub(r"\s+", " ", question.casefold())
    complete = re.search(r"\b(?:secara lengkap|selengkap mungkin|secara menyeluruh|dari awal (?:sampai|hingga) akhir)\b", text)
    aspects = (r"\b(?:syarat|persyaratan|eligibility)\b", r"\b(?:prosedur|cara|langkah)\b",
               r"\b(?:tenggat|deadline|batas waktu)\b", r"\b(?:approval|persetujuan|approver)\b",
               r"\bpengecualian\b")
    cross_document = re.search(r"\b(?:lintas dokumen|antar dokumen|beberapa dokumen|seluruh dokumen)\b", text)
    if cross_document or (complete and sum(bool(re.search(p, text)) for p in aspects) >= 3):
        return ANSWER_BUDGETS["complex"], "lintas dokumen / permintaan lengkap dengan banyak aspek"
    # Klaim/premis disertai pertanyaan prosedur/waktu perlu dua bagian jawaban.
    claim = re.search(r"\b(?:benarkah|bukankah|katanya|berarti|betul|benar|boleh|mendapat|jatah|hak)\b|\d", question, re.I)
    request = re.search(r"\b(?:bagaimana|gimana|kapan|siapa|mengajukan|pengajuan|prosedur|caranya|sebelum)\b", question, re.I)
    if claim and request:
        return ANSWER_BUDGETS["medium"], "premis dan permintaan lanjutan"
    if perlu_verifikasi(question, route):
        return ANSWER_BUDGETS["medium"], "risiko dari heuristik verifier existing"
    if complete or re.search(r"\b(?:jelaskan|jelas(?:kan)?lah|penjelasan|bagaimana|gimana|prosedur|langkah|caranya|tata cara|bandingkan|perbandingan|perbedaan|pengecualian|kecuali)\b", text):
        return ANSWER_BUDGETS["medium"], "penjelasan / prosedur / perbandingan / pengecualian"
    return ANSWER_BUDGETS["simple"], "single_topic fakta langsung"


def fokus_topik(question, topic):
    clauses = re.split(r"\s+(?:dan|serta|sekaligus|juga)\s+|[;?\n]", question, flags=re.I)
    relevant = [clause.strip(" ,.") for clause in clauses
                if topic in [entry["name"] for entry in deteksi_topik(clause)]]
    return "; ".join(relevant) or question


def context_bertopik(hasil, route, trace, question):
    """Label asal subquery, termasuk neighbor yang mewarisi subject seed.

    Teks chunk bersama hanya ditulis sekali; topik lain merujuk label yang
    sama. Semua chunk expanded tetap disertakan, tanpa mengubah urutan seed.
    """
    groups = []
    rendered = set()
    sections = []
    ids = hasil["ids"][0]
    parents = hasil.get("parent_ids", [[[] for _ in ids]])[0]
    for index, topic in enumerate(route["topics"]):
        seeds = set(trace[index]["primary_ids"]) if index < len(trace) else set()
        member_indices = [i for i, record_id in enumerate(ids)
                          if record_id in seeds or seeds.intersection(parents[i])]
        focus = fokus_topik(question, topic)
        group = {"topic": topic, "focus": focus, "subquery": route["subqueries"][index],
                 "chunk_ids": [ids[i] for i in member_indices]}
        groups.append(group)
        sections.append(f"TOPIK {index + 1}: {topic}\nFokus user: {focus}\nSub-query retrieval: {group['subquery']}")
        for i in member_indices:
            if ids[i] in rendered:
                sections.append(f"[Context bersama: lihat chunk {ids[i]} yang sudah dikutip di atas.]")
            else:
                sections.append(kutip_chunk(hasil, i))
                rendered.add(ids[i])
    remaining = [i for i, record_id in enumerate(ids) if record_id not in rendered]
    if remaining:
        sections.append("CONTEXT BERSAMA / TAMBAHAN (periksa untuk semua topik):")
        sections.extend(kutip_chunk(hasil, i) for i in remaining)
    return "\n\n".join(sections), groups


def kutip_chunk(hasil, index):
    meta = hasil["metadatas"][0][index]
    return (f"[Chunk {hasil['ids'][0][index]} | File: {meta['source_file']}"
            f" | Halaman: {meta['page_number']} | Nomor chunk: {meta['chunk_number']}]\n"
            + hasil["documents"][0][index])


def checklist_jawaban(groups):
    lines = ["CHECKLIST JAWABAN: Jawab setiap topik berikut secara terpisah, jangan melewatkan salah satunya."]
    for index, group in enumerate(groups, start=1):
        lines.append(f"{index}. {group['topic']}: jawab fokus user '{group['focus']}' menggunakan kelompok context terkait (termasuk context bersama).")
    lines.append("Gunakan satu poin per topik, maksimal dua kalimat singkat per poin. Jawab detail yang diminta saja, tanpa merangkum seluruh SOP atau menampilkan reasoning.")
    return "\n".join(lines)
