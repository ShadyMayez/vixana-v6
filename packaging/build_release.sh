#!/usr/bin/env bash
# Build the closed-source `vixana` release with Nuitka: the CLI and the Core V5.7.1 engine compiled to native code,
# runtime copies of the frozen JSON records embedded as data files (packaging/runtime_data.py), and no .py/.pyc
# from this repository in the output.
#
#   packaging/build_release.sh               # standalone folder: dist/release/vixana/vixana
#   packaging/build_release.sh --onefile     # one self-extracting file: dist/release/vixana
#
# HEAVY: many CPU-minutes, several GiB of RAM, and Nuitka may download helpers (patchelf/zstandard/ccache).
# Never run it while a memory-gated benchmark is running. It refuses to start below the memory/disk floors unless
# VIXANA_BUILD_FORCE=1.
#
# Environment:
#   VIXANA_PYTHON        interpreter with the engine's dependencies and Nuitka (default python3)
#   VIXANA_BUILD_DIR     Nuitka work folder, holds generated C and the build report; never ship it (default build/release)
#   VIXANA_DIST_DIR      clean release output (default dist/release)
#   VIXANA_BUILD_JOBS    parallel C compile jobs (default 2)
#   VIXANA_KEEP_DOCSTRINGS=1   keep docstrings (default: stripped, they describe the engine)
#   VIXANA_BUILD_FORCE=1       skip the memory/disk floors
set -euo pipefail

MODE="--standalone"
case "${1:-}" in
  "" | --standalone) MODE="--standalone" ;;
  --onefile) MODE="--onefile" ;;
  -h | --help) sed -n '2,20p' "$0"; exit 0 ;;
  *) echo "usage: $0 [--standalone|--onefile]" >&2; exit 2 ;;
esac

REPO_ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${VIXANA_PYTHON:-python3}"
BUILD_DIR="${VIXANA_BUILD_DIR:-$REPO_ROOT/build/release}"
DIST_DIR="${VIXANA_DIST_DIR:-$REPO_ROOT/dist/release}"
JOBS="${VIXANA_BUILD_JOBS:-2}"
MIN_MEM_GIB=12
MIN_DISK_GIB=15

die() { echo "build_release: $*" >&2; exit 1; }

# ---------------------------------------------------------------- preflight
if [ "${VIXANA_BUILD_FORCE:-0}" != "1" ]; then
  mem_kib="$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)"
  disk_kib="$(df -Pk "$REPO_ROOT" | awk 'NR==2 {print $4}')"
  [ "$mem_kib" -ge $((MIN_MEM_GIB * 1024 * 1024)) ] ||
    die "only $((mem_kib / 1024 / 1024)) GiB RAM available (< $MIN_MEM_GIB); is a benchmark running? (VIXANA_BUILD_FORCE=1 to override)"
  [ "$disk_kib" -ge $((MIN_DISK_GIB * 1024 * 1024)) ] ||
    die "only $((disk_kib / 1024 / 1024)) GiB disk free (< $MIN_DISK_GIB) (VIXANA_BUILD_FORCE=1 to override)"
fi
"$PY" -m nuitka --version >/dev/null 2>&1 ||
  die "Nuitka is not installed for $PY: $PY -m pip install nuitka ordered-set zstandard"
"$PY" -c "import tabpfn" >/dev/null 2>&1 && die "tabpfn is importable in this environment; build without it (no TabPFN)"

DATA_FILES=(
  docs/research/amlb_unseen_options.json
  docs/research/core_v5_7_freeze.json
  docs/research/core_v5_7_1_freeze.json
  docs/research/v5_2_portfolio.json
)
ENGINE_MODULES=(
  backend.automl.vixana_core_v5_7
  backend.automl.v6.app_core_v5_7
  backend.automl.v6.research_core_v2
  backend.automl.v6.research_core_v3
  backend.automl.v6.research_core_v4
  backend.automl.v6.research_core_v5
  backend.automl.v6.research_core_v5_1
  backend.automl.v6.research_core_v5_5_1
  backend.automl.v6.research_core_v5_7
  backend.automl.v6.research_prep_v5_6
)

cd "$REPO_ROOT"
for f in "${DATA_FILES[@]}"; do [ -f "$f" ] || die "missing data file $f"; done
# Embed runtime copies that hold only the values the engine reads (no research notes, source paths or hashes).
RUNTIME_DATA="$BUILD_DIR/runtime-data"
rm -rf "$RUNTIME_DATA"
"$PY" packaging/runtime_data.py "$RUNTIME_DATA" >/dev/null

# The engine resolves its files from the compiled module location, so they keep their repo-relative paths:
# <dist>/docs/research/*.json and <dist>/artifacts/models/tabicl/<checkpoint>.
ARGS=(
  "$MODE"
  --output-dir="$BUILD_DIR"
  --output-filename=vixana
  --file-reference-choice=runtime
  --jobs="$JOBS"
  --lto=no
  --assume-yes-for-downloads
  --include-package=vixana_cli
  --include-package-data=xgboost
  --include-package-data=lightgbm
  --include-package-data=catboost
  --nofollow-import-to=tabpfn
  --nofollow-import-to=pytest
  --nofollow-import-to=IPython
  --nofollow-import-to='*.tests'
  --nofollow-import-to=backend.studio_api
  --report="$BUILD_DIR/nuitka-report.xml"
)
for m in "${ENGINE_MODULES[@]}"; do ARGS+=(--include-module="$m"); done
for f in "${DATA_FILES[@]}"; do ARGS+=(--include-data-files="$RUNTIME_DATA/$f=$f"); done
ICL_REL="$(PYTHONPATH="$REPO_ROOT" "$PY" -c 'from pathlib import Path
from backend.automl.v6 import research_core_v5_5_1 as V
p = Path(V._icl_model_path()); print(p.relative_to(Path.cwd()) if p.is_file() else "")')"
if [ -n "$ICL_REL" ]; then
  ARGS+=(--include-data-files="$ICL_REL=$ICL_REL")
else
  echo "build_release: warning: no TabICL checkpoint; the release will classify without TabICL" >&2
fi
[ "${VIXANA_KEEP_DOCSTRINGS:-0}" = "1" ] || ARGS+=(--python-flag=no_docstrings)

# ---------------------------------------------------------------- compile
mkdir -p "$BUILD_DIR"
echo "build_release: nuitka $MODE -> $BUILD_DIR" >&2
PYTHONPATH="$REPO_ROOT" nice -n 10 "$PY" -m nuitka "${ARGS[@]}" packaging/vixana.py

# ---------------------------------------------------------------- collect only the product
rm -rf "$DIST_DIR"
mkdir -p "$DIST_DIR"
if [ "$MODE" = "--standalone" ]; then
  cp -a "$BUILD_DIR/vixana.dist" "$DIST_DIR/vixana"
  BIN="$DIST_DIR/vixana/vixana"
else
  cp -a "$BUILD_DIR/vixana" "$DIST_DIR/vixana"
  BIN="$DIST_DIR/vixana"
fi

# ---------------------------------------------------------------- verify
"$PY" "$REPO_ROOT/packaging/check_release.py" --dist "$DIST_DIR"
SMOKE="$(mktemp -d)"
(cd "$SMOKE" && env -u PYTHONPATH "$BIN" version && env -u PYTHONPATH "$BIN" doctor)
rm -rf "$SMOKE"
echo "build_release: ok -> $BIN" >&2
echo "build_release: image: docker build -f packaging/Dockerfile.release -t vixana:release $DIST_DIR" >&2
