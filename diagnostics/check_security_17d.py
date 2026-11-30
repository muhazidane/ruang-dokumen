"""Offline mock regression and read-only corpus/secret audit; no model calls."""
import hashlib
import importlib
import json
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def digest(name):
    return hashlib.sha256((ROOT/name).read_bytes()).hexdigest()


def secret_audit():
    # Never print/store values or their lengths; return only counts/check flags.
    from dotenv import dotenv_values
    env=dotenv_values(ROOT/".env") if (ROOT/".env").exists() else {}
    secrets={v for k,v in env.items() if v and any(word in k.upper() for word in ("KEY","TOKEN","PASSWORD","SECRET"))}
    findings=[]
    paths=[p for p in ROOT.rglob("*") if p.is_file() and p.suffix.lower() in (".py",".json",".md",".log",".js",".cjs",".html",".css",".txt")
           and not any(part in (".git",".venv","venv","__pycache__","node_modules") for part in p.relative_to(ROOT).parts)]
    for path in paths:
        body=path.read_bytes()
        if any(value.encode("utf-8") in body or value.encode("utf-16le") in body for value in secrets):
            findings.append(str(path.relative_to(ROOT)))
    assert not findings, "Configured secret present outside environment file; inspect locally without printing contents."
    public=list((ROOT/"frontend").glob("*"))
    assert all(b"OPENAI_API_KEY" not in p.read_bytes() for p in public if p.is_file())
    assert ".env" in (ROOT/".gitignore").read_text().splitlines()
    return {"env_ignore_rule_present":True,"frontend_key_variable_absent":True,
            "configured_secret_values_scanned":bool(secrets),"scanned_text_files":len(paths),"configured_secret_matches":0}


def main():
    before=read("diagnostics/security_preflight_17d.json")["files"]
    delta=read("diagnostics/security_delta_17d.json")["files"]
    assert set(delta)=={"api.py","security.py",str(Path("frontend")/"app.js"),str(Path("frontend")/"documents.js")}
    assert all(before.get(n)==row["before"] and digest(n)==row["after"] for n,row in delta.items())
    changed_tests={"test_api.py","test_document_upload.py","test_twohop_expansion.py","test_frontend_history.cjs","test_frontend_documents.cjs"}
    protected={n:h for n,h in before.items() if n not in set(delta)|changed_tests and Path(n).parts[0]!="chroma_data"}
    assert all(digest(n)==h for n,h in protected.items())
    commands=[[sys.executable,"-m","unittest","discover","-q"],
              ["node","--test","test_frontend_history.cjs","test_frontend_documents.cjs"],
              [sys.executable,"diagnostics/test_json_transport_candidate.py"]]
    outcomes=[]
    with (ROOT/".qa_security_17d_final.log").open("w",encoding="utf-8") as log:
        for command in commands:
            result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
            outcomes.append({"command":command,"exit_code":result.returncode})
            print(f"{command[1]}: exit={result.returncode}",flush=True)
    assert all(r["exit_code"]==0 for r in outcomes), outcomes
    runner=importlib.import_module("diagnostics.16f_b.evaluate")
    state,frozen=read("corpus_twohop_preflight_16f_b.json"),read("corpus_twohop_manifest_16f_b.json")
    checks=runner.integrity(runner.baseline.rag_chat.buka_collection(),state,frozen)
    del checks["foundation"],checks["tests"]
    expected={n:before[n] for n in runner.baseline.foundation_hashes() if n in before}
    expected.update({n:row["after"] for n,row in delta.items()})
    checks["only_authorized_http_security_delta"]=runner.baseline.foundation_hashes()==expected
    checks["all_other_preexisting_files_identical"]=all(digest(n)==h for n,h in protected.items())
    checks["adaptive_budget_helper_identical"]=digest("generation_context.py")==before["generation_context.py"]
    checks["official_17c1_result_identical"]=digest("evaluation_v2_result_17c1_adaptive_budget.json")==before["evaluation_v2_result_17c1_adaptive_budget.json"]
    assert all(checks.values()),checks
    from security import SecuritySettings
    from generation_context import ANSWER_BUDGETS
    settings=SecuritySettings.from_environment()
    result={"stage":"17D","commands":outcomes,"checks":checks,"secret_audit":secret_audit(),
        "production_delta":delta,"knowledge_base":frozen["knowledge_base"],"answer_budgets":ANSWER_BUDGETS,
        "security_defaults":{n:getattr(settings,n) for n in settings.__dataclass_fields__},
        "database_physical_delta":{n:{"before":h,"after":digest(n)} for n,h in before.items() if Path(n).parts[0]=="chroma_data" and digest(n)!=h},
        "live_ai_calls":0,"benchmarks_run":0}
    (ROOT/"diagnostics/security_validation_17d.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"all_tests_passed":True,"checks":checks,"secrets_found":0},indent=2))


if __name__=="__main__":
    main()
