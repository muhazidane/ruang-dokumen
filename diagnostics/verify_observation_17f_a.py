"""Prove the RAG delta is observational; never executes inference/database code."""
import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RemoveObservation(ast.NodeTransformer):
    def visit_ImportFrom(self, node):
        return None if node.module == "backend_diagnostics" else node

    def visit_FunctionDef(self, node):
        node = self.generic_visit(node)
        node.decorator_list = [item for item in node.decorator_list
                               if not isinstance(item, ast.Name) or item.id != "traced_pipeline"]
        return node

    def visit_Expr(self, node):
        if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id in ("record_budget", "record_model_response"):
            return None
        return self.generic_visit(node)

    def visit_Call(self, node):
        node = self.generic_visit(node)
        if isinstance(node.func, ast.Name) and node.func.id == "observe":
            assert isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
            return ast.Call(func=node.args[1], args=node.args[2:], keywords=node.keywords)
        if isinstance(node.func, ast.Name) and node.func.id == "quality_callback":
            assert len(node.args) == 1 and not node.keywords
            return node.args[0]
        return node


def original_rag_source():
    before = (ROOT / "diagnostics/rag_chat_before_17f_a.py.txt").read_bytes()
    receipt = json.loads((ROOT / "diagnostics/backend_diagnostics_17f_a_before.json").read_text())["files"]
    assert hashlib.sha256(before).hexdigest() == receipt["rag_chat.py"]
    old = ast.parse(before.decode("utf-8"))
    current = RemoveObservation().visit(ast.parse((ROOT / "rag_chat.py").read_text(encoding="utf-8")))
    assert ast.dump(current, include_attributes=False) == ast.dump(old, include_attributes=False), "Non-observational RAG delta"
    return before.decode("utf-8").replace("\r\n", "\n")


if __name__ == "__main__":
    original_rag_source()
    print("RAG AST unchanged after removing observation-only hooks")
