"""Independent checks for the accepted science-side development inventory."""

import json
from pathlib import Path

import pytest

from scripts.successor_preparation.frozen_science_exposure_r1 import load_frozen_science_exposure


INVENTORY = Path('backend/outputs/successor_preparation/successor_pre1/successor_development_exposure_inventory.json')


def test_all_frozen_exposures_are_loaded() -> None:
    dids = load_frozen_science_exposure(INVENTORY)
    assert len(dids) == 78
    assert 0 in dids
    assert {3, 15, 50}.issubset(dids)


def test_missing_or_changed_inventory_fails_closed(tmp_path: Path) -> None:
    document = json.loads(INVENTORY.read_text())
    del document['tasks']
    bad = tmp_path / 'missing.json'
    bad.write_text(json.dumps(document))
    with pytest.raises(ValueError, match='digest mismatch'):
        load_frozen_science_exposure(bad)
    changed = tmp_path / 'changed.json'
    changed.write_bytes(INVENTORY.read_bytes().replace(b'"underlying_dataset_id": 0', b'"underlying_dataset_id": 1', 1))
    with pytest.raises(ValueError, match='digest mismatch'):
        load_frozen_science_exposure(changed)
