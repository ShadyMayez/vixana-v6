"""Fail-closed loader for the frozen PRE1 science development exposure inventory."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import rfc8785


FROZEN_INVENTORY_RAW_SHA256 = "a2bcb22337db3952298dcae965d765e5131e5c1817b8fefe817e2be15ac02a42"
FROZEN_DID_MEMBERSHIP_SHA256 = "ed260d5e1cdf4ba3afe0eb7e33f3df39e4255ba0a6065a657c4739b0d223ef79"


def load_frozen_science_exposure(path: Path) -> set[int]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FROZEN_INVENTORY_RAW_SHA256:
        raise ValueError("frozen development exposure inventory raw digest mismatch")
    document = json.loads(raw)
    tasks = document["tasks"]
    if not isinstance(tasks, list):
        raise ValueError("frozen development exposure task list missing")
    dids = {entry["underlying_dataset_id"] for entry in tasks}
    if len(dids) != 78 or 0 not in dids or any(type(did) is not int for did in dids):
        raise ValueError("frozen development exposure identities invalid")
    membership = hashlib.sha256(rfc8785.dumps(sorted(dids))).hexdigest()
    if membership != FROZEN_DID_MEMBERSHIP_SHA256:
        raise ValueError("frozen development exposure DID membership mismatch")
    return dids
