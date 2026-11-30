"""Snapshot before the sole authorized runtime edit; never ingest or query."""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import evaluate_v2 as baseline
import corpus_migration as migration

path=ROOT/"corpus_twohop_preflight_16f_b.json"
assert not path.exists(), "Preflight already exists; do not overwrite."
old=json.loads((ROOT/"corpus_full_luna_preflight_16e.json").read_text(encoding="utf-8"))
official=json.loads((ROOT/"evaluation_v2_result_16e_full_luna.json").read_text(encoding="utf-8"))
assert baseline.foundation_hashes()==official["frozen"]["foundation_sha256"]
files,expected=migration.scan_documents(ROOT/"documents",10)
state=migration.snapshot(baseline.rag_chat.buka_collection(),expected)
assert state==old["before"]
assert baseline.pdf_hashes()==old["pdf_hashes"]
protected=[p for p in ROOT.iterdir() if p.is_file() and p.suffix in (".json",".md")]
protected += [ROOT/".env"]
copy=Path(__file__).with_name("context_expansion_before.py")
assert not copy.exists()
shutil.copy2(ROOT/"context_expansion.py",copy)
report={"stage":"16F-B","baseline":"16C Full Qwen 33/55", "authorized_runtime_file":"context_expansion.py",
    "foundation_before":baseline.foundation_hashes(),"pipeline_before":migration.pipeline_hashes(),
    "tests_before":{p.name:migration.digest(p) for p in ROOT.glob("test*.py")},
    "protected":{p.name:migration.digest(p) for p in protected},
    "dataset_sha256":migration.digest(baseline.DATASET),"scorer_sha256":migration.digest(Path(baseline.__file__)),
    "pdf_hashes":baseline.pdf_hashes(),"documents":files,"knowledge_base":state,
    "backups":{name:migration.tree_hashes(ROOT/name) for name in old["backups"]},
    "context_before_copy":str(copy.relative_to(ROOT)), "context_expansion_after_sha256":None}
path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print("Pre-edit snapshot saved: corpus, DB, historical results/reports, backups and original expansion.")
