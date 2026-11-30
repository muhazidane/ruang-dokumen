"""Read-only audit: metadata/GET only, never imports the app or Chroma."""
import ast
import hashlib
import json
import os
import platform
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    return {"exit_code": result.returncode, "stdout": result.stdout.strip(),
            "stderr": result.stderr.strip()}


def size(path):
    files = [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
    return {"files": len(files), "bytes": sum(p.stat().st_size for p in files)}


def main():
    evidence = {"utc": datetime.now(timezone.utc).isoformat(), "python": sys.version,
                "platform": platform.platform(), "live_ai_calls": 0, "benchmarks_run": 0}
    hardware = """$ErrorActionPreference='Stop'; @{
computer=(Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory,NumberOfLogicalProcessors);
cpu=(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors);
gpu=(Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM);
listeners=@(Get-NetTCPConnection -State Listen | Where-Object LocalPort -In 11434,8000,8879,443,80 | Select-Object LocalAddress,LocalPort,OwningProcess);
disks=@(Get-PSDrive -PSProvider FileSystem | Select-Object Name,Used,Free)
} | ConvertTo-Json -Depth 5"""
    evidence["hardware"] = command(["powershell", "-NoProfile", "-Command", hardware])
    evidence["nvidia_smi"] = command(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader"])
    evidence["ollama_get"] = {}
    for endpoint in ("version", "tags", "ps"):
        try:
            with urlopen("http://localhost:11434/api/" + endpoint, timeout=3) as response:
                evidence["ollama_get"][endpoint] = {"status": response.status, "data": json.load(response)}
        except Exception as error:
            evidence["ollama_get"][endpoint] = {"error_type": type(error).__name__, "available": False}
    evidence["sizes"] = {name: size(ROOT / name) for name in ("documents", "chroma_data", "frontend", "diagnostics")}
    model_root = Path(os.environ.get("OLLAMA_MODELS", str(Path.home() / ".ollama/models")))
    evidence["model_storage"] = {"default_or_shell_override_exists": model_root.is_dir()}
    if model_root.is_dir():
        evidence["model_storage"].update(size(model_root))
        manifests = []
        for path in sorted((model_root / "manifests").rglob("*")):
            if not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            blobs = [data["config"], *data["layers"]]
            manifests.append({"name": path.relative_to(model_root / "manifests").as_posix(),
                              "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                              "referenced_bytes": sum(blob["size"] for blob in blobs),
                              "all_blob_sizes_match": all(
                                  (model_root / "blobs" / blob["digest"].replace(":", "-")).is_file()
                                  and (model_root / "blobs" / blob["digest"].replace(":", "-")).stat().st_size == blob["size"]
                                  for blob in blobs),
                              "manifest": data})
        evidence["model_storage"]["manifests"] = manifests
    names = ("DOCUMENT_ADMIN_TOKEN", "ALLOWED_ORIGINS", "OPENAI_API_KEY", "OPENAI_MODEL", "RAG_DEBUG",
             "OLLAMA_HOST", "OLLAMA_MODELS", "OLLAMA_NUM_PARALLEL", "OLLAMA_MAX_LOADED_MODELS",
             "OLLAMA_CONTEXT_LENGTH", "OLLAMA_MAX_QUEUE", "OLLAMA_KEEP_ALIVE")
    evidence["shell_env_presence_only"] = {name: bool(os.environ.get(name)) for name in names}
    # Report names/presence only. Never save secret values or dotenv comments.
    env = ROOT / ".env"
    evidence["dotenv_variables"] = []
    if env.is_file():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                evidence["dotenv_variables"].append({"name": key.strip(), "nonempty": bool(value.strip())})
    modules = {p.stem: p for p in ROOT.glob("*.py")}
    pending, seen = ["api"], set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        for node in ast.walk(ast.parse(modules[name].read_text(encoding="utf-8-sig"))):
            deps = [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module else (
                [alias.name.split(".")[0] for alias in node.names] if isinstance(node, ast.Import) else [])
            pending.extend(dep for dep in deps if dep in modules and dep not in seen)
    evidence["runtime_local_import_closure"] = sorted(seen)
    before = json.loads((ROOT / "diagnostics/deployment_audit_17e_a_before.json").read_text())
    evidence["preexisting_size_excluding_env_cache"] = {"files": len(before["files"]),
        "bytes": sum(v["bytes"] for v in before["files"].values())}
    receipt = json.loads((ROOT / "diagnostics/document_admin_validation_17d1.json").read_text())
    evidence["last_17d1_db_physical_match"] = {
        key: hashlib.sha256((ROOT / key).read_bytes()).hexdigest() == value["after"]
        for key, value in receipt["physical_database_delta"].items()}
    evidence["last_verified_knowledge_base"] = receipt["knowledge_base"]
    evidence["historical_tests_not_rerun"] = receipt["automated_tests"]
    analysis = json.loads((ROOT / "diagnostics/adaptive_budget_analysis_17c1.json").read_text())
    evidence["historical_analysis_keys"] = list(analysis)
    for key in ("baseline", "expanded"):
        if key in analysis:
            evidence["historical_" + key] = analysis[key]
    evaluation = json.loads((ROOT / "evaluation_v2_result_17c1_adaptive_budget.json").read_text())
    evidence["historical_17c1_metadata"] = {k: evaluation.get(k) for k in ("status", "started_at", "finished_at", "total", "passed", "failed", "statistics")}
    evidence["historical_case_sample_keys"] = list(evaluation["cases"][0])
    evidence["historical_local_request_sample_keys"] = list(evaluation["local_requests"][0])
    import collections
    import statistics
    evidence["historical_phase_latency_seconds"] = {}
    evidence["historical_request_counts"] = dict(collections.Counter(x["phase"] for x in evaluation["local_requests"]))
    for phase in evidence["historical_request_counts"]:
        values = [x["elapsed_seconds"] for x in evaluation["local_requests"] if x["phase"] == phase]
        evidence["historical_phase_latency_seconds"][phase] = {
            "n": len(values), "mean": statistics.mean(values), "median": statistics.median(values), "max": max(values)}
    out = ROOT / "diagnostics/deployment_audit_17e_a_evidence.json"
    out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in evidence.items() if k not in
        ("last_verified_knowledge_base",) and not k.startswith("historical_") and k != "model_storage"}, indent=2))
    print("model_manifest_names", [m["name"] for m in evidence["model_storage"].get("manifests", [])])
    print("model_storage_bytes", evidence["model_storage"].get("bytes"))
    print("history_keys", evidence["historical_analysis_keys"])
    print("request_keys", evidence["historical_local_request_sample_keys"])


def validate():
    """Only compare bytes; no app/DB imports or requests."""
    import re
    before = json.loads((ROOT / "diagnostics/deployment_audit_17e_a_before.json").read_text())
    changed, missing = [], []
    for name, original in before["files"].items():
        path = ROOT / name
        if not path.is_file():
            missing.append(name)
        elif hashlib.sha256(path.read_bytes()).hexdigest() != original["sha256"]:
            changed.append(name)
    env = ROOT / ".env"
    secret_file_unchanged = (env.is_file() == before["secret_file"]["exists"] and
        (hashlib.sha256(env.read_bytes()).hexdigest() if env.is_file() else None) == before["secret_file"]["sha256"])
    report = ROOT / "DEPLOYMENT_READINESS_AUDIT_17E_A.md"
    headings = [int(x) for x in re.findall(r"^## (\d+)\.", report.read_text(encoding="utf-8"), re.M)]
    artifact_paths = [report, *sorted((ROOT / "diagnostics").glob("deployment_audit_17e_a*"))]
    # Only search actual secret values locally. Output counts, never matching values.
    secrets = []
    if env.is_file():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if not line.lstrip().startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                value = value.strip().strip("\"'")
                if any(word in key.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD")) and len(value) >= 8:
                    secrets.append(value)
    secret_matches = sum(secret in path.read_text(encoding="utf-8")
                         for path in artifact_paths for secret in secrets)
    expected_new = {"DEPLOYMENT_READINESS_AUDIT_17E_A.md", *(
        "diagnostics/" + name for name in ("deployment_audit_17e_a.py", "deployment_audit_17e_a_before.json",
        "deployment_audit_17e_a_evidence.json", "deployment_audit_17e_a_validation.json"))}
    now = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file()
           and p.name != ".env" and not any(x in {"__pycache__", ".git", "node_modules"} for x in p.relative_to(ROOT).parts)}
    added = sorted(now - set(before["files"]))
    checks = {"all_preexisting_files_identical": not changed and not missing,
              "env_unchanged": secret_file_unchanged, "report_30_sections": headings == list(range(1, 31)),
              "no_configured_secrets_in_audit_artifacts": secret_matches == 0,
              "only_expected_audit_files_added": set(added) <= expected_new}
    result = {"stage": "17E-A", "utc": datetime.now(timezone.utc).isoformat(),
              "preexisting_files_compared": len(before["files"]), "changed": changed, "missing": missing,
              "added_audit_files_at_validation": added, "checks": checks, "configured_secret_matches": secret_matches,
              "audit_artifact_hashes_excluding_this_receipt": {
                  p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in artifact_paths if p.name != "deployment_audit_17e_a_validation.json"},
              "active_chroma_files_compared": sum(x.startswith("chroma_data/") for x in before["files"]),
              "active_pdf_files_compared": sum(x.startswith("documents/") for x in before["files"]),
              "live_ai_calls": 0, "benchmarks_run": 0, "regression_tests_rerun": False,
              "limitations": ["No SDK/database connection; logical fingerprint inherited from verified 17D-1 receipt.",
                              "Cache, OS metadata and external model blobs are outside before/after hash scope.",
                              "No Git repository; source integrity established by file hashes."]}
    out = ROOT / "diagnostics/deployment_audit_17e_a_validation.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not all(checks.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    validate() if "--validate" in sys.argv else main()
