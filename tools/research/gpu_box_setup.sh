#!/usr/bin/env bash
# RESEARCH_ONLY: prepare a rented GPU machine (24 GB or more) for the gpu_unseen_v1 run (G1 plan, M4).
# Run from the repository root on the rented machine:  bash tools/research/gpu_box_setup.sh
# Two separate environments, as on the development machine: one for Vixana (G1 and V5.7), one for AutoGluon.
set -euo pipefail
REPO=$(pwd)
PY=${PY:-python3.12}
CUDA_INDEX=${CUDA_INDEX:-https://download.pytorch.org/whl/cu126}

nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

# Vixana: library versions recorded in the G1 freeze (the development venv ran Python 3.14).
$PY -m venv artifacts/venvs/gpu
artifacts/venvs/gpu/bin/pip install -q --upgrade pip
artifacts/venvs/gpu/bin/pip install -q torch==2.13.0 --index-url "$CUDA_INDEX"
artifacts/venvs/gpu/bin/pip install -q numpy==2.4.6 pandas==2.3.3 scipy==1.17.1 scikit-learn==1.8.0 \
  lightgbm==4.6.0 catboost==1.2.10 xgboost==3.3.0 structured-data-models==0.2.1 tabicl==2.2.0 tabdpt==1.3.2 \
  synthefy-nori==0.22.0 faiss-cpu==1.12.0 omegaconf==2.4.0 pyarrow

# AutoGluon 1.6.3 with its commercial foundation models (extreme_quality preset), on the same CUDA build.
$PY -m venv artifacts/venvs/autogluon163gpu
artifacts/venvs/autogluon163gpu/bin/pip install -q --upgrade pip
artifacts/venvs/autogluon163gpu/bin/pip install -q torch==2.13.0 --index-url "$CUDA_INDEX"
artifacts/venvs/autogluon163gpu/bin/pip install -q "autogluon.tabular[all,tabicl,tabdpt,nori]==1.6.3" pyarrow

# Checkpoints (resumable; the same files and licences as on the development machine).
bash tools/research/fetch_gpu_models.sh "$REPO"
artifacts/venvs/gpu/bin/python -c "import tabicl, tabdpt, sdm, synthefy_nori, torch; print('vixana venv ok', torch.cuda.get_device_name(0))"
artifacts/venvs/autogluon163gpu/bin/python -c "import autogluon.tabular as t, torch; print('autogluon', t.__version__, torch.cuda.is_available())"

# Data: the fixed task list (docs/research/gpu_unseen_v1.json) into the OpenML cache.
python3 -m tools.research.gpu_unseen build
echo SETUP_DONE
