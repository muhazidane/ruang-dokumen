"""Archive the zero-case failed run before the explicitly authorized fresh run."""
import json
import shutil
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
archive = ROOT / "diagnostics" / "16e_failed_transport_20261021"
archive.mkdir(exist_ok=False)
output = ROOT / "evaluation_v2_result_16e_full_luna.json"
report = json.loads(output.read_text(encoding="utf-8"))
assert report["total"] == 0 and report["cases"] == []
names = [output.name, "corpus_full_luna_evaluation_manifest_16e.json",
         "corpus_full_luna_preflight_16e.json", "evaluation_v2_review_16e_full_luna.json",
         "MODEL_CEILING_16E.md", "corpus_full_luna_test_integrity_16e.json",
         "llm_provider.py", "test_full_luna.py", ".qa_16e_tests.log", ".qa_16e_evaluation.log"]
hashes = {}
for name in names:
    source = ROOT / name
    assert source.resolve().parent == ROOT.resolve()
    shutil.copy2(source, archive / name)
    hashes[name] = sha256(source.read_bytes()).hexdigest()
for name in (output.name, "corpus_full_luna_evaluation_manifest_16e.json"):
    # Verified copies remain as diagnostic artifacts; fresh runner must not reuse them.
    source = ROOT / name
    assert sha256((archive / name).read_bytes()).hexdigest() == hashes[name]
    source.unlink()
(archive / "archive_sha256.json").write_text(json.dumps(hashes, indent=2), encoding="utf-8")
print("Archived zero-case failed run; fresh result and manifest paths are available.")
