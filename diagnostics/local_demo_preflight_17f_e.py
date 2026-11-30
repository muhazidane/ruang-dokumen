"""Read-only local startup checks. Optional GET /api/tags; never inference/DB SDK."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MODELS = ("qwen3:4b-instruct", "qwen3-embedding:0.6b")


def check(config, origins, *, offline=False, opener=urlopen):
    """Return safe public messages only. Caller owns configuration validation."""
    problems, warnings = [], []
    if urlsplit(config.ollama_base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        problems.append("Helper demo hanya menerima Ollama pada loopback. Tinjau OLLAMA_BASE_URL.")
    if "http://127.0.0.1:8000" not in origins:
        problems.append("ALLOWED_ORIGINS harus mencakup http://127.0.0.1:8000 untuk helper ini.")
    if not config.documents_dir.is_dir() or not any(config.documents_dir.glob("*.pdf")):
        problems.append("PDF corpus belum tersedia. Pulihkan pasangan PDF/index yang sudah disiapkan.")
    if not (config.chroma_dir / "chroma.sqlite3").is_file():
        problems.append("Index Chroma belum tersedia. Helper tidak membuat atau mengindeks database.")
    if problems:
        return problems, warnings
    if offline:
        warnings.append("Offline: status Ollama/model tidak diperiksa; file index bukan bukti integritas koleksi.")
        return problems, warnings
    try:
        with opener(config.ollama_base_url + "/api/tags", timeout=3) as response:
            payload = response.read(1024 * 1024 + 1)
        if len(payload) > 1024 * 1024:
            raise ValueError("metadata oversized")
        names = {row["name"] for row in json.loads(payload)["models"]}
        missing = [model for model in MODELS if model not in names]
        if missing:
            warnings.append("Model required belum terdaftar: " + ", ".join(missing) + ". Siapkan model yang sama; jangan mengganti tag.")
    except Exception:
        warnings.append("Metadata Ollama belum dapat diperiksa. Buka Ollama secara manual dan periksa ollama list. /health tetap dapat hidup; chat belum tentu siap.")
    return problems, warnings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="No network; inspect local prerequisites only")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        print("ERROR: Gunakan Python 3.11 atau lebih baru; versi teruji project adalah 3.11.")
        return 1
    required = ("fastapi", "uvicorn", "chromadb", "pypdf", "dotenv", "multipart", "openai")
    missing = [name for name in required if importlib.util.find_spec(name) is None]
    if missing:
        print("ERROR: Dependency belum lengkap. Jalankan install requirements di virtual environment.")
        return 1
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env", override=False)  # Same environment precedence as Uvicorn.
        from runtime_config import RUNTIME_CONFIG
        from security import SecuritySettings
        from document_admin import DocumentAdminConfig
        DocumentAdminConfig.from_environment()
        settings = SecuritySettings.from_environment()
        problems, warnings = check(RUNTIME_CONFIG, settings.allowed_origins, offline=args.offline)
    except Exception:
        print("ERROR: Konfigurasi tidak valid. Tinjau .env tanpa membagikan credential; nilai environment proses mengungguli .env.")
        return 1
    for text in problems:
        print("ERROR: " + text)
    for text in warnings:
        print("CATATAN: " + text)
    if problems:
        return 1
    print("Prasyarat file/config lokal tersedia. Bukan readiness/integrity check atau pengujian inference.")
    print("Diagnostics: " + ("aktif, loopback-only" if RUNTIME_CONFIG.enable_diagnostics else "nonaktif"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
