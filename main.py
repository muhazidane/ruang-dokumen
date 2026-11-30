import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL = "qwen3:4b"


def tanya_ollama(pertanyaan):
    # stream=False membuat jawaban diterima sekaligus dalam satu respons JSON.
    data = {
        "model": MODEL,
        "prompt": pertanyaan + "\n/no_think",  # Instruksi Qwen3 untuk jawaban langsung.
        "stream": False,
    }
    request = Request(
        OLLAMA_URL,
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    # Beri waktu untuk memuat model dan menghasilkan jawaban di komputer lokal.
    with urlopen(request, timeout=300) as response:
        hasil = json.loads(response.read().decode("utf-8"))
    return hasil["response"]


def main():
    print(f"Chatbot lokal dengan {MODEL}")
    print("Ketik pertanyaan, atau ketik 'keluar' untuk berhenti.\n")

    while True:
        try:
            pertanyaan = input("Anda: ").strip()
            if pertanyaan.lower() == "keluar":
                break
            if not pertanyaan:
                continue

            # Pada tahap ini, setiap pertanyaan dikirim tanpa riwayat percakapan.
            print("Menunggu jawaban...")
            jawaban = tanya_ollama(pertanyaan)
            print(f"\nOllama: {jawaban}\n")
        except HTTPError as error:
            # HTTPError harus ditangani sebelum URLError karena merupakan turunannya.
            if error.code == 404:
                print(f"Model {MODEL} tidak ditemukan. Jalankan: ollama pull {MODEL}\n")
            else:
                print(f"Ollama mengembalikan error HTTP {error.code}: {error.reason}\n")
        except URLError:
            print("Tidak dapat terhubung ke Ollama. Pastikan Ollama berjalan")
            print("di localhost:11434. Jika belum, jalankan: ollama serve\n")
        except TimeoutError:
            print("Ollama terlalu lama merespons. Silakan coba lagi.\n")
        except (json.JSONDecodeError, KeyError):
            print("Respons Ollama tidak sesuai format yang diharapkan.\n")
        except (KeyboardInterrupt, EOFError):
            print("\nProgram dihentikan.")
            break


if __name__ == "__main__":
    main()
