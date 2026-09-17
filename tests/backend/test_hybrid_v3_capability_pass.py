import json

import pandas as pd

from backend.runtime.hybrid_v3_capability_pass import run_hybrid_v3_capability_pass, write_capability_pass_report


def test_capability_pass_is_advisory_and_writes_report(tmp_path):
    df = pd.DataFrame({"feature": [1, None, 3, 4], "target": [0, 1, 0, 1]})
    report = run_hybrid_v3_capability_pass({"run_id": "run_cap", "dataframe": df, "target_col": "target"})
    path = write_capability_pass_report(tmp_path, report)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["authority"] == "advisory_only"
    assert payload["promotion_rule"] == "BestModelKeeper only"
    assert payload["safe_hypothesis_seeds"]
    assert path.name == "hybrid_v3_capability_pass_report.json"

