"""Full Qwen + same-page ±2, original 55-case runner/scorer. One frozen run."""
import argparse
import json
import sys
import urllib.request
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import corpus_migration as migration
import evaluate_v2 as baseline
import evaluate_16d as comparison
import llm_provider
from embedder import buat_embedding
from knowledge_catalog import buat_catalog

STATE=ROOT/"corpus_twohop_preflight_16f_b.json"
MANIFEST=ROOT/"corpus_twohop_manifest_16f_b.json"
OUTPUT=ROOT/"evaluation_v2_result_16f_b_twohop.json"
LOCAL_PREFLIGHT=ROOT/"corpus_twohop_local_preflight_16f_b.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path,value):
    temp=path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(path)


def integrity(collection,state,frozen):
    _,expected=migration.scan_documents(ROOT/"documents",10)
    return {"database":migration.snapshot(collection,expected)==state["knowledge_base"],
        "pdfs":baseline.pdf_hashes()==state["pdf_hashes"],
        "historical_files":{name:migration.digest(ROOT/name) for name in state["protected"]}==state["protected"],
        "backups":{name:migration.tree_hashes(ROOT/name) for name in state["backups"]}==state["backups"],
        "foundation":baseline.foundation_hashes()==frozen["foundation_sha256"],
        "tests":{name:migration.digest(ROOT/name) for name in frozen["test_sha256"]}==frozen["test_sha256"],
        "harness":{name:migration.digest(ROOT/name) for name in frozen["harness_sha256"]}==frozen["harness_sha256"],
        "dataset":migration.digest(baseline.DATASET)==state["dataset_sha256"],
        "scorer":migration.digest(Path(baseline.__file__))==state["scorer_sha256"]}


def build_manifest():
    state=read(STATE)
    current=baseline.foundation_hashes()
    changed=[name for name in set(current)|set(state["foundation_before"]) if current.get(name)!=state["foundation_before"].get(name)]
    if changed!=["context_expansion.py"] or current["context_expansion.py"]!=state["context_expansion_after_sha256"]:
        raise ValueError("Runtime delta must be exactly the authorized context_expansion.py edit.")
    # Against 16C, the only non-adapter runtime delta must be expansion.
    old=read(ROOT/"corpus_full_luna_preflight_16e.json")["pipeline_before"]
    ignored={"rag_chat.py","llm_provider.py","context_expansion.py"}
    if {k:v for k,v in migration.pipeline_hashes().items() if k not in ignored}!={k:v for k,v in old.items() if k not in ignored}:
        raise ValueError("Non-expansion baseline pipeline changed.")
    if llm_provider.ACTIVE_GENERATOR.get() is not None or baseline.rag_chat.MODEL_JAWABAN!="qwen3:4b-instruct":
        raise ValueError("Full Qwen required; provider override/model mismatch.")
    return {"stage":"16F-B","baseline":"16C","mode":"full_qwen_twohop",
        "foundation_sha256":current,"dataset_sha256":state["dataset_sha256"],"scorer_sha256":state["scorer_sha256"],
        "test_sha256":{p.name:migration.digest(p) for p in sorted(ROOT.glob("test*.py"))},
        "harness_sha256":{str(p.relative_to(ROOT)):migration.digest(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
        "preflight_snapshot_sha256":migration.digest(STATE),"knowledge_base":state["knowledge_base"],"pdf_hashes":state["pdf_hashes"],
        "components":{key:"qwen3:4b-instruct" for key in ("rewriter","generator","revision","verifier","evidence")},
        "embedding_model":"qwen3-embedding:0.6b","embedding_dimension":1024,"top_k":3,
        "temperature":0,"think":False,"budgets":{"rewriter":256,"generation":[256,384,512],"verifier":192,"evidence":256},
        "expansion":{"offsets":[1,-1,2,-2],"same_file":True,"same_page":True,"max_chunks":16,"max_characters":10000},
        "excerpt_length":350,"historical_files_sha256":state["protected"]}


def technical_failure(trace,calls):
    # Output length/model validation failures remain scored quality failures.
    return (trace["http_status"] in (503,504) or
            (trace["http_status"]==502 and str(trace["response"].get("detail","")).startswith("Ollama gagal")) or
            any(row.get("transport_error") for row in calls))


@contextmanager
def observe_local_calls(receipts):
    original=baseline.rag_chat.urlopen
    def observed(request,*args,**kwargs):
        payload=json.loads(request.data)
        if request.full_url!="http://localhost:11434/api/generate" or payload["model"]!="qwen3:4b-instruct":
            raise AssertionError("Benchmark forbids non-local/non-Qwen generation.")
        row={"phase":baseline.rag_chat.GENERATION_PHASE.get(),"model":payload["model"],
             "num_predict":payload["options"]["num_predict"],"temperature":payload["options"]["temperature"],"think":payload["think"]}
        assert row["temperature"]==0 and row["think"] is False
        receipts.append(row)
        try:
            response=original(request,*args,**kwargs)
        except (OSError,ValueError) as error:
            row["transport_error"]=type(error).__name__
            raise
        class Receipt:
            def __enter__(self):
                response.__enter__()
                return self
            def __exit__(self,*exc):
                return response.__exit__(*exc)
            def read(self,*read_args,**read_kwargs):
                try:
                    body=response.read(*read_args,**read_kwargs)
                except OSError as error:
                    row["transport_error"]=type(error).__name__
                    raise
                result=json.loads(body)
                row.update({key:result.get(key) for key in ("model","done_reason","eval_count","prompt_eval_count","total_duration")})
                return body
        return Receipt()
    with llm_provider.generation_provider(None), patch.object(llm_provider.OpenAIProvider,"generate",side_effect=AssertionError("No OpenAI/Luna allowed")), patch.object(baseline.rag_chat,"urlopen",observed):
        yield


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--resume",action="store_true")
    args=parser.parse_args(argv)
    if not args.live:
        print("No benchmark calls; --live required.")
        return 2
    if OUTPUT.exists() and not args.resume:
        print("Result exists; no overwrite or fresh rerun.")
        return 2
    frozen=read(MANIFEST)
    if build_manifest()!=frozen:
        raise ValueError("Frozen configuration changed; STOP.")
    state=read(STATE)
    collection=baseline.rag_chat.buka_collection()
    if not all(integrity(collection,state,frozen).values()):
        raise ValueError("Pre-run integrity failed.")
    dataset=baseline.load_dataset()
    assert len(dataset["cases"])==55
    report=read(OUTPUT) if OUTPUT.exists() else {"stage":"16F-B","mode":"full_qwen_twohop","status":"running","started_at":now(),
        "frozen":frozen,"rubric":dataset["rubric"],"metric_definitions":baseline.METRIC_DEFINITIONS,
        "catalog":buat_catalog(collection),"category_counts":dict(Counter(c["category"] for c in dataset["cases"])),
        "cases":[],"local_requests":[],"limitations":dataset["limitations"]}
    assert report["frozen"]==frozen
    if report["status"] in ("complete","integrity_failed","aborted_preflight"):
        print("Terminal status; no further benchmark calls.")
        return 2
    assert [x["id"] for x in report["cases"]]==[x["id"] for x in dataset["cases"][:len(report["cases"])]]
    calls=report["local_requests"]
    def save():
        report.update(total=len(report["cases"]),passed=sum(x["score"]["passed"] for x in report["cases"]),metrics=baseline.summarize(report["cases"]))
        report["failed"]=report["total"]-report["passed"]
        dump(OUTPUT,report)
    indexed=collection.get(include=["documents","metadatas"])
    rows=[{"id":key,**indexed["metadatas"][i],"text":indexed["documents"][i]} for i,key in enumerate(indexed["ids"])]
    locations={key:[r for r in rows if r["source_file"] in f["allowed_sources"] and baseline.matches(r["text"],f["patterns"])] for key,f in dataset["facts"].items()}
    try:
        with observe_local_calls(calls):
            if not report.get("preflight",{}).get("passed"):
                with urllib.request.urlopen("http://localhost:11434/api/tags",timeout=10) as response:
                    models=json.load(response)
                selected={x["name"]:x["digest"] for x in models["models"] if x["name"] in ("qwen3:4b-instruct","qwen3-embedding:0.6b")}
                assert len(selected)==2
                assert len(buat_embedding("Pemeriksaan kesiapan embedding lokal."))==1024
                budget=baseline.rag_chat.GENERATION_BUDGET.set(32)
                phase=baseline.rag_chat.GENERATION_PHASE.set("preflight")
                try:
                    answer=baseline.rag_chat.minta_generation("","Balas hanya dengan kata: OK")
                finally:
                    baseline.rag_chat.GENERATION_BUDGET.reset(budget)
                    baseline.rag_chat.GENERATION_PHASE.reset(phase)
                if answer!="OK":
                    report.update(status="aborted_preflight",error="Qwen preflight did not return exactly OK.")
                    return 2
                report["preflight"]={"passed":True,"finished_at":now(),"model_digests":selected,"output":answer,"request":dict(calls[-1])}
                dump(LOCAL_PREFLIGHT,report["preflight"])
                save()
                print("Preflight OK | Full Qwen | same-page ±2",flush=True)
            report["status"]="running"
            for case in dataset["cases"][len(report["cases"]):]:
                print(f"[{case['id']}] {case['question']}",flush=True)
                start=len(calls)
                trace=baseline.run_case(case,collection)
                current=calls[start:]
                for call in current:
                    call["case_id"]=case["id"]
                trace["local_requests"]=current
                if technical_failure(trace,current):
                    report.update(status="incomplete_local_runtime",incomplete_case={"id":case["id"],"trace":trace})
                    print("Technical local runtime failure; STOP, case remains pending.",flush=True)
                    return 2
                score=baseline.score_case(case,trace["response"],trace,dataset["facts"],report["catalog"])
                report["cases"].append({"id":case["id"],"category":case["category"],"question":case["question"],"trace":trace,"score":score,
                    "suspected_failure_layers":baseline.suspected_layers(case,score,trace,dataset["facts"],locations)})
                report.pop("incomplete_case",None)
                save()
                print(f"  {'PASS' if score['passed'] else 'FAIL'} | {score['failed_checks']} | {trace['elapsed_seconds']}s",flush=True)
            report.update(status="complete",finished_at=now(),comparison=comparison.case_delta(read(ROOT/"evaluation_v2_result_16c.json"),report))
            save()
            print(f"16F-B {report['passed']}/55 | 16C 33/55",flush=True)
    except (OSError,ValueError) as error:
        report.update(status="incomplete_local_runtime" if report.get("preflight",{}).get("passed") else "aborted_preflight",
                      error_type=type(error).__name__)
        print(f"Local runtime/evaluator exception ({type(error).__name__}); STOP without scoring a missing case.",flush=True)
        return 2
    finally:
        report["integrity"]=integrity(collection,state,frozen)
        report["integrity_unchanged"]=all(report["integrity"].values())
        if not report["integrity_unchanged"]:
            report["status"]="integrity_failed"
        save()
    return 1 if report["failed"] else 0


if __name__=="__main__":
    raise SystemExit(main())
