"""Read-only delta audit of saved runs. No embedding, generation or scorer calls."""
import json
import sys
import types
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import context_expansion
import evaluate_v2 as baseline
import corpus_migration as migration
from generation_context import context_bertopik
from retriever import buka_collection


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def build():
    new=read("evaluation_v2_result_16f_b_twohop.json")
    old=read("evaluation_v2_result_16c.json")
    old_by_id={r["id"]:r for r in old["cases"]}
    dataset=read("evaluation_v2_cases.json")
    gold={r["id"]:r for r in dataset["cases"]}
    collection=buka_collection()
    data=collection.get(include=["documents","metadatas"])
    records={key:{"id":key,"text":data["documents"][i],"metadata":data["metadatas"][i]} for i,key in enumerate(data["ids"])}
    class Snapshot:
        def get(self,ids,include):
            selected=[records[key] for key in reversed(ids) if key in records]
            return {"ids":[r["id"] for r in selected],"documents":[r["text"] for r in selected],"metadatas":[r["metadata"] for r in selected]}
        def query(self,*args,**kwargs):
            raise AssertionError("No semantic queries allowed in offline audit.")
    module=types.ModuleType("old_onehop_readonly")
    source=(ROOT/"diagnostics/16f_b/context_expansion_before.py").read_text(encoding="utf-8")
    exec(compile(source,"<frozen-onehop>","exec"),module.__dict__)
    rows=[]
    for row in new["cases"]:
        oldrow=old_by_id[row["id"]]
        a,b=oldrow["trace"],row["trace"]
        before=[x["id"] for x in a.get("context_rows",[])]
        after=[x["id"] for x in b.get("context_rows",[])]
        primary_before=[x["id"] for x in a.get("primary_rows",[])]
        primary_after=[x["id"] for x in b.get("primary_rows",[])]
        original_for_new=[]
        controlled_added=[]
        membership_changes=[]
        origins={}
        if primary_after:
            p={"ids":[primary_after],"documents":[[x["text"] for x in b["primary_rows"]]],
               "metadatas":[[{k:v for k,v in x.items() if k not in ("id","text")} for x in b["primary_rows"]]],
               "distances":[[None for _ in primary_after]]}
            one=module.perluas_context(Snapshot(),p)
            two=context_expansion.perluas_context(Snapshot(),p)
            assert two["ids"][0]==after, row["id"]
            original_for_new=one["ids"][0]
            assert original_for_new==before, (row["id"], "Frozen one-hop must reproduce 16C context exactly.")
            assert set(original_for_new)<=set(after)
            controlled_added=[key for key in after if key not in original_for_new]
            for i,key in enumerate(two["ids"][0]):
                origins[key]={"origin":two["origins"][0][i],"parent_ids":two["parent_ids"][0][i]}
            if b.get("route",{}).get("query_type")=="multi_topic":
                trace=[{"primary_ids":q["ids"][0]} for q in b["queries"]]
                standalone=b["query_context"]["standalone_query"]
                _,one_groups=context_bertopik(one,b["route"],trace,standalone)
                _,two_groups=context_bertopik(two,b["route"],trace,standalone)
                for left,right in zip(one_groups,two_groups):
                    changed_existing=[key for key in right["chunk_ids"] if key in original_for_new and key not in left["chunk_ids"]]
                    if changed_existing:
                        membership_changes.append({"topic":right["topic"],"existing_chunks_newly_assigned":changed_existing})
        facts={}
        for key in gold[row["id"]]["required_facts"]:
            fact=dataset["facts"][key]
            facts[key]={"description":fact["description"],"allowed_sources":fact["allowed_sources"],
                "old_context_regex":oldrow["score"]["details"].get("context_fact_hits",{}).get(key),
                "new_context_regex":row["score"]["details"].get("context_fact_hits",{}).get(key),
                "old_answer_regex":oldrow["score"]["details"].get("answer_fact_hits",{}).get(key),
                "new_answer_regex":row["score"]["details"].get("answer_fact_hits",{}).get(key),
                "support_in_twohop_added_chunks":[record_id for record_id in controlled_added if records[record_id]["metadata"]["source_file"] in fact["allowed_sources"] and baseline.matches(records[record_id]["text"],fact["patterns"])]}
        oldanswer=a["response"].get("answer","")
        newanswer=b["response"].get("answer","")
        oldsources=a["response"].get("sources",[])
        newsources=b["response"].get("sources",[])
        oldinput=a.get("generation_context")
        newinput=b.get("generation_context")
        oldcalls=a.get("generation_calls",[])
        newcalls=b.get("generation_calls",[])
        result={"id":row["id"],"category":row["category"],"question":row["question"],
            "old_pass":oldrow["score"]["passed"],"new_pass":row["score"]["passed"],
            "old_failed_checks":oldrow["score"]["failed_checks"],"new_failed_checks":row["score"]["failed_checks"],
            "old_primary_ids":primary_before,"new_primary_ids":primary_after,"primary_equal":primary_before==primary_after,
            "old_context_ids":before,"new_context_ids":after,
            "added_context_ids":[key for key in after if key not in before],"removed_context_ids":[key for key in before if key not in after],
            "onehop_replay_on_new_primary_ids":original_for_new,"twohop_added_on_same_primary":controlled_added,
            "origins":origins,"group_membership_changes_on_existing_chunks":membership_changes,
            "generation_input_equal":None if oldinput is None or newinput is None else (a.get("generation_question"),oldinput)==(b.get("generation_question"),newinput),
            "old_answer":oldanswer,"new_answer":newanswer,"answer_changed":oldanswer!=newanswer,
            "old_answer_characters":len(oldanswer),"new_answer_characters":len(newanswer),
            "old_sources":oldsources,"new_sources":newsources,"citation_changed":oldsources!=newsources,
            "old_verification":a.get("verification"),"new_verification":b.get("verification"),
            "old_calls":oldcalls,"new_calls":newcalls,"new_local_requests":b.get("local_requests",[]),
            "new_http_status":b["http_status"],"new_error":b["response"].get("detail"),
            "old_citation":a.get("pipeline_result",{}).get("citation"),"new_citation":b.get("pipeline_result",{}).get("citation"),
            "facts":facts,
            "old_context_characters":sum(len(x["text"]) for x in a.get("context_rows",[])),
            "new_context_characters":sum(len(x["text"]) for x in b.get("context_rows",[]))}
        result["changed"]=any((result["old_pass"]!=result["new_pass"],before!=after,result["answer_changed"],result["citation_changed"],result["generation_input_equal"] is False))
        rows.append(result)
    output={"stage":"16F-B","run_status":new["status"],"cases_completed":new["total"],"rows":rows,"records":records,"model_calls_in_audit":0,"queries_in_audit":0}
    (ROOT/"diagnostics/context_delta_16f_b.json").write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding="utf-8")
    return output


def short(key):
    file,page,chunk=key.split("|")
    return f"{file[:2]}:{page}:{chunk}"


if __name__=="__main__":
    data=build()
    requested=set(sys.argv[1:])
    for row in data["rows"]:
        if requested and row["id"] not in requested:
            continue
        print(json.dumps({"id":row["id"],"pass":[row["old_pass"],row["new_pass"]],"failed":row["new_failed_checks"],
            "added":[short(key) for key in row["twohop_added_on_same_primary"]],"primary_same":row["primary_equal"],"input_same":row["generation_input_equal"],
            "old_answer":row["old_answer"],"new_answer":row["new_answer"],
            "new_citations":[{"id":short(s["evidence_id"]),"excerpt":s["excerpt"]} for s in row["new_sources"] if s.get("evidence_id")],
            "new_verifier":{k:(row["new_verification"] or {}).get(k) for k in ("verifier_verdict","missing_points","revision_used","error")},
            "new_facts_in_context":[key for key,f in row["facts"].items() if not f["old_context_regex"] and f["new_context_regex"]]},ensure_ascii=False))
