"""Deployment configuration only; RAG models and budgets stay unchanged."""
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parent


def data_path(name, default):
    value = os.environ.get(name, default)
    if not value.strip() or "\x00" in value:
        raise ValueError(f"Konfigurasi {name} tidak valid.")
    path = Path(value).expanduser()
    # Relative overrides are anchored to the app, never the launch directory.
    return (path if path.is_absolute() else PROJECT_ROOT / path).resolve()


@dataclass(frozen=True)
class RuntimeConfig:
    documents_dir: Path
    chroma_dir: Path
    ollama_base_url: str = "http://localhost:11434"
    max_concurrent_chats: int = 1
    enable_diagnostics: bool = False

    @classmethod
    def from_environment(cls):
        documents = data_path("DOCUMENTS_DIR", "documents")
        chroma = data_path("CHROMA_DIR", "chroma_data")
        if documents == chroma or documents in chroma.parents or chroma in documents.parents:
            raise ValueError("DOCUMENTS_DIR dan CHROMA_DIR harus terpisah dan tidak saling bersarang.")
        base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        try:
            parsed = urlsplit(base)
            valid = (parsed.scheme in ("http", "https") and parsed.hostname
                     and parsed.hostname not in ("0.0.0.0", "::") and parsed.port != 0
                     and not parsed.username and not parsed.password and not parsed.path
                     and not parsed.query and not parsed.fragment and not any(char.isspace() for char in base))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Konfigurasi OLLAMA_BASE_URL harus origin HTTP/HTTPS tanpa credential atau path.")
        try:
            maximum = int(os.getenv("MAX_CONCURRENT_CHATS", "1"))
            if not 1 <= maximum <= 16:
                raise ValueError()
        except ValueError:
            raise ValueError("MAX_CONCURRENT_CHATS harus bilangan bulat antara 1 dan 16.") from None
        enabled = os.getenv("ENABLE_DIAGNOSTICS", "false").lower()
        if enabled not in ("true", "false"):
            raise ValueError("ENABLE_DIAGNOSTICS harus true atau false.")
        return cls(documents, chroma, base, maximum, enabled == "true")

    def validate_directories(self):
        # Never create an empty database at a mistyped/missing persistent mount.
        for name, folder in (("DOCUMENTS_DIR", self.documents_dir), ("CHROMA_DIR", self.chroma_dir)):
            if not folder.is_dir():
                raise ValueError(f"{name} harus menunjuk direktori persistent yang sudah tersedia.")
            try:
                # A real create/delete probe catches ACL/read-only mounts as well.
                with tempfile.TemporaryFile(dir=folder) as probe:
                    probe.write(b"ready")
                    probe.flush()
            except OSError:
                raise ValueError(f"{name} tidak dapat ditulis oleh proses aplikasi.") from None

    def directories_accessible(self):
        return all(p.is_dir() and os.access(p, os.R_OK | os.W_OK | os.X_OK)
                   for p in (self.documents_dir, self.chroma_dir))


RUNTIME_CONFIG = RuntimeConfig.from_environment()
