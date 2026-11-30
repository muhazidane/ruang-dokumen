"""Retain outage attempts separately; they never reached an LLM or retrieval."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
path = ROOT / "evaluation_v2_result_16e_full_luna.json"
report = json.loads(path.read_text(encoding="utf-8"))
assert 1 <= len(report["cases"]) <= 5
assert [row["id"] for row in report["cases"]] == [f"SF{i:02}" for i in range(1, len(report["cases"]) + 1)]
for row in report["cases"]:
    trace = row["trace"]
    assert trace["response"] == {"detail": "Ollama tidak dapat dihubungi. Pastikan Ollama aktif di localhost:11434."}
    assert not trace["openai_requests"]
assert len(report["openai_requests"]) == 3
archive = ROOT / "diagnostics" / "local_outage_16e_20261021.json"
with archive.open("x", encoding="utf-8") as stream:
    json.dump(report, stream, ensure_ascii=False, indent=2)
count = len(report["cases"])
report.update(cases=[], total=0, passed=0, failed=0, metrics={},
              status="incomplete_local_dependency", error=f"Ollama was unavailable before retrieval; {count} infrastructure attempts archived, not model scores.")
path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"Archived {count} local-service outages; 55 cases pending; no additional OpenAI requests.")
