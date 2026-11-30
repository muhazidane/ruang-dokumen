"""Offline documentation facts only; never imports the running RAG pipeline."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    for stage in ("16b", "16c", "16d_luna", "16e_full_luna", "16f_b_twohop", "17c1_adaptive_budget"):
        row = json.loads((ROOT / f"evaluation_v2_result_{stage}.json").read_text(encoding="utf-8"))
        print(stage, row["passed"], row["total"], row["status"])
    cases = json.loads((ROOT / "evaluation_v2_cases.json").read_text(encoding="utf-8"))["cases"]
    for row in cases:
        if row["id"] in ("SF01", "PR01", "PR02", "CP01", "CP02", "EX01", "EX02", "MT01", "MT02", "FP01", "FP02"):
            print(json.dumps({k: row[k] for k in ("id", "question", "history") if k in row}, ensure_ascii=True))


if __name__ == "__main__":
    main()
