#!/usr/bin/env bash
# Resumable download of the commercial-clean GPU model checkpoints over a flaky connection.
# Usage: fetch_gpu_models.sh REPO_ROOT
set -u
M="$1/artifacts/models"
get() {  # repo revision path dest size
  local url="https://huggingface.co/$1/resolve/$2/$3" dest="$4" size="$5"
  mkdir -p "$(dirname "$dest")"
  for i in $(seq 1 200); do
    have=$(stat -c %s "$dest" 2>/dev/null || echo 0)
    [ "$have" = "$size" ] && { echo "OK $dest"; return 0; }
    [ "$have" -gt "$size" ] && rm -f "$dest"
    curl -sSL --connect-timeout 20 --speed-time 30 --speed-limit 2000 -C - -o "$dest" "$url" 2>/dev/null
    sleep 2
  done
  echo "FAILED $dest ($(stat -c %s "$dest" 2>/dev/null || echo 0)/$size)"
}
K=nvidia/Kumo-Tabular
get $K v1.0.1 LICENSE "$M/kumo_tabular_v1.0.1/LICENSE" 2693
get $K v1.0.1 config.json "$M/kumo_tabular_v1.0.1/config.json" 423
for s in small medium large; do
  case $s in small) c=109936978; r=113968523;; medium) c=246117940; r=250144651;; large) c=854850034; r=862909259;; esac
  get $K v1.0.1 $s/classifier.pt "$M/kumo_tabular_v1.0.1/$s/classifier.pt" $c
  get $K v1.0.1 $s/regressor.pt "$M/kumo_tabular_v1.0.1/$s/regressor.pt" $r
done
get jingang/TabICL main tabicl-regressor-v2-20260212.ckpt "$M/tabicl/tabicl-regressor-v2-20260212.ckpt" 114324594
get Layer6/TabDPT main LICENSE "$M/tabdpt/LICENSE" 11358
get Layer6/TabDPT main tabdpt1_3.safetensors "$M/tabdpt/tabdpt1_3.safetensors" 252233296
get Synthefy/Nori-30M main config.json "$M/nori_30m/config.json" 534
get Synthefy/Nori-30M main nori.pt "$M/nori_30m/nori.pt" 117093952
echo ALL_DONE
