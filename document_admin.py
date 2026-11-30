"""Single document-admin secret, separate from public/security config payloads."""
import hmac
import os
from dataclasses import dataclass, field


ADMIN_HEADER = "X-Admin-Token"
ADMIN_PERMISSION_MESSAGE = "Anda tidak memiliki izin untuk mengubah dokumen."
MAX_TOKEN_BYTES = 1024


@dataclass(frozen=True)
class DocumentAdminConfig:
    # Never include the secret in repr/logs or general SecuritySettings exports.
    token: bytes = field(default=b"", repr=False)

    @classmethod
    def from_environment(cls):
        token = os.getenv("DOCUMENT_ADMIN_TOKEN", "")
        if not token.strip():
            return cls()  # fail closed: mutation is disabled, reads remain public
        if len(token) > MAX_TOKEN_BYTES or any(not 33 <= ord(char) <= 126 for char in token):
            raise ValueError("DOCUMENT_ADMIN_TOKEN harus berupa secret ASCII tanpa whitespace, maksimum 1024 karakter.")
        return cls(token.encode("ascii"))


class DocumentAdminDenied(Exception):
    pass


def require_document_admin(config, token_headers):
    """Only one explicit header is accepted; no URL/form/query token fallback."""
    if (not config.token or len(token_headers) != 1 or not token_headers[0]
            or len(token_headers[0]) > MAX_TOKEN_BYTES
            or not hmac.compare_digest(token_headers[0], config.token)):
        raise DocumentAdminDenied()
