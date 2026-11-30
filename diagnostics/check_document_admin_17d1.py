"""Mock/unit regression + read-only integrity + credential scan. No model call."""
import hashlib
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def digest(name):
    return hashlib.sha256((ROOT/name).read_bytes()).hexdigest()


def credential_scan():
    from dotenv import dotenv_values
    values=dict(dotenv_values(ROOT/".env")) if (ROOT/".env").exists() else {}
    values.update({k:v for k,v in os.environ.items() if any(word in k.upper() for word in ("ADMIN_TOKEN","OPENAI_API_KEY"))})
    secrets={v for k,v in values.items() if v and any(word in k.upper() for word in ("KEY","TOKEN","PASSWORD","SECRET"))}
    count=0
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in (".py",".js",".cjs",".html",".css",".json",".md",".log",".txt"):
            continue
        if any(part in (".git",".venv","venv","__pycache__","node_modules") for part in path.relative_to(ROOT).parts):
            continue
        count+=1
        body=path.read_bytes()
        assert not any(v.encode("utf-8") in body or v.encode("utf-16le") in body for v in secrets), "Configured secret outside environment; inspect locally without printing its value."
    frontend=(ROOT/"frontend/documents.js").read_text(encoding="utf-8")
    assert "localStorage" not in frontend and "sessionStorage" not in frontend
    assert ".env" in (ROOT/".gitignore").read_text().splitlines()
    return {"configured_values_scanned":bool(secrets),"text_files_scanned":count,"configured_secret_matches":0,
            "frontend_persistent_token_storage":False,"env_ignore_rule_present":True}


def integrity():
    before=read("diagnostics/document_admin_preflight_17d1.json")["files"]
    delta=read("diagnostics/document_admin_delta_17d1.json")["files"]
    expected_names={"api.py","security.py","document_admin.py",*(str(Path("frontend")/n) for n in ("documents.js","index.html","style.css"))}
    assert set(delta)==expected_names
    assert all(before.get(n)==v["before"] and digest(n)==v["after"] for n,v in delta.items())
    changed_tests={"test_api.py","test_twohop_expansion.py","test_document_upload.py","test_security_17d.py","test_frontend_history.cjs","test_frontend_documents.cjs"}
    protected={n:h for n,h in before.items() if n not in set(delta)|changed_tests and Path(n).parts[0]!="chroma_data"}
    runner=importlib.import_module("diagnostics.16f_b.evaluate")
    frozen,state=read("corpus_twohop_manifest_16f_b.json"),read("corpus_twohop_preflight_16f_b.json")
    checks=runner.integrity(runner.baseline.rag_chat.buka_collection(),state,frozen)
    del checks["foundation"],checks["tests"]
    expected={n:before[n] for n in runner.baseline.foundation_hashes() if n in before}
    expected.update({n:v["after"] for n,v in delta.items()})
    checks.update(only_authorized_document_admin_delta=runner.baseline.foundation_hashes()==expected,
        all_other_preexisting_files_identical=all(digest(n)==h for n,h in protected.items()),
        adaptive_budget_helper_identical=digest("generation_context.py")==before["generation_context.py"],
        official_17c1_result_identical=digest("evaluation_v2_result_17c1_adaptive_budget.json")==before["evaluation_v2_result_17c1_adaptive_budget.json"])
    assert all(checks.values()),checks
    return {"checks":checks,"production_delta":delta,"knowledge_base":frozen["knowledge_base"],
            "physical_database_delta":{n:{"before":h,"after":digest(n)} for n,h in before.items() if Path(n).parts[0]=="chroma_data" and digest(n)!=h}}


def main():
    if sys.argv[1:]==["--integrity-only"]:
        result=read("diagnostics/document_admin_validation_17d1.json")
    else:
        assert not sys.argv[1:]
        commands=[[sys.executable,"-m","unittest","discover","-q"],
                  ["node","--test","test_frontend_history.cjs","test_frontend_documents.cjs"],
                  [sys.executable,"diagnostics/test_json_transport_candidate.py"]]
        outcomes=[]
        with (ROOT/".qa_document_admin_17d1_final.log").open("w",encoding="utf-8") as log:
            for command in commands:
                completed=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
                outcomes.append({"command":command,"exit_code":completed.returncode})
                print(f"{command[1]}: exit={completed.returncode}",flush=True)
        assert all(c["exit_code"]==0 for c in outcomes)
        result={"stage":"17D-1","commands":outcomes,"live_ai_calls":0,"benchmarks_run":0}
    result.update(integrity())
    result["credential_scan"]=credential_scan()
    # No serialized config object contains the administrator secret.
    (ROOT/"diagnostics/document_admin_validation_17d1.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"checks":result["checks"],"configured_secret_matches":0},indent=2))


if __name__=="__main__":
    main()
