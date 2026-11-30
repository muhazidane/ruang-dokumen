"""Record the authorized asset hashes and run existing offline test suites."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
before = json.loads((ROOT / "diagnostics/frontend_polish_17f_b_before.json").read_text())["files"]
files = {
    str(Path("frontend") / name): {
        "before": before["frontend/" + name],
        "after": hashlib.sha256((ROOT / "frontend" / name).read_bytes()).hexdigest(),
    }
    for name in ("index.html", "style.css", "app.js", "documents.js")
}
(ROOT / "diagnostics/frontend_polish_delta_17f_b.json").write_text(
    json.dumps({"stage": "17F-B", "scope": "frontend polish only; no backend/RAG change", "files": files}, indent=2) + "\n",
    encoding="utf-8",
)
commands = {
    "regression": [sys.executable, "-m", "unittest", "discover", "-v"],
    "frontend": ["node", "--test", "test_frontend_history.cjs", "test_frontend_documents.cjs"],
    "transport": [sys.executable, "diagnostics/test_json_transport_candidate.py"],
}
results = []
for name, command in commands.items():
    with (ROOT / f"diagnostics/frontend_polish_17f_b_{name}.log").open("w", encoding="utf-8") as log:
        done = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, encoding="utf-8")
    results.append({"suite": name, "command": command, "exit_code": done.returncode})
    print(name, done.returncode, flush=True)
(ROOT / "diagnostics/frontend_polish_17f_b_test_runs.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
assert all(row["exit_code"] == 0 for row in results)
