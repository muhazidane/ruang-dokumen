"""Record exact authorized frontend hashes and run all offline regression suites."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
before = json.loads((ROOT / "diagnostics/explainability_17f_d_before.json").read_text())["files"]
files = {
    str(Path("frontend") / name): {
        "before": before.get("frontend/" + name),
        "after": hashlib.sha256((ROOT / "frontend" / name).read_bytes()).hexdigest(),
    }
    for name in ("index.html", "style.css", "app.js", "explainability.js")
}
(ROOT / "diagnostics/explainability_delta_17f_d.json").write_text(
    json.dumps({"stage": "17F-D", "scope": "read-only RAG explainability only; backend/RAG unchanged", "files": files}, indent=2) + "\n", encoding="utf-8")
commands = {
    "regression": [sys.executable, "-m", "unittest", "discover", "-v"],
    "frontend": ["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"],
    "transport": [sys.executable, "diagnostics/test_json_transport_candidate.py"],
}
results = []
for name, command in commands.items():
    with (ROOT / f"diagnostics/explainability_17f_d_{name}.log").open("w", encoding="utf-8") as log:
        done = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, encoding="utf-8")
    results.append({"suite": name, "command": command, "exit_code": done.returncode})
    print(name, done.returncode, flush=True)
(ROOT / "diagnostics/explainability_17f_d_test_runs.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
assert all(row["exit_code"] == 0 for row in results)
