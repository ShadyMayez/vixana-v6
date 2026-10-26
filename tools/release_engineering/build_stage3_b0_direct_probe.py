"""Build a deterministic, source-closed, inert Gate 6 host probe bundle."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import tarfile

import rfc8785

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/stage3_b0_direct_gate6_probe_20261026"
SOURCE = {
    "probe.py": ROOT / "tools/release_engineering/stage3_b0_direct_host_probe.py",
    "backend/__init__.py": None,
    "backend/automl/__init__.py": None,
    "backend/automl/v6/__init__.py": None,
    "backend/automl/v6/canonical.py": ROOT / "backend/automl/v6/canonical.py",
    "backend/automl/v6/gate6_types.py": ROOT / "backend/automl/v6/gate6_types.py",
    "backend/automl/v6/gate6_resources.py": ROOT / "backend/automl/v6/gate6_resources.py",
    "backend/automl/v6/gate6_os_resources.py": ROOT / "backend/automl/v6/gate6_os_resources.py",
    "rfc8785/__init__.py": Path(rfc8785.__file__).resolve(),
    "rfc8785/_impl.py": Path(rfc8785.__file__).resolve().parent / "_impl.py",
    "rfc8785/LICENSE": Path(rfc8785.__file__).resolve().parent.parent / "rfc8785-0.1.4.dist-info/LICENSE",
}


def main() -> None:
    if Path.cwd().resolve() != ROOT:
        raise SystemExit("build only from the main repository")
    OUT.mkdir(parents=True, exist_ok=True)
    content = {name: path.read_bytes() if path is not None else b"" for name, path in SOURCE.items()}
    manifest = {
        "classification": "NO_FIT_DIRECT_GATE6_HOST_PROBE",
        "python": "3.14.x /usr/bin/python3 -I -S",
        "dependency": "rfc8785==0.1.4 vendored source",
        "source_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(content.items())},
        "production_b0_pids_max": None,
        "probe_pids_max": 6,
    }
    content["manifest.json"] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    archive = OUT / "vixana_gate6_no_fit_probe.tar"
    with tarfile.open(archive, "w", format=tarfile.USTAR_FORMAT) as bundle:
        for name, raw in sorted(content.items()):
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mode = 0o444
            bundle.addfile(info, io.BytesIO(raw))
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (OUT / "sha256.txt").write_text(f"{digest}  vixana_gate6_no_fit_probe.tar\n")
    print(f"{archive}\nsha256={digest}")


if __name__ == "__main__":
    main()
