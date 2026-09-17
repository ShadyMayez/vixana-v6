"""Explicit, sanctioned creation of local governance signing custody.

⛔ THIS IS THE ONLY PLACE SIGNING MATERIAL IS SUPPOSED TO BE CREATED. Owner ruling
2026-08-15 (`docs/governance_key_custody_decision.md`): auto-generation does not
survive contact with production, because it makes the identity that signs the
evidence appear as a SIDE EFFECT OF A RUN, with nothing recording that it happened
or which run did it.

⛔ IT DOES NOT WEAKEN THE GUARD AND ADDS NO DEFAULT THAT SATISFIES IT.
`v5_pipeline._validate_confirmation_signing_configuration` is untouched. This tool
does not set environment variables, does not run if they are unset, and nothing
here is consulted by the pipeline. An operator who never runs it gets the same
fail-closed refusal as before.

⛔ IT PRODUCES BOTH HALVES. `signer.py` is asymmetric — `_private_key()` mints a key
when the path is absent, while the trusted-key registry must already exist and is
created by nothing. A file that must exist but is created by nothing is the A-0b gap
one layer down, so init writes both or neither.
"""
from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

from backend.governance.signer import (
    KEY_PATH_ENV,
    TRUSTED_KEYS_PATH_ENV,
    SigningConfigurationError,
    provision_signing_material,
    trusted_key_id,
)


class CustodyNotInitialised(RuntimeError):
    """Production custody is absent. Raised instead of minting anything."""


def custody_status() -> dict[str, object]:
    """Report configuration and existence WITHOUT creating anything."""
    key_path = os.environ.get(KEY_PATH_ENV)
    registry_path = os.environ.get(TRUSTED_KEYS_PATH_ENV)
    status: dict[str, object] = {
        KEY_PATH_ENV: key_path,
        TRUSTED_KEYS_PATH_ENV: registry_path,
        "key_exists": bool(key_path) and Path(key_path).exists(),
        "registry_exists": bool(registry_path) and Path(registry_path).exists(),
        "configured": bool(key_path) and bool(registry_path),
    }
    if status["key_exists"]:
        mode = stat.S_IMODE(Path(str(key_path)).stat().st_mode)
        status["key_mode"] = oct(mode)
        # signer.py:107-112 rejects any group/other bit on load.
        status["key_owner_only"] = not (mode & 0o077)
    return status


def require_initialised_custody() -> dict[str, object]:
    """⛔ THE PRODUCTION PRECONDITION. Fails when custody is absent; mints nothing.

    This is the second, stricter precondition the ruling calls for. It sits IN FRONT
    of the pipeline's own guard and never replaces it.
    """
    status = custody_status()
    if not status["configured"]:
        raise CustodyNotInitialised(
            f"{KEY_PATH_ENV} and {TRUSTED_KEYS_PATH_ENV} must both be set. "
            f"See docs/operator_governance_setup.md."
        )
    missing = [name for name, present in (("signing key", status["key_exists"]),
                                          ("trusted-key registry", status["registry_exists"]))
               if not present]
    if missing:
        raise CustodyNotInitialised(
            f"governance custody is not initialised: {', '.join(missing)} absent. "
            f"Run `python -m backend.governance.init_custody` once, as the operator. "
            f"⛔ This path deliberately does NOT create it: signing identity must be an "
            f"explicit act, never a side effect of a run."
        )
    if status["key_exists"] and not status.get("key_owner_only", True):
        raise CustodyNotInitialised(
            f"signing key at {status[KEY_PATH_ENV]} has mode {status.get('key_mode')}; "
            f"it must be owner-only (0600)."
        )
    return status


def initialise(*, provision: bool = False) -> dict[str, object]:
    """LOAD AND VERIFY by default. ⛔ PROVISIONING IS AN EXPLICIT OWNER ACTION.

    Before this change `initialise()` created the key and wrote the trusted registry as
    a side effect of being called, so bootstrap and use were the same act and anything
    that ran init became authoritative. They are now separate:

        initialise()                  loads the provisioned material and verifies it
        initialise(provision=True)    OWNER ONLY — creates key + registry

    ⛔ THE HONEST LIMIT. Provisioning still runs as the same uid as everything else on
    this host, so this makes the trust root EXPLICIT and ATTRIBUTABLE, not isolated.
    Recorded as the standing ceiling in docs/v8/V8B-CEILING.md; do not read the
    separation as closure.
    """
    before = custody_status()
    if not before["configured"]:
        raise CustodyNotInitialised(
            f"set {KEY_PATH_ENV} and {TRUSTED_KEYS_PATH_ENV} before initialising. "
            f"init does not choose where custody lives."
        )
    if provision:
        for variable in (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV):
            Path(str(os.environ[variable])).parent.mkdir(parents=True, exist_ok=True)
        # the single trust root. Reused rather than reimplemented: a second derivation
        # of the key id would be the two-implementations defect recorded seven times.
        key_id = provision_signing_material()
    else:
        if not before["key_exists"] or not before["registry_exists"]:
            raise CustodyNotInitialised(
                "custody material is not provisioned on this host. Run "
                "`python -m backend.governance.init_custody --provision` as the host "
                "owner. ⛔ A mint path must never provision itself."
            )
        key_id = trusted_key_id()
    after = custody_status()
    after["key_id"] = key_id
    after["provisioned_now"] = bool(provision) and not before["key_exists"]
    after["created_key"] = bool(provision) and not before["key_exists"]
    after["created_registry"] = bool(provision) and not before["registry_exists"]
    return after


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0] == "--status":
            print(json.dumps(custody_status(), indent=2))
            return 0
        result = initialise(provision=bool(argv and argv[0] == "--provision"))
    except (CustodyNotInitialised, SigningConfigurationError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    registry = json.loads(Path(str(result[TRUSTED_KEYS_PATH_ENV])).read_text(encoding="utf-8"))
    print(f"\ntrusted-key registry holds {len(registry)} key id(s); this host signs as "
          f"{result['key_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
