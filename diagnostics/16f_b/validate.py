"""All tests first; freeze new manifest only after successful tests/integrity."""
import json
import importlib
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
experiment=importlib.import_module("diagnostics.16f_b.evaluate")

frozen=experiment.build_manifest()
state=experiment.read(experiment.STATE)
collection=experiment.baseline.rag_chat.buka_collection()
checks=experiment.integrity(collection,state,frozen)
assert all(checks.values()),checks
receipt=ROOT/"corpus_twohop_tests_16f_b.json"
if "--freeze" not in sys.argv:
    commands=[[sys.executable,"-m","unittest","discover","-q"],
              ["node","--test","test_frontend_history.cjs","test_frontend_documents.cjs"],
              [sys.executable,"diagnostics/test_json_transport_candidate.py"]]
    outcomes=[]
    with (ROOT/".qa_16f_b_tests.log").open("w",encoding="utf-8") as log:
        for command in commands:
            print("Running:"," ".join(command),flush=True)
            result=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
            outcomes.append({"command":command,"exit_code":result.returncode})
            print("Exit:",result.returncode,flush=True)
    after=experiment.integrity(collection,state,frozen)
    experiment.dump(receipt,{"commands":outcomes,"integrity_before":checks,"integrity_after":after,"frozen_inputs":frozen})
    assert all(x["exit_code"]==0 for x in outcomes) and all(after.values()),"Tests/integrity failed."
    print("All test commands passed; ready to freeze.")
else:
    result=experiment.read(receipt)
    assert result["frozen_inputs"]==frozen
    assert all(x["exit_code"]==0 for x in result["commands"]) and all(result["integrity_after"].values())
    with experiment.MANIFEST.open("x",encoding="utf-8") as stream:
        json.dump(frozen,stream,ensure_ascii=False,indent=2)
    print("New manifest frozen; only context_expansion.py runtime delta; no live calls sent.")
