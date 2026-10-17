#!/usr/bin/env python3
"""Reconcile an R21 static entry graph with the accepted R17 safety matrix."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def crosscheck(graph_file: Path, matrix_file: Path) -> dict[str, object]:
    graph = json.loads(graph_file.read_text())
    matrix = json.loads(matrix_file.read_text())
    if (graph["commit"], graph["tree"]) != (matrix["accepted_commit"], matrix["accepted_tree"]):
        raise ValueError("R17/R21 accepted source identity mismatch")
    rows = []
    for module, info in sorted(graph["modules"].items()):
        prior = matrix["modules"].get(module)
        if prior is None or prior["sha256"] != info["sha256"] or prior["path"] != info["path"]:
            raise ValueError("R17/R21 module identity mismatch")
        rows.append({"module": module, "classification": prior["classification"],
                     "sha256": info["sha256"]})
    return {"status": "STATIC_R17_R21_MODULE_IDENTITIES_RECONCILED",
            "entrypoint": graph["entrypoint"], "module_count": len(rows),
            "all_statically_qualified": all(row["classification"] == "STATICALLY_QUALIFIED" for row in rows),
            "actual_import_authorized": False,
            "modules": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--graph", type=Path, required=True)
    p.add_argument("--matrix", type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(crosscheck(args.graph, args.matrix), indent=2, sort_keys=True))
