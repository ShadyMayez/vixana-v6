"""D0 record-name guard (fix 2026-12-16): every registered D0 cell must have its own record.

final_eval.run_cells skips a cell whose record (label, table, fold, system) exists. Before the fix, the pressure cells
(3-6 GiB) shared that key with the 8 GiB grid cell, so 628 of the 2,244 registered cells were never run.
"""
from collections import Counter

from tools.research import v6_grid as g


def test_every_registered_cell_has_its_own_record():
    s = g.specs()
    keys = Counter(g.record_key(x) for x in s)
    dupes = {k: n for k, n in keys.items() if n > 1}
    assert not dupes, f"{len(dupes)} record keys shared by several cells, e.g. {next(iter(dupes))}"
    assert len(keys) == len(s)


def test_plan_counts_unchanged_by_the_fix():
    s = g.specs()
    assert len(s) == 2244
    assert Counter(x["part"] for x in s) == {"grid": 1260, "pressure": 724, "b60": 200, "additivity": 60}


def test_pressure_cells_carry_their_cap_and_others_do_not():
    for x in g.specs():
        if x["part"] == "pressure":
            assert x["label_suffix"].endswith(f"_cap{x['memory_mb']}")
        else:
            assert "_cap" not in x["label_suffix"]
            assert x["memory_mb"] == g.MAIN_CAP_MB
