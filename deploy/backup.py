"""Offline paired backup; never stops services or opens Chroma. Stdlib only."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from datetime import datetime, timezone
from uuid import uuid4


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(folder, pdf_only=False):
    if folder.is_symlink() or not folder.is_dir():
        raise ValueError("Backup source must be a real directory")
    result = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise ValueError("Symlinks are not permitted in backup sources")
        if path.is_file():
            if path.name.startswith(".env") or path.name.lower().endswith((".key", ".pem")):
                raise ValueError("Unexpected secret/config file in data directory")
            if pdf_only and (path.parent != folder or path.suffix.lower() != ".pdf"):
                raise ValueError("Documents backup requires only active PDF files, no staging artifacts")
            result[path.relative_to(folder).as_posix()] = digest(path)
        elif pdf_only and path.is_dir():
            raise ValueError("Documents staging directory found; stop all writers first")
    if not result:
        raise ValueError("Backup source is empty")
    return result


def create_backup(documents, chroma, output, *, confirmed_offline=False):
    # An explicit operator attestation is required: an in-process lock cannot
    # protect against a running service or a separate CLI. No transaction claim.
    if not confirmed_offline:
        raise ValueError("Stop the application and ALL writers, then confirm offline backup")
    documents, chroma, output = Path(documents), Path(chroma), Path(output)
    if documents.is_symlink() or chroma.is_symlink():
        raise ValueError("Use real data directories")
    documents, chroma, output = documents.resolve(), chroma.resolve(), output.resolve()
    sources = (documents, chroma)
    if (documents == chroma or documents in chroma.parents or chroma in documents.parents
            or any(output == source or source in output.parents or output in source.parents for source in sources)):
        raise ValueError("Sources and backup destination must be separate, non-nested directories")
    if not (chroma / "chroma.sqlite3").is_file():
        raise ValueError("Existing Chroma database required")
    before = {"documents": inventory(documents, True), "chroma": inventory(chroma)}
    output.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = output / ("snapshot-" + stamp + "-" + uuid4().hex[:8])
    with tempfile.TemporaryDirectory(prefix=".backup-incomplete-", dir=output) as stage:
        stage = Path(stage)
        for name, source in (("documents", documents), ("chroma", chroma)):
            shutil.copytree(source, stage / name)
            if inventory(source, name == "documents") != before[name] or inventory(stage / name, name == "documents") != before[name]:
                raise ValueError("Data changed during backup; discard snapshot and stop all writers")
        manifest = {"format": 1, "created_at": stamp, "offline_confirmed_by_operator": True,
                    "files": before, "note": "Matching PDF+Chroma copy; not an online transaction or secret/config backup."}
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        stage.rename(target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", required=True)
    parser.add_argument("--chroma", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-application-stopped", action="store_true")
    args = parser.parse_args()
    try:
        snapshot = create_backup(args.documents, args.chroma, args.output,
                                 confirmed_offline=args.confirm_application_stopped)
    except (ValueError, OSError):
        parser.exit(1, "Backup failed. Check offline state, data layout, permissions and free disk space.\n")
    print("Backup complete:", snapshot.name)
